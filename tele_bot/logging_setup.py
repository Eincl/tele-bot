import logging
import re
import sys

# Bot API 요청 URL은 `https://api.telegram.org/bot<TOKEN>/method` 형태라서 HTTP 클라이언트 로그나
# 예외 메시지에 토큰이 섞일 수 있다. 출력 직전에 토큰 형식 문자열을 모두 가린다.
_TOKEN_RE = re.compile(r"\d{5,}:[A-Za-z0-9_-]{30,}")
REDACTED = "<redacted>"


def redact(text: str, token: str | None = None) -> str:
    if token:
        text = text.replace(token, REDACTED)
    return _TOKEN_RE.sub(REDACTED, text)


class RedactingFormatter(logging.Formatter):
    def __init__(self, fmt: str, token: str | None = None) -> None:
        super().__init__(fmt)
        self._token = token

    def format(self, record: logging.LogRecord) -> str:
        # traceback(exc_text)까지 포함한 최종 문자열을 가린다.
        return redact(super().format(record), self._token)


def configure_logging(level: str = "INFO", token: str | None = None) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s", token))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # httpx는 INFO 수준에서 요청 URL 전체(토큰 포함)를 남긴다. 가리기와 별개로 아예 끈다.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
