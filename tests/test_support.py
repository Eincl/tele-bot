import asyncio
import logging
import os
import time

import pytest

from tele_bot import health
from tele_bot.commands import CommandContext, registry
from tele_bot.config import ConfigError, load_config
from tele_bot.logging_setup import REDACTED, RedactingFormatter, redact

FAKE_TOKEN = "123456789:AAH" + "x" * 32


def test_load_config_parses_values():
    config = load_config({
        "TELEGRAM_BOT_TOKEN": FAKE_TOKEN,
        "ALLOWED_CHAT_IDS": "-1001, -1002,",
        "ADMIN_USER_IDS": "10",
        "TEXT_COMMAND_PREFIX": "!",
        "DROP_PENDING_UPDATES": "false",
        "LOG_LEVEL": "debug",
    })
    assert config.allowed_chat_ids == {-1001, -1002}
    assert config.admin_user_ids == {10}
    assert config.text_command_prefix == "!"
    assert config.drop_pending_updates is False
    assert config.log_level == "DEBUG"
    assert FAKE_TOKEN not in repr(config)


def test_load_config_defaults_are_fail_closed():
    config = load_config({"TELEGRAM_BOT_TOKEN": FAKE_TOKEN})
    assert config.allowed_chat_ids == frozenset()
    assert config.admin_user_ids == frozenset()
    assert config.text_command_prefix == "."


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"TELEGRAM_BOT_TOKEN": "  "},
        {"TELEGRAM_BOT_TOKEN": FAKE_TOKEN, "ALLOWED_CHAT_IDS": "abc"},
        {"TELEGRAM_BOT_TOKEN": FAKE_TOKEN, "TEXT_COMMAND_PREFIX": "/"},
        {"TELEGRAM_BOT_TOKEN": FAKE_TOKEN, "SYNC_COMMANDS": "maybe"},
        {"TELEGRAM_BOT_TOKEN": FAKE_TOKEN, "BOT_CONCURRENCY": "0"},
    ],
)
def test_load_config_rejects_invalid(env):
    with pytest.raises(ConfigError) as exc:
        load_config(env)
    assert FAKE_TOKEN not in str(exc.value)


def test_redact_hides_token_in_messages_and_tracebacks():
    url = f"https://api.telegram.org/bot{FAKE_TOKEN}/getUpdates"
    assert FAKE_TOKEN not in redact(url)
    assert REDACTED in redact(url)

    formatter = RedactingFormatter("%(message)s", token="custom-token-value")
    try:
        raise RuntimeError(url)
    except RuntimeError:
        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "custom-token-value %s", (url,), None)
        import sys
        record.exc_info = sys.exc_info()
    output = formatter.format(record)
    assert FAKE_TOKEN not in output
    assert "custom-token-value" not in output


def test_heartbeat_freshness(tmp_path):
    path = tmp_path / "hb"
    assert not health.is_fresh(path)
    health.touch(path)
    assert health.is_fresh(path)
    old = time.time() - health.MAX_AGE_SECONDS - 5
    os.utime(path, (old, old))
    assert not health.is_fresh(path)
    health.clear(path)
    health.clear(path)
    assert not path.exists()


def test_builtin_commands_load():
    import exts

    exts.load()
    exts.load()
    for name in ("help", "도움말", "ping", "id", "status", "start"):
        assert registry.get(name) is not None
    menu = dict(registry.menu_entries())
    assert "help" in menu and "status" not in menu and "start" not in menu

    member = CommandContext(chat_id=-1, chat_type="group", user_id=1, user_name="u", text_prefix=".")
    text = asyncio.run(registry.get("help").handler(member))
    assert "/help .도움말 .명령" in text
    assert "/status" not in text
