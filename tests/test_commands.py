import asyncio
import logging

import pytest

from tele_bot.commands import (
    ADMIN_ONLY_MESSAGE,
    INTERNAL_ERROR_MESSAGE,
    MESSAGE_LIMIT,
    AccessPolicy,
    CommandContext,
    CommandError,
    CommandRegistry,
    Dispatcher,
    ParsedCommand,
    Reply,
    parse_command,
    split_text,
)

GROUP = -1001
OTHER_GROUP = -1002
ADMIN = 10
MEMBER = 20


def parse(text, prefix="."):
    return parse_command(text, bot_username="TestBot", text_prefix=prefix)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/help", ParsedCommand("help", (), "")),
        ("/Help@testbot  a  b", ParsedCommand("help", ("a", "b"), "a  b")),
        (".날씨 인천 내일", ParsedCommand("날씨", ("인천", "내일"), "인천 내일")),
        ("/ping\nsecond line", ParsedCommand("ping", ("second", "line"), "second line")),
    ],
)
def test_parse_command(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize("text", ["", "hello", "/help@OtherBot", ". 안녕", "...", "./x", "//x", "/@TestBot", "/"])
def test_parse_ignores_non_commands(text):
    assert parse(text) is None


def test_parse_without_text_prefix():
    assert parse(".help", prefix="") is None
    assert parse("/help", prefix="") == ParsedCommand("help", (), "")


def test_registry_rejects_duplicates_and_bad_names():
    reg = CommandRegistry()
    reg.command("help", "도움말")(_noop)
    with pytest.raises(ValueError):
        reg.command("HELP")(_noop)
    with pytest.raises(ValueError):
        reg.command("a b")(_noop)
    with pytest.raises(ValueError):
        reg.command("x", "X")(_noop)
    assert reg.get("도움말").name == "help"


def test_menu_entries_skip_admin_hidden_and_non_ascii():
    reg = CommandRegistry()
    reg.command("help", "도움말", description="목록")(_noop)
    reg.command("날씨", "weather", description="날씨")(_noop)
    reg.command("한글만")(_noop)
    reg.command("status", admin_only=True)(_noop)
    reg.command("start", hidden=True)(_noop)
    assert reg.menu_entries() == [("help", "목록"), ("weather", "날씨")]


def test_dispatch_access_rules():
    reg = CommandRegistry()
    reg.command("ping")(_const("pong"))
    reg.command("id", any_chat=True)(_const("id"))
    reg.command("status", admin_only=True)(_const("ok"))
    d = Dispatcher(reg, AccessPolicy([GROUP], [ADMIN]))

    assert run(d, "ping", ctx(GROUP)) == Reply("pong")
    assert run(d, "ping", ctx(OTHER_GROUP)) is None
    assert run(d, "id", ctx(OTHER_GROUP)) == Reply("id")
    assert run(d, "unknown", ctx(GROUP)) is None
    assert run(d, "status", ctx(GROUP)) == Reply(ADMIN_ONLY_MESSAGE)
    assert run(d, "status", ctx(GROUP, user_id=ADMIN)) == Reply("ok")
    # 관리자 개인 대화는 허용 목록 없이 열리고, 일반 사용자 개인 대화는 닫힌다.
    assert run(d, "ping", ctx(ADMIN, chat_type="private", user_id=ADMIN)) == Reply("pong")
    assert run(d, "ping", ctx(MEMBER, chat_type="private")) is None


def test_dispatch_handles_errors(caplog):
    reg = CommandRegistry()

    async def user_error(c):
        raise CommandError("도시 이름을 입력하세요.")

    async def crash(c):
        raise RuntimeError("secret upstream body")

    async def bad_type(c):
        return {"x": 1}

    reg.command("user_error")(user_error)
    reg.command("crash")(crash)
    reg.command("bad")(bad_type)
    reg.command("empty")(_const(""))
    d = Dispatcher(reg, AccessPolicy([GROUP], []))

    assert run(d, "user_error", ctx(GROUP)) == Reply("도시 이름을 입력하세요.")
    with caplog.at_level(logging.ERROR):
        assert run(d, "crash", ctx(GROUP)) == Reply(INTERNAL_ERROR_MESSAGE)
    assert "secret upstream body" not in INTERNAL_ERROR_MESSAGE
    assert run(d, "bad", ctx(GROUP)) == Reply(INTERNAL_ERROR_MESSAGE)
    assert run(d, "empty", ctx(GROUP)) is None


def test_split_text_respects_limits():
    assert split_text("hello") == ["hello"]
    long_line = "가" * (MESSAGE_LIMIT + 10)
    chunks = split_text(long_line)
    assert [len(c) for c in chunks] == [MESSAGE_LIMIT, 10]

    # 이모지는 UTF-16 2단위다.
    emoji = "😀" * MESSAGE_LIMIT
    assert all(len(c.encode("utf-16-le")) // 2 <= MESSAGE_LIMIT for c in split_text(emoji))

    lines = "\n".join(["x" * 100] * 50)
    chunks = split_text(lines, limit=1000)
    assert all(len(c) <= 1000 for c in chunks)
    assert len(chunks) == 5
    assert chunks[-1].startswith("(응답이 너무 길어")


async def _noop(c):
    return None


def _const(value):
    async def handler(c):
        return value
    return handler


def ctx(chat_id, chat_type="supergroup", user_id=MEMBER):
    return CommandContext(chat_id=chat_id, chat_type=chat_type, user_id=user_id, user_name="u",
                          is_admin=user_id == ADMIN)


def run(dispatcher, name, context):
    return asyncio.run(dispatcher.dispatch(ParsedCommand(name, (), ""), context))
