import platform
import time
from datetime import timedelta

from tele_bot import __version__
from tele_bot.commands import CommandContext, registry

_STARTED_AT = time.monotonic()


@registry.command("status", "상태", description="봇 상태 (관리자)", admin_only=True)
async def status(ctx: CommandContext) -> str:
    uptime = timedelta(seconds=int(time.monotonic() - _STARTED_AT))
    return (
        f"tele-bot {__version__}\n"
        f"uptime: {uptime}\n"
        f"commands: {len(registry)}\n"
        f"python: {platform.python_version()}"
    )
