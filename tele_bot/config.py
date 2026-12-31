import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class BotConfig:
    token: str = field(repr=False)
    # 봇이 응답할 chat ID 목록이다. 비어 있으면 아무 단체방에서도 응답하지 않는다(fail-closed).
    # 단체방 ID는 음수다. `/id` 명령은 이 목록과 무관하게 동작하므로 ID 확인에 쓴다.
    allowed_chat_ids: frozenset[int] = frozenset()
    # 관리자 명령을 쓸 수 있는 Telegram user ID 목록이다. 관리자는 개인 대화에서도 응답을 받는다.
    admin_user_ids: frozenset[int] = frozenset()
    # `/` 외에 추가로 인식할 텍스트 명령 접두사다. 한글 명령(`.도움말`)에 쓴다. 빈 값이면 끈다.
    text_command_prefix: str = "."
    log_level: str = "INFO"
    # 봇이 꺼져 있던 동안 쌓인 메시지를 시작 시 버린다. 재시작 직후 밀린 명령에 몰아서 답하지 않게 한다.
    drop_pending_updates: bool = True
    # 시작 시 `/` 명령 메뉴를 Telegram에 등록한다.
    sync_commands: bool = True
    heartbeat_file: Path = Path("/tmp/tele-bot.heartbeat")
    # 동시에 처리할 update 수다. 느린 외부 API 명령 하나가 다른 명령을 막지 않게 한다.
    concurrency: int = 8


_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def _require(name: str, env: Mapping[str, str]) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ConfigError(f"Missing required environment variable: {name}")
    return value


def _parse_ids(name: str, env: Mapping[str, str]) -> frozenset[int]:
    raw = env.get(name, "")
    ids = set()
    for item in raw.replace(" ", "").split(","):
        if not item:
            continue
        try:
            ids.add(int(item))
        except ValueError as exc:
            raise ConfigError(f"{name} must be a comma-separated list of integers") from exc
    return frozenset(ids)


def _parse_bool(name: str, env: Mapping[str, str], default: bool) -> bool:
    raw = env.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    raise ConfigError(f"{name} must be a boolean (true/false)")


def _parse_int(name: str, env: Mapping[str, str], default: int, minimum: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}")
    return value


def load_config(env: Mapping[str, str] | None = None) -> BotConfig:
    """시작 시 한 번 환경 변수에서 읽는다. 값은 오류 메시지에 포함하지 않는다."""
    env = os.environ if env is None else env

    prefix = env.get("TEXT_COMMAND_PREFIX", ".").strip()
    if prefix.startswith("/") or any(ch.isspace() for ch in prefix) or len(prefix) > 3:
        raise ConfigError("TEXT_COMMAND_PREFIX must be up to 3 non-space characters other than '/'")

    log_level = env.get("LOG_LEVEL", "INFO").strip().upper() or "INFO"
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        raise ConfigError("LOG_LEVEL must be one of DEBUG, INFO, WARNING, ERROR")

    return BotConfig(
        token=_require("TELEGRAM_BOT_TOKEN", env),
        allowed_chat_ids=_parse_ids("ALLOWED_CHAT_IDS", env),
        admin_user_ids=_parse_ids("ADMIN_USER_IDS", env),
        text_command_prefix=prefix,
        log_level=log_level,
        drop_pending_updates=_parse_bool("DROP_PENDING_UPDATES", env, True),
        sync_commands=_parse_bool("SYNC_COMMANDS", env, True),
        heartbeat_file=Path(env.get("HEARTBEAT_FILE", "").strip() or "/tmp/tele-bot.heartbeat"),
        concurrency=_parse_int("BOT_CONCURRENCY", env, 8, 1),
    )
