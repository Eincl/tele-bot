"""python-telegram-bot 연결부. Telegram update를 `CommandContext`로 바꾸고 응답을 보낸다."""

import asyncio
import contextlib
import logging
from dataclasses import dataclass

from telegram import BotCommand, LinkPreviewOptions, Update
from telegram.constants import ChatMemberStatus, ChatType
from telegram.ext import (
    Application,
    ChatMemberHandler,
    ContextTypes,
    Defaults,
    MessageHandler,
    filters,
)
from telegram.request import BaseRequest

import exts
from tele_bot import health
from tele_bot.commands import AccessPolicy, CommandContext, CommandRegistry, Dispatcher, parse_command, registry, split_text
from tele_bot.config import BotConfig

logger = logging.getLogger(__name__)

# 받을 update 종류를 명시한다. 버튼(callback_query) 등을 추가하면 여기에도 넣는다.
ALLOWED_UPDATES = [Update.MESSAGE, Update.MY_CHAT_MEMBER]

_SERVICES_KEY = "services"
_HEARTBEAT_TASK_KEY = "heartbeat_task"


@dataclass(frozen=True)
class BotServices:
    config: BotConfig
    registry: CommandRegistry
    policy: AccessPolicy
    dispatcher: Dispatcher


def build_application(config: BotConfig, request: BaseRequest | None = None) -> Application:
    """`request`는 테스트에서 가짜 Bot API를 끼울 때만 쓴다."""
    exts.load()
    policy = AccessPolicy(config.allowed_chat_ids, config.admin_user_ids)
    services = BotServices(config, registry, policy, Dispatcher(registry, policy))

    builder = Application.builder().token(config.token)
    if request is not None:
        builder = builder.request(request).get_updates_request(request)
    application = (
        builder
        .defaults(Defaults(link_preview_options=LinkPreviewOptions(is_disabled=True)))
        .concurrent_updates(config.concurrency)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    application.bot_data[_SERVICES_KEY] = services

    # 수정된 메시지(edited_message)로 명령이 다시 실행되지 않도록 새 메시지만 받는다.
    application.add_handler(MessageHandler(filters.UpdateType.MESSAGE & filters.TEXT, on_text))
    application.add_handler(MessageHandler(filters.StatusUpdate.MIGRATE, on_migrate))
    application.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    application.add_error_handler(on_error)
    return application


def run(config: BotConfig) -> None:
    application = build_application(config)
    if not config.allowed_chat_ids:
        logger.warning("ALLOWED_CHAT_IDS is empty: the bot answers only /id and admin private chats")
    application.run_polling(
        allowed_updates=ALLOWED_UPDATES,
        drop_pending_updates=config.drop_pending_updates,
    )


def _services(context: ContextTypes.DEFAULT_TYPE) -> BotServices:
    return context.application.bot_data[_SERVICES_KEY]


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if message is None or chat is None or not message.text:
        return
    # 익명 관리자나 채널 명의 메시지는 sender_chat이 있고 user가 대리 봇 계정이라 특정할 수 없다.
    # 일반 명령은 받되 관리자로는 보지 않는다. 그 외 봇이 보낸 메시지는 무시한다.
    anonymous = message.sender_chat is not None
    if user is not None and user.is_bot and not anonymous:
        return

    services = _services(context)
    prefix = services.config.text_command_prefix
    parsed = parse_command(message.text, bot_username=context.bot.username, text_prefix=prefix)
    if parsed is None:
        return

    user_id = user.id if user is not None and not anonymous else None
    ctx = CommandContext(
        chat_id=chat.id,
        chat_type=chat.type,
        user_id=user_id,
        user_name=(message.sender_chat.title or "") if anonymous else (user.full_name if user is not None else ""),
        args=parsed.args,
        args_text=parsed.args_text,
        is_admin=services.policy.is_admin(user_id),
        chat_title=chat.title,
        text_prefix=prefix,
        message=message,
        bot=context.bot,
    )
    reply = await services.dispatcher.dispatch(parsed, ctx)
    if reply is None:
        return
    # 단체방에서는 기본으로 원 메시지에 답장(quote)하고, 포럼 topic이면 같은 topic에 보낸다.
    for chunk in split_text(reply.text):
        await message.reply_text(chunk, parse_mode=reply.parse_mode)


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    change = update.my_chat_member
    if change is None:
        return
    chat = change.chat
    old, new = change.old_chat_member.status, change.new_chat_member.status
    logger.info(
        "Bot membership changed chat_id=%s type=%s title=%r %s -> %s by user_id=%s",
        chat.id, chat.type, chat.title, old, new, change.from_user.id if change.from_user else None,
    )
    joined = new in {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR}
    if joined and chat.type != ChatType.PRIVATE and chat.id not in _services(context).config.allowed_chat_ids:
        logger.warning("Bot was added to chat_id=%s which is not in ALLOWED_CHAT_IDS", chat.id)


async def on_migrate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    # 일반 그룹이 supergroup으로 바뀌면 chat ID가 달라진다. 허용 목록을 새 ID로 바꿔야 한다.
    if message.migrate_to_chat_id:
        logger.warning("Chat migrated chat_id=%s -> %s; update ALLOWED_CHAT_IDS", message.chat_id, message.migrate_to_chat_id)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if isinstance(update, Update) and update.effective_chat else None
    logger.error("Unhandled error while processing update chat_id=%s", chat_id, exc_info=context.error)


async def _post_init(application: Application) -> None:
    services: BotServices = application.bot_data[_SERVICES_KEY]
    logger.info(
        "Started as @%s with %d commands, %d allowed chats, %d admins",
        application.bot.username, len(services.registry),
        len(services.config.allowed_chat_ids), len(services.config.admin_user_ids),
    )
    if services.config.sync_commands:
        try:
            await application.bot.set_my_commands(
                [BotCommand(name, description) for name, description in services.registry.menu_entries()]
            )
        except Exception:
            # 메뉴 등록 실패는 명령 처리에 영향이 없으므로 봇을 멈추지 않는다.
            logger.warning("Failed to sync command menu", exc_info=True)

    path = services.config.heartbeat_file
    health.clear(path)
    application.bot_data[_HEARTBEAT_TASK_KEY] = asyncio.create_task(_heartbeat_loop(application, path))


async def _post_shutdown(application: Application) -> None:
    task = application.bot_data.pop(_HEARTBEAT_TASK_KEY, None)
    if task is not None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    health.clear(application.bot_data[_SERVICES_KEY].config.heartbeat_file)


async def _heartbeat_loop(application: Application, path) -> None:
    while True:
        updater = application.updater
        if application.running and updater is not None and updater.running:
            try:
                health.touch(path)
            except OSError:
                logger.warning("Failed to write heartbeat file", exc_info=True)
        await asyncio.sleep(health.INTERVAL_SECONDS)
