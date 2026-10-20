"""运行时路径：源码运行与 PyInstaller 打包后的 exe 都适用。

- app_dir()      exe 所在目录（源码模式 = 本文件目录）
- resource_path() 打包进去的只读资源（如模型），冻结时在 sys._MEIPASS
- data_dir()    可写数据目录：优先 exe 旁的 data/，不可写则退到 %APPDATA%\ReadScreen
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*parts)


def data_dir() -> Path:
    candidates = [app_dir() / "data"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "ReadScreen" / "data")
    candidates.append(Path.home() / ".read_screen" / "data")

    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return candidate
        except OSError:
            continue

    fallback = Path.cwd() / "data"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback
