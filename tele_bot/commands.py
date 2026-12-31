"""명령 등록, 파싱, 실행 경계.

Telegram 라이브러리에 의존하지 않는다. `app` 모듈이 update를 `CommandContext`로 바꿔 넘기고,
돌려받은 `Reply`를 전송한다.
"""

import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# Telegram `/` 명령 메뉴에 등록할 수 있는 이름 형식이다.
SLASH_NAME_RE = re.compile(r"^[a-z0-9_]{1,32}$")
_HEAD_RE = re.compile(r"(\S+)\s*(.*)", re.DOTALL)

# Telegram 메시지 한 개의 최대 길이(UTF-16 code unit 기준)다.
MESSAGE_LIMIT = 4096
# 한 명령의 응답이 단체방을 도배하지 않도록 분할 메시지 수를 제한한다.
MAX_REPLY_CHUNKS = 5


class CommandError(Exception):
    """사용자에게 그대로 보여줄 입력 오류나 안내다. 로그에는 오류로 남기지 않는다."""


@dataclass(frozen=True)
class Reply:
    text: str
    # None이면 일반 텍스트로 보낸다. 사용자 입력을 섞을 때 HTML/Markdown을 쓰면 반드시 escape한다.
    parse_mode: str | None = None


@dataclass(frozen=True)
class ParsedCommand:
    name: str
    args: tuple[str, ...]
    args_text: str


@dataclass(frozen=True)
class CommandContext:
    chat_id: int
    chat_type: str
    user_id: int | None
    user_name: str
    args: tuple[str, ...] = ()
    args_text: str = ""
    is_admin: bool = False
    chat_title: str | None = None
    # 도움말에 별칭 사용법을 보여줄 때 쓴다. 빈 값이면 텍스트 접두사 명령이 꺼진 상태다.
    text_prefix: str = "."
    # 사진 전송처럼 텍스트 응답 이상이 필요한 명령용이다. 테스트에서는 None이다.
    message: Any = field(default=None, repr=False, compare=False)
    bot: Any = field(default=None, repr=False, compare=False)

    @property
    def is_private(self) -> bool:
        return self.chat_type == "private"


HandlerResult = str | Reply | None
Handler = Callable[[CommandContext], Awaitable[HandlerResult]]


@dataclass(frozen=True)
class Command:
    names: tuple[str, ...]
    handler: Handler
    description: str = ""
    admin_only: bool = False
    # 허용 목록에 없는 chat에서도 동작한다. chat ID 확인처럼 부트스트랩에 필요한 명령만 켠다.
    any_chat: bool = False
    # 도움말과 `/` 메뉴에서 감춘다.
    hidden: bool = False

    @property
    def name(self) -> str:
        return self.names[0]


class CommandRegistry:
    def __init__(self) -> None:
        self._commands: list[Command] = []
        self._by_name: dict[str, Command] = {}

    def command(
        self,
        *names: str,
        description: str = "",
        admin_only: bool = False,
        any_chat: bool = False,
        hidden: bool = False,
    ) -> Callable[[Handler], Handler]:
        """첫 이름이 대표 이름이다. 영문 소문자 이름은 `/` 메뉴에 노출되고, 모든 이름은
        `/이름`과 텍스트 접두사(`.이름`) 양쪽으로 동작한다."""

        def decorator(handler: Handler) -> Handler:
            self.add(Command(tuple(names), handler, description, admin_only, any_chat, hidden))
            return handler

        return decorator

    def add(self, command: Command) -> None:
        if not command.names:
            raise ValueError("command needs at least one name")
        normalized = tuple(_normalize(name) for name in command.names)
        for raw, name in zip(command.names, normalized):
            if not name or any(ch.isspace() for ch in name) or "@" in name:
                raise ValueError(f"invalid command name: {raw!r}")
            if name in self._by_name:
                raise ValueError(f"duplicate command name: {raw!r}")
        if len(set(normalized)) != len(normalized):
            raise ValueError(f"duplicate alias in command: {command.names!r}")
        command = Command(normalized, command.handler, command.description,
                          command.admin_only, command.any_chat, command.hidden)
        self._commands.append(command)
        for name in normalized:
            self._by_name[name] = command

    def get(self, name: str) -> Command | None:
        return self._by_name.get(_normalize(name))

    def __iter__(self):
        return iter(self._commands)

    def __len__(self) -> int:
        return len(self._commands)

    def visible(self, *, is_admin: bool) -> list[Command]:
        return [c for c in self._commands if not c.hidden and (is_admin or not c.admin_only)]

    def menu_entries(self) -> list[tuple[str, str]]:
        """Telegram `setMyCommands`에 등록할 (이름, 설명) 목록이다. 관리자 명령은 넣지 않는다."""
        entries = []
        for command in self.visible(is_admin=False):
            slash = next((n for n in command.names if SLASH_NAME_RE.match(n)), None)
            if slash:
                entries.append((slash, (command.description or slash)[:256]))
        return entries


def _normalize(name: str) -> str:
    return name.strip().casefold()


