"""FEN 输出与后台识别线程。

- FenWriter：把识别结果写成 data/fen/current.fen，并追加 history.jsonl；
- RecognitionWorker：常驻后台线程，模型只加载一次，界面不卡顿。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from PIL import Image
from PyQt5.QtCore import QThread, pyqtSignal

from board_reader import BoardReader, BoardResult
from monitor import DATA_DIR

FEN_DIR = DATA_DIR / "fen"
CURRENT_FEN = FEN_DIR / "current.fen"
HISTORY_JSONL = FEN_DIR / "history.jsonl"
HISTORY_MAX_BYTES = 512 * 1024
HISTORY_KEEP_LINES = 400


class FenWriter:
    """把识别结果落盘；文件名固定，内容随画面更新。"""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = Path(directory or FEN_DIR)
        self.current_path = self.directory / "current.fen"
        self.history_path = self.directory / "history.jsonl"
        self.last_changed = False

    def ensure_dir(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, result: BoardResult, side: str, note: str = "") -> Path | None:
        if not result.ok or not result.fen:
            return None
        self.ensure_dir()
        line = result.fen_line(side)
        self.last_changed = True
        try:
            if self.current_path.exists() and self.current_path.read_text(encoding="utf-8").strip() == line:
                self.last_changed = False
                return self.current_path
        except OSError:
            pass
        self.current_path.write_text(line + "\n", encoding="utf-8")
        record = {
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "fen": result.fen,
            "side": side,
            "pieces": result.pieces,
            "mean_conf": round(result.mean_conf, 4),
            "rotated": result.rotated,
            "elapsed_ms": round(result.elapsed_ms, 1),
            "note": note,
        }
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._trim_history()
        return self.current_path

    def _trim_history(self) -> None:
        try:
            if self.history_path.stat().st_size <= HISTORY_MAX_BYTES:
                return
            lines = self.history_path.read_text(encoding="utf-8").splitlines()
            kept = lines[-HISTORY_KEEP_LINES:]
            self.history_path.write_text("\n".join(kept) + "\n", encoding="utf-8")
        except OSError:
            pass


class RecognitionWorker(QThread):
    """后台识别线程：request() 只保留最新一帧，避免积压。"""

    result_ready = pyqtSignal(object)

    def __init__(self, reader: BoardReader, parent=None) -> None:
        super().__init__(parent)
        self._reader = reader
        self._condition = threading.Condition()
        self._pending: Image.Image | None = None
        self._stopping = False

    def request(self, image: Image.Image) -> None:
        with self._condition:
            self._pending = image.copy()
            self._condition.notify()

    def stop(self) -> None:
        with self._condition:
            self._stopping = True
            self._pending = None
            self._condition.notify()
        self.wait(3000)

    def run(self) -> None:  # noqa: D401 - Qt 线程入口
        while True:
            with self._condition:
                while self._pending is None and not self._stopping:
                    self._condition.wait()
                if self._stopping:
                    return
                image = self._pending
                self._pending = None
            result = self._reader.recognize(image)
            self.result_ready.emit(result)
