# Telegram Bot

python-telegram-bot 22 기반의 단체방용 봇 베이스다. long polling으로 동작하므로 들어오는 포트,
도메인, reverse proxy가 필요 없다. 명령 구조는 line-bot과 비슷하게 `exts/` 모듈에 데코레이터로 등록한다.

## 구조

| 경로 | 역할 |
| --- | --- |
| `bot.py` | 진입점. 설정 검증 → 로깅 → polling 시작 |
| `tele_bot/config.py` | 환경 변수 → `BotConfig` |
| `tele_bot/commands.py` | 명령 등록·파싱·접근 제어·오류 경계·응답 분할 (Telegram 라이브러리 비의존) |
| `tele_bot/app.py` | python-telegram-bot 연결부. update → `CommandContext`, 응답 전송, 단체방 이벤트 로그 |
| `tele_bot/logging_setup.py` | stdout 로그와 토큰 가리기 |
| `tele_bot/health.py` | polling heartbeat 파일과 healthcheck |
| `exts/` | 명령 모듈 (`basic`: start/help/ping/id, `admin`: status) |

## BotFather 설정

1. [@BotFather](https://t.me/BotFather)에서 `/newbot`으로 봇을 만들고 토큰을 `.env`의 `TELEGRAM_BOT_TOKEN`에 넣는다.
2. 단체방 초대 허용: `/setjoingroups` → Enable.
3. **privacy mode**를 정한다(`/setprivacy`).
   - Enable(기본): 단체방에서 `/명령@봇이름`, 봇 메시지에 대한 답장 등만 받는다. `.도움말` 같은
     텍스트 접두사 명령은 **동작하지 않는다**. 봇이 여럿인 방에서는 `/help`도 `@봇이름`을 붙여야 할 수 있다.
   - Disable: 모든 메시지를 받으므로 `.` 명령이 동작한다. 봇은 명령이 아닌 메시지를 저장하거나 기록하지 않는다.
   - 설정을 바꾼 뒤에는 봇을 단체방에서 **내보냈다가 다시 초대**해야 적용된다. 봇을 단체방 관리자로
     지정해도 모든 메시지를 받는다.

## 설정

`.env.example`을 `.env`로 복사해 채운다. `.env`는 git에 커밋하지 않는다.

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | (필수) | BotFather 토큰 |
| `ALLOWED_CHAT_IDS` | 빈 값 | 응답할 chat ID, 쉼표 구분. **비어 있으면 `/id` 외에는 응답하지 않는다** |
| `ADMIN_USER_IDS` | 빈 값 | 관리자 user ID. 관리자 명령과 관리자 개인 대화 허용 |
| `TEXT_COMMAND_PREFIX` | `.` | `/` 외의 명령 접두사. 빈 값이면 끈다 |
| `LOG_LEVEL` | `INFO` | `DEBUG`/`INFO`/`WARNING`/`ERROR` |
| `DROP_PENDING_UPDATES` | `true` | 시작 시 꺼져 있던 동안 쌓인 메시지를 버린다 |
| `SYNC_COMMANDS` | `true` | 시작 시 `/` 명령 메뉴를 Telegram에 등록한다 |
| `BOT_CONCURRENCY` | `8` | 동시에 처리할 update 수 |
| `HEARTBEAT_FILE` | `/tmp/tele-bot.heartbeat` | healthcheck용 파일 |

### 단체방 ID 확인

1. `ALLOWED_CHAT_IDS`를 비운 채 봇을 띄우고 단체방에 초대한다.
2. 단체방에서 `/id@봇이름`을 보내면 `chat_id`(음수)와 내 `user_id`를 답한다. 초대 시점의 chat ID는 로그에도 남는다.
3. 값을 `.env`에 넣고 봇을 다시 띄운다.

일반 그룹이 supergroup으로 바뀌면 chat ID가 바뀐다. 로그의 `Chat migrated` 경고를 보고 새 ID로 바꾼다.

## 명령

| 명령 | 별칭 | 설명 |
| --- | --- | --- |
| `/help` | `.도움말`, `.명령` | 명령 목록 |
| `/ping` | `.핑` | 응답 확인 |
| `/id` | `.아이디` | chat/user ID. 허용 목록과 무관하게 동작 |
| `/status` | `.상태` | 버전·uptime (관리자) |
| `/start` | | 개인 대화 시작 인사 (목록에서 숨김) |

모르는 명령에는 답하지 않는다. 단체방 일반 대화가 `.`으로 시작해도 조용히 무시한다.

## 명령 추가하기

`exts/` 아래에 모듈을 만들고 `registry.command`로 등록한 뒤 `exts/__init__.py`의 `_COMMAND_MODULES`에
이름을 추가한다. **이 목록에 없으면 등록되지 않는다.**

```python
# exts/hello.py
from tele_bot.commands import CommandContext, CommandError, registry


@registry.command("hello", "인사", description="인사하기")
async def hello(ctx: CommandContext) -> str:
    if not ctx.args:
        raise CommandError("사용법: /hello 이름")
    return f"안녕하세요, {ctx.args_text}님"
```

- 첫 이름이 대표 이름이다. 영문 소문자·숫자·`_` 이름은 `/` 메뉴에 등록되고, 모든 이름은 `/이름`과 `.이름` 양쪽으로 동작한다.
- 옵션: `admin_only=True`(관리자 전용), `hidden=True`(목록·메뉴에서 숨김), `any_chat=True`(허용 목록 밖에서도 동작. 꼭 필요할 때만).
- 반환값은 `str`, `Reply(text, parse_mode=...)` 또는 `None`(무응답)이다. 기본은 일반 텍스트이며,
  `parse_mode="HTML"`을 쓸 때 사용자 입력은 `html.escape`한다.
- `CommandError("안내")`는 사용자에게 그 문구만 보여준다. 그 밖의 예외는 공통 안내 문구로 답하고 원인은 로그에만 남긴다.
- 응답은 Telegram 4,096자 제한에 맞춰 줄 단위로 나누며 최대 5개 메시지까지 보낸다.
- 단체방에서는 원 메시지에 답장 형태로 보내고, 포럼 topic에서는 같은 topic에 보낸다. 링크 미리보기는 끈다.
- 핸들러는 `async`다. 외부 HTTP는 `httpx.AsyncClient`를 쓰거나 동기 코드는 `asyncio.to_thread`로 감싸
  이벤트 루프를 막지 않는다. 항상 timeout을 지정한다.
- 사진 전송 등 텍스트 외 응답이 필요하면 `ctx.message.reply_photo(...)`처럼 `ctx.message`/`ctx.bot`을 직접 쓰고 `None`을 반환한다.

코드를 바꾸면 이미지를 다시 빌드하고 컨테이너를 교체해야 반영된다(실행 중 리로드 없음).

## 로컬 실행

아래는 별도 로컬 개발 환경 기준이다. 운영 서버에는 적용하지 않는다.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # 값을 채운다
set -a; . ./.env; set +a
python bot.py
```

Docker로는 `docker compose up -d --build` 후 `docker compose ps`가 healthy이면 정상이다.

## 테스트

```bash
python -m pytest -q
# 또는
docker build --target dev -t tele-bot:dev . && docker run --rm --network none tele-bot:dev
```

`tests/test_app.py`는 가짜 Bot API를 끼워 토큰·네트워크 없이 메시지 수신부터 응답 전송까지 확인한다.

## 보안·운영 메모

- Bot API URL에는 토큰이 들어간다. `httpx`/`httpcore` 로그는 WARNING 이상만 남기고, 모든 로그 출력에서 토큰 형식 문자열을 가린다.
- 기본값은 fail-closed다. 허용 목록 밖 단체방에 누가 초대해도 `/id` 외에는 응답하지 않는다.
- 익명 관리자/채널 명의 메시지는 사용자를 특정할 수 없으므로 관리자 명령을 쓸 수 없다.
- 토큰이 노출되면 BotFather `/revoke`로 재발급한다.
- 같은 토큰으로 polling 프로세스를 두 개 띄우면 `Conflict` 오류가 난다. 한 번에 하나만 실행한다.
- 컨테이너는 read-only root, `/tmp` tmpfs, capability 전부 제거, 비root 사용자로 실행한다.