def parse_command(text: str | None, *, bot_username: str | None, text_prefix: str = ".") -> ParsedCommand | None:
    """`/cmd@bot args` 또는 `{prefix}cmd args`를 해석한다. 명령이 아니거나 다른 봇을 지목하면 None."""
    if not text:
        return None

    if text.startswith("/"):
        body = text[1:]
    elif text_prefix and text.startswith(text_prefix):
        body = text[len(text_prefix):]
    else:
        return None

    # `. 안녕`, `...`처럼 접두사 뒤가 공백이거나 접두사가 반복되면 일반 대화로 본다.
    if not body or body[0].isspace() or (text_prefix and body.startswith(text_prefix)) or body.startswith("/"):
        return None

    match = _HEAD_RE.match(body)
    if match is None:
        return None
    head, args_text = match.group(1), match.group(2).strip()

    name, at, target = head.partition("@")
    if at:
        # 단체방에 봇이 여럿이면 `/help@other_bot`처럼 대상을 지정한다.
        if not bot_username or target.casefold() != bot_username.casefold():
            return None
    if not name:
        return None
    return ParsedCommand(_normalize(name), tuple(args_text.split()), args_text)


class AccessPolicy:
    def __init__(self, allowed_chat_ids: Iterable[int], admin_user_ids: Iterable[int]) -> None:
        self.allowed_chat_ids = frozenset(allowed_chat_ids)
        self.admin_user_ids = frozenset(admin_user_ids)

    def is_admin(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self.admin_user_ids

    def is_chat_allowed(self, chat_id: int, chat_type: str, user_id: int | None) -> bool:
        if chat_id in self.allowed_chat_ids:
            return True
        # 관리자와의 개인 대화는 허용 목록 없이도 열어 둔다. 운영 명령과 테스트에 쓴다.
        return chat_type == "private" and self.is_admin(user_id)


ADMIN_ONLY_MESSAGE = "관리자만 사용할 수 있는 명령입니다."
INTERNAL_ERROR_MESSAGE = "명령을 처리하는 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."


class Dispatcher:
    def __init__(self, registry: CommandRegistry, policy: AccessPolicy) -> None:
        self.registry = registry
        self.policy = policy

    async def dispatch(self, parsed: ParsedCommand, ctx: CommandContext) -> Reply | None:
        command = self.registry.get(parsed.name)
        if command is None:
            # 단체방의 일반 대화가 접두사로 시작할 수 있으므로 모르는 명령에는 답하지 않는다.
            return None

        if not command.any_chat and not self.policy.is_chat_allowed(ctx.chat_id, ctx.chat_type, ctx.user_id):
            logger.info("Ignored command %r from unallowed chat_id=%s type=%s", command.name, ctx.chat_id, ctx.chat_type)
            return None

        if command.admin_only and not ctx.is_admin:
            logger.info("Rejected admin command %r from user_id=%s chat_id=%s", command.name, ctx.user_id, ctx.chat_id)
            return Reply(ADMIN_ONLY_MESSAGE)

        try:
            result = await command.handler(ctx)
            return _to_reply(result)
        except CommandError as exc:
            return Reply(str(exc)) if str(exc) else None
        except Exception:
            # 사용자 입력과 외부 응답 원문은 메시지에 섞지 않는다. 원인은 로그에서 확인한다.
            logger.exception("Command %r failed in chat_id=%s", command.name, ctx.chat_id)
            return Reply(INTERNAL_ERROR_MESSAGE)


def _to_reply(result: HandlerResult) -> Reply | None:
    if result is None:
        return None
    if isinstance(result, Reply):
        return result if result.text else None
    if isinstance(result, str):
        return Reply(result) if result else None
    raise TypeError(f"unsupported command result type: {type(result).__name__}")


def _utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def split_text(text: str, limit: int = MESSAGE_LIMIT, max_chunks: int = MAX_REPLY_CHUNKS) -> list[str]:
    """Telegram 길이 제한에 맞춰 줄 단위로 나눈다. 한 줄이 너무 길면 글자 단위로 자른다.
    결과가 `max_chunks`를 넘으면 마지막 조각을 생략 안내로 바꾼다."""
    chunks: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        while _utf16_len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            cut = _cut_utf16(line, limit)
            chunks.append(line[:cut])
            line = line[cut:]
        if _utf16_len(current) + _utf16_len(line) > limit:
            chunks.append(current)
            current = ""
        current += line
    if current:
        chunks.append(current)

    chunks = [c.rstrip("\n") for c in chunks if c.strip()]
    if len(chunks) > max_chunks:
        chunks = chunks[: max_chunks - 1] + ["(응답이 너무 길어 일부를 생략했습니다.)"]
    return chunks


def _cut_utf16(text: str, limit: int) -> int:
    units = 0
    for index, ch in enumerate(text):
        units += 2 if ord(ch) > 0xFFFF else 1
        if units > limit:
            return index
    return len(text)


# 기본 레지스트리다. `exts` 모듈은 `from tele_bot.commands import registry`로 명령을 등록한다.
registry = CommandRegistry()
