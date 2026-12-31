#!/usr/bin/env python3

import sys

from tele_bot.config import ConfigError, load_config
from tele_bot.logging_setup import configure_logging


def main() -> int:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    configure_logging(config.log_level, config.token)

    # python-telegram-bot은 설정 검증 뒤에 불러온다. 설정 오류를 라이브러리 없이도 보여주기 위함이다.
    from tele_bot.app import run

    # long polling으로 동작한다. 들어오는 포트나 reverse proxy가 필요 없다.
    # SIGTERM/SIGINT를 받으면 polling을 멈추고 정상 종료한다.
    run(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
