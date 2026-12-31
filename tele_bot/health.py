"""컨테이너 healthcheck용 heartbeat.

봇은 long polling으로 동작해 HTTP 포트가 없다. 대신 polling이 살아 있는 동안 주기적으로 파일을
갱신하고, healthcheck는 `python -m tele_bot.health`로 그 파일의 갱신 시각만 본다.
토큰이나 네트워크가 필요하지 않다.
"""

import os
import sys
import time
from pathlib import Path

DEFAULT_FILE = Path("/tmp/tele-bot.heartbeat")
INTERVAL_SECONDS = 15
MAX_AGE_SECONDS = 90


def touch(path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(f"{int(time.time())}\n")
    os.replace(tmp, path)


def clear(path: Path) -> None:
    # 같은 컨테이너에서 재시작했을 때 이전 프로세스의 파일로 healthy가 되지 않게 한다.
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def is_fresh(path: Path, max_age: float = MAX_AGE_SECONDS, now: float | None = None) -> bool:
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return False
    now = time.time() if now is None else now
    return now - mtime <= max_age


def main() -> int:
    path = Path(os.environ.get("HEARTBEAT_FILE", "").strip() or DEFAULT_FILE)
    if is_fresh(path):
        return 0
    print("heartbeat missing or stale", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
