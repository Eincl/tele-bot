from tele_bot.commands import SLASH_NAME_RE, Command, CommandContext, registry


@registry.command("start", hidden=True)
async def start(ctx: CommandContext) -> str:
    return "안녕하세요! /help 로 사용할 수 있는 명령을 볼 수 있습니다."


@registry.command("help", "도움말", "명령", description="명령 목록")
async def show_help(ctx: CommandContext) -> str:
    lines = ["사용할 수 있는 명령"]
    for command in registry.visible(is_admin=ctx.is_admin):
        lines.append(f"{_usage(command, ctx.text_prefix)} — {command.description or '-'}")
    return "\n".join(lines)


@registry.command("ping", "핑", description="봇 응답 확인")
async def ping(ctx: CommandContext) -> str:
    return "pong"


# 허용 목록에 없는 단체방에서도 동작한다. 봇을 단체방에 초대한 뒤 ALLOWED_CHAT_IDS에 넣을 ID를 확인한다.
@registry.command("id", "아이디", description="chat/user ID 확인", any_chat=True)
async def show_id(ctx: CommandContext) -> str:
    return f"chat_id: {ctx.chat_id}\nchat_type: {ctx.chat_type}\nuser_id: {ctx.user_id if ctx.user_id is not None else '(익명)'}"


def _usage(command: Command, text_prefix: str) -> str:
    slash = [f"/{n}" for n in command.names if SLASH_NAME_RE.match(n)]
    text = [f"{text_prefix}{n}" for n in command.names if not SLASH_NAME_RE.match(n)] if text_prefix else []
    return " ".join(slash + text) or f"/{command.name}"
