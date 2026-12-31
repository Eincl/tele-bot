"""명령 모듈 모음.

새 모듈을 만들면 `_COMMAND_MODULES`에 이름을 추가한다. 이 목록에 없으면 등록되지 않는다.
"""

import importlib

_COMMAND_MODULES = (
    "basic",
    "admin",
)


def load() -> None:
    # 모듈은 import 시점에 기본 레지스트리에 등록되므로 여러 번 호출해도 중복 등록되지 않는다.
    for name in _COMMAND_MODULES:
        importlib.import_module(f"{__name__}.{name}")
