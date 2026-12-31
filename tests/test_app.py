"""python-telegram-bot 연결부 검사. 라이브러리가 없으면 건너뛴다.

가짜 Bot API(`FakeRequest`)를 끼워 네트워크 없이 update 처리부터 응답 전송까지 확인한다.
"""

import asyncio
import json

import pytest

pytest.importorskip("telegram")

from telegram import Update  # noqa: E402
from telegram.ext import ChatMemberHandler, MessageHandler  # noqa: E402
from telegram.request import BaseRequest  # noqa: E402

from tele_bot.app import ALLOWED_UPDATES, build_application  # noqa: E402
from tele_bot.config import load_config  # noqa: E402

TOKEN = "123456789:AAH" + "x" * 32
GROUP = -100123
ADMIN = 10
MEMBER = 20
ANONYMOUS_ADMIN_BOT = 1087968824


class FakeRequest(BaseRequest):
    def __init__(self):
        self.calls = []

    @property
    def read_timeout(self):
        return 1.0

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, **kwargs):
        name = url.rsplit("/", 1)[-1]
        params = request_data.parameters if request_data else {}
        self.calls.append((name, params))
        if name == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "Test", "username": "TestBot",
                      "can_join_groups": True, "can_read_all_group_messages": False,
                      "supports_inline_queries": False}
        elif name == "sendMessage":
            result = _message(params["chat_id"], 1, params["text"], from_id=1, is_bot=True)
        else:
            result = True
        return 200, json.dumps({"ok": True, "result": result}).encode()

    def sent(self):
        return [p for name, p in self.calls if name == "sendMessage"]


def test_build_application_registers_handlers():
    config = load_config({"TELEGRAM_BOT_TOKEN": TOKEN})
    application = build_application(config)
    handlers = [h for group in application.handlers.values() for h in group]
    assert sum(isinstance(h, MessageHandler) for h in handlers) == 2
    assert sum(isinstance(h, ChatMemberHandler) for h in handlers) == 1
    assert application.error_handlers
    assert application.update_processor.max_concurrent_updates == config.concurrency
    assert set(ALLOWED_UPDATES) == {"message", "my_chat_member"}


def test_group_message_flow():
    request = FakeRequest()
    config = load_config({
        "TELEGRAM_BOT_TOKEN": TOKEN,
        "ALLOWED_CHAT_IDS": str(GROUP),
        "ADMIN_USER_IDS": str(ADMIN),
    })
    application = build_application(config, request=request)

    async def scenario():
        await application.initialize()
        try:
            await feed(application, _message(GROUP, 100, "/ping@TestBot"))
            await feed(application, _message(GROUP, 101, ".핑"))
            await feed(application, _message(GROUP, 102, "/ping@OtherBot"))
            await feed(application, _message(GROUP, 103, "그냥 대화"))
            await feed(application, _message(-999, 104, "/ping"))
            await feed(application, _message(-999, 105, "/id"))
            await feed(application, _message(GROUP, 106, "/status"))
            await feed(application, _message(GROUP, 107, "/status", from_id=ADMIN))
            await feed(application, _message(GROUP, 108, "/ping", from_id=99, is_bot=True))
            anonymous = _message(GROUP, 109, "/status", from_id=ANONYMOUS_ADMIN_BOT, is_bot=True)
            anonymous["sender_chat"] = {"id": GROUP, "type": "supergroup", "title": "g"}
            await feed(application, anonymous)
            await feed(application, _message(GROUP, 110, "/ping"), edited=True)
        finally:
            await application.shutdown()

    asyncio.run(scenario())
    sent = request.sent()
    texts = [p["text"] for p in sent]
    assert texts[0] == "pong" and texts[1] == "pong"
    assert texts[2].startswith("chat_id: -999")
    assert texts[3] == "관리자만 사용할 수 있는 명령입니다."
    assert texts[4].startswith("tele-bot ")
    # 익명 관리자는 관리자로 보지 않는다.
    assert texts[5] == "관리자만 사용할 수 있는 명령입니다."
    assert len(texts) == 6
    # 단체방에서는 원 메시지에 답장하고 링크 미리보기를 끈다.
    first = sent[0]
    assert first["reply_parameters"]["message_id"] == 100
    assert first["link_preview_options"]["is_disabled"] is True
    assert "parse_mode" not in first


async def feed(application, message, edited=False):
    key = "edited_message" if edited else "message"
    update = Update.de_json({"update_id": message["message_id"], key: message}, application.bot)
    await application.process_update(update)


def _message(chat_id, message_id, text, from_id=MEMBER, is_bot=False):
    chat_type = "private" if chat_id > 0 else "supergroup"
    return {
        "message_id": message_id,
        "date": 0,
        "chat": {"id": chat_id, "type": chat_type, "title": None if chat_id > 0 else "group"},
        "from": {"id": from_id, "is_bot": is_bot, "first_name": "user"},
        "text": text,
    }
