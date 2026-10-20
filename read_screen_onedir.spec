# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

# conda 环境的 Python 扩展把依赖 DLL 放在 Library/bin，PyInstaller 默认不会收集，
# 缺了 ffi/libexpat 等会导致打包后的 exe 启动即失败。
_conda_bin = Path(sys.executable).resolve().parent / "Library" / "bin"
_needed = [
    "ffi.dll", "ffi-7.dll", "ffi-8.dll",
    "expat.dll", "libexpat.dll",
    "bzip2.dll", "libbz2.dll", "liblzma.dll", "zlib.dll", "sqlite3.dll",
    "libssl-3-x64.dll", "libcrypto-3-x64.dll",
]
_extra_binaries = [(str(_conda_bin / name), ".") for name in _needed if (_conda_bin / name).is_file()]

ort_datas, ort_binaries, ort_hidden = collect_all("onnxruntime")

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=ort_binaries + _extra_binaries,
    datas=[("models/board_yolo.onnx", "models")] + ort_datas,
    hiddenimports=ort_hidden + ["onnxruntime", "onnxruntime.capi._pybind_state"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=["runtime_hook_dll.py"],
    excludes=[
        "torch", "torchvision", "ultralytics", "matplotlib", "scipy", "pandas",
        "IPython", "jupyter", "notebook", "cv2", "sklearn", "tkinter",
    ],
    noarchive=False,
    optimize=0,
)

# PyInstaller 会混用不同来源的 MSVCP140/1（14.51 与 14.44），
# 导致 onnxruntime 报 “DLL 初始化例程失败”，统一用 System32 的同一套。
_sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
_vc_names = [
    "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
    "msvcp140_atomic_wait.dll", "msvcp140_codecvt_ids.dll",
    "vcruntime140.dll", "vcruntime140_1.dll", "vcruntime140_threads.dll",
]
_vc_lower = {name.lower() for name in _vc_names}
a.binaries = [entry for entry in a.binaries if Path(entry[0]).name.lower() not in _vc_lower]
for _name in _vc_names:
    _file = _sys32 / _name
    if _file.is_file():
        a.binaries.append((_name, str(_file), "BINARY"))

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ReadScreen",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/app.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ReadScreenDir",
)
