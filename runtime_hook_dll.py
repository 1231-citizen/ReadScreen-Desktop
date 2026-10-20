import os
import sys

_base = getattr(sys, "_MEIPASS", None)
if _base:
    for _sub in ("", os.path.join("onnxruntime", "capi"), os.path.join("PyQt5", "Qt5", "bin")):
        _path = os.path.join(_base, _sub) if _sub else _base
        if os.path.isdir(_path):
            try:
                os.add_dll_directory(_path)
            except OSError:
                pass
    os.environ["PATH"] = _base + os.pathsep + os.environ.get("PATH", "")
