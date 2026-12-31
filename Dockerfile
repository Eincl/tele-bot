# 운영 배포 시에는 검증한 base image digest로 고정한다(`python:3.12-slim@sha256:...`).
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Seoul

# 로그 시각을 Asia/Seoul로 남기기 위해 tzdata가 필요하다.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py ./
COPY tele_bot ./tele_bot
COPY exts ./exts

RUN useradd --create-home --uid 10001 app
USER app

# long polling이라 열어 둘 포트가 없다. 상태는 heartbeat 파일로 확인한다.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-m", "tele_bot.health"]

CMD ["python", "bot.py"]


# 테스트 전용 스테이지다. 운영 이미지에는 pytest와 tests/가 들어가지 않는다.
#   docker build --target dev -t tele-bot:dev .
#   docker run --rm --network none tele-bot:dev
FROM runtime AS dev

USER root
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY pytest.ini ./
COPY tests ./tests
USER app

# 테스트는 가짜 Bot API를 쓰므로 토큰과 네트워크가 필요 없다.
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
