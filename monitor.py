"""屏幕区域采集与变化检测引擎。

界面层只负责显示；采集、差分、事件判定都在后台线程里完成，
通过 Qt 信号把最新画面与状态送回主线程。
"""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageGrab
from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtGui import QImage

from runtime_paths import app_dir, data_dir

BASE_DIR = app_dir()
DATA_DIR = data_dir()
EVENT_DIR = DATA_DIR / "events"
LOG_PATH = DATA_DIR / "events.jsonl"

CAPTURE_FPS = 10            # 采样帧率（固定）
DIFF_PIXEL = 18             # 单像素灰度差超过它才算变化
EVENT_COOLDOWN_MS = 1200    # 画面安静多久后结束一次变化
MIN_EVENT_MS = 600          # 太短的变化不记录
MAX_EVENTS = 200            # 只保留最近 200 条
PREVIEW_MAX_WIDTH = 1600    # 预览画面的最大宽度


def enable_dpi_awareness() -> None:
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def desktop_bounds() -> dict[str, int]:
    """整个虚拟桌面（多显示器时 x / y 可能为负）。"""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        return {
            "x": int(user32.GetSystemMetrics(76)),
            "y": int(user32.GetSystemMetrics(77)),
            "w": int(user32.GetSystemMetrics(78)),
            "h": int(user32.GetSystemMetrics(79)),
        }
    except Exception:
        image = ImageGrab.grab(all_screens=True)
        return {"x": 0, "y": 0, "w": image.width, "h": image.height}


def grab_region(region: dict[str, int], desktop: dict[str, int]) -> Image.Image:
    x, y, w, h = region["x"], region["y"], region["w"], region["h"]
    image = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    if image.size != (w, h):
        # 个别缩放 / 多屏组合下 bbox 尺寸不符，退化为整屏裁剪。
        full = ImageGrab.grab(all_screens=True)
        left, top = x - desktop["x"], y - desktop["y"]
        image = full.crop((left, top, left + w, top + h))
    return image.convert("RGB")


def to_qimage(image: Image.Image, max_width: int = PREVIEW_MAX_WIDTH) -> QImage:
    if max_width and image.width > max_width:
        scale = max_width / image.width
        image = image.resize((max_width, max(1, round(image.height * scale))), Image.BILINEAR)
    rgb = image.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    return QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format_RGB888).copy()


def now_ms() -> int:
    return int(time.time() * 1000)


def iso_time(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000).astimezone().isoformat(timespec="seconds")


class Monitor(QObject):
    frame_ready = pyqtSignal(QImage)
    state_changed = pyqtSignal(dict)
    event_recorded = pyqtSignal(dict)
    error_raised = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        EVENT_DIR.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._region: dict[str, int] | None = None
        self._sensitivity = 1.0
        self._save_snapshots = True
        self._running = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        self._ratio = 0.0
        self._recent_ratios: deque[float] = deque(maxlen=4)
        self._started_ms: int | None = None
        self._error: str | None = None
        self._frame_ts: int | None = None
        self._reset_baseline = True
        self._active: dict[str, Any] | None = None
        self._epoch = 0
        self._latest: Image.Image | None = None
        self._events: list[dict[str, Any]] = self._load_events()

    # ------------------------------------------------------------------ 对外状态

    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def region(self) -> dict[str, int] | None:
        with self._lock:
            return dict(self._region) if self._region else None

    def sensitivity(self) -> float:
        with self._lock:
            return self._sensitivity

    def save_snapshots(self) -> bool:
        with self._lock:
            return self._save_snapshots

    def stats(self) -> dict[str, Any]:
        with self._lock:
            active = None
            if self._active:
                active = {
                    "started_ms": self._active["started_ms"],
                    "peak_ratio": round(self._active["peak"], 2),
                    "duration_ms": now_ms() - self._active["started_ms"],
                }
            return {
                "running": self._running,
                "region": dict(self._region) if self._region else None,
                "ratio": round(max(self._recent_ratios, default=self._ratio), 2),
                "event_count": len(self._events),
                "active_event": active,
                "started_ms": self._started_ms,
                "error": self._error,
                "frame_ts": self._frame_ts,
                "settings": {
                    "change_pct": self._sensitivity,
                    "save_snapshots": self._save_snapshots,
                },
            }

    def emit_state(self) -> None:
        self.state_changed.emit(self.stats())

    # ------------------------------------------------------------------ 区域与启停

    def set_region(self, region: dict[str, Any]) -> dict[str, int]:
        desktop = desktop_bounds()
        try:
            x = int(region["x"])
            y = int(region["y"])
            w = int(region["w"])
            h = int(region["h"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("区域参数不合法") from exc

        left = max(desktop["x"], min(x, desktop["x"] + desktop["w"] - 16))
        top = max(desktop["y"], min(y, desktop["y"] + desktop["h"] - 16))
        right = max(left + 16, min(x + w, desktop["x"] + desktop["w"]))
        bottom = max(top + 16, min(y + h, desktop["y"] + desktop["h"]))
        if right - left < 16 or bottom - top < 16:
            raise ValueError("框选区域太小（至少 16×16 像素）")

        clean = {"x": left, "y": top, "w": right - left, "h": bottom - top}
        with self._lock:
            if self._active:
                self._remove_files(self._active)
                self._active = None
            self._epoch += 1
            self._region = clean
            self._latest = None
            self._reset_baseline = True
            self._ratio = 0.0
            self._recent_ratios.clear()
            self._frame_ts = None
            self._error = None
        self.frame_ready.emit(QImage())
        self.emit_state()
        return clean

    def set_sensitivity(self, change_pct: float) -> float:
        with self._lock:
            self._sensitivity = round(max(0.2, min(20.0, float(change_pct))), 1)
            value = self._sensitivity
        return value

    def set_save_snapshots(self, enabled: bool) -> bool:
        with self._lock:
            self._save_snapshots = bool(enabled)
            return self._save_snapshots

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            if not self._region:
                raise ValueError("请先框选屏幕区域")
            self._running = True
            self._error = None
            self._ratio = 0.0
            self._recent_ratios.clear()
            self._started_ms = now_ms()
            self._reset_baseline = True
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="screen-monitor", daemon=True)
            self._thread.start()
        self.emit_state()

    def stop(self) -> None:
        with self._lock:
            was_running = self._running
            thread = self._thread
        self._stop.set()
        if thread:
            thread.join(timeout=2.0)
        with self._lock:
            self._thread = None
            self._running = False
        if was_running:
            self.emit_state()

    # ------------------------------------------------------------------ 记录

    def events(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._events]

    def clear_events(self) -> int:
        with self._lock:
            self._epoch += 1
            if self._active:
                self._remove_files(self._active)
                self._active = None
            count = len(self._events)
            self._events = []
            try:
                LOG_PATH.write_text("", encoding="utf-8")
            except OSError:
                pass
            for path in EVENT_DIR.glob("*.jpg"):
                try:
                    path.unlink()
                except OSError:
                    pass
        self.emit_state()
        return count

    def snapshot_path(self, event: dict[str, Any]) -> Path | None:
        relative = event.get("snapshot")
        if not relative:
            return None
        path = (DATA_DIR / relative).resolve()
        if EVENT_DIR.resolve() not in path.parents:
            return None
        return path if path.is_file() else None

    def desktop_image(self) -> tuple[Image.Image, dict[str, int]]:
        desktop = desktop_bounds()
        return ImageGrab.grab(all_screens=True).convert("RGB"), desktop

    def latest_image(self) -> Image.Image | None:
        """最近一帧原始画面（未缩放），用于棋盘识别。"""
        with self._lock:
            return self._latest.copy() if self._latest is not None else None

    def capture_once(self) -> Image.Image | None:
        """立即抓取当前监测区域（监测暂停时也能用）。"""
        with self._lock:
            region = dict(self._region) if self._region else None
        if region is None:
            return None
        try:
            return grab_region(region, desktop_bounds())
        except Exception:
            return None

    # ------------------------------------------------------------------ 采集线程

    def _loop(self) -> None:
        interval = 1.0 / CAPTURE_FPS
        prev: np.ndarray | None = None
        last_active = 0
        last_state = 0.0
        fails = 0
        last_error = ""

        while not self._stop.is_set():
            began = time.perf_counter()
            with self._lock:
                region = dict(self._region) if self._region else None
                sensitivity = self._sensitivity
                reset = self._reset_baseline
                self._reset_baseline = False

            if region is None:
                break

            desktop = desktop_bounds()
            try:
                image = grab_region(region, desktop)
                fails = 0
            except Exception as exc:  # 锁屏、显示器变化等
                fails += 1
                last_error = f"{type(exc).__name__}: {exc}"
                with self._lock:
                    self._error = f"采集失败：{last_error}"
                if fails >= 5:
                    break
                self._stop.wait(0.5)
                continue

            gray = np.asarray(image.convert("L"))
            if reset or prev is None or prev.shape != gray.shape:
                ratio = 0.0
            else:
                diff = np.maximum(gray, prev) - np.minimum(gray, prev)
                ratio = float(np.count_nonzero(diff > DIFF_PIXEL)) / diff.size * 100.0
            prev = gray

            preview = to_qimage(image)
            stamp = now_ms()
            with self._lock:
                self._latest = image
            self.frame_ready.emit(preview)

            closed: dict[str, Any] | None = None
            with self._lock:
                self._ratio = ratio
                self._recent_ratios.append(ratio)
                self._frame_ts = stamp
                if self._active is not None and self._active.get("epoch") != self._epoch:
                    # 记录被清空：丢弃仍在进行的这一段。
                    self._active = None
                if ratio >= sensitivity:
                    last_active = stamp
                    if self._active is None:
                        self._active = {
                            "started_ms": stamp,
                            "peak": ratio,
                            "epoch": self._epoch,
                        }
                        if self._save_snapshots:
                            self._active.update(self._save_snapshot(image))
                        else:
                            self._active.update({"snapshot": None, "thumb": None})
                    self._active["peak"] = max(self._active["peak"], ratio)
                elif self._active and stamp - last_active >= EVENT_COOLDOWN_MS:
                    closed = self._finalize(self._active, stamp)
                    self._active = None

            if closed:
                self.event_recorded.emit(closed)

            now = time.monotonic()
            if now - last_state >= 0.3:
                last_state = now
                self.state_changed.emit(self.stats())

            elapsed = time.perf_counter() - began
            self._stop.wait(max(0.0, interval - elapsed))

        with self._lock:
            if self._active:
                closed = self._finalize(self._active, now_ms())
                self._active = None
            else:
                closed = None
            self._running = False
            if fails >= 5:
                self._error = f"采集失败，已自动停止：{last_error}"
        if closed:
            self.event_recorded.emit(closed)
        self.state_changed.emit(self.stats())
        if fails >= 5:
            self.error_raised.emit(self._error or "采集失败")

    # ------------------------------------------------------------------ 事件落盘

    def _save_snapshot(self, image: Image.Image) -> dict[str, Any]:
        stamp = datetime.now()
        event_id = stamp.strftime("%Y%m%d-%H%M%S-") + f"{stamp.microsecond // 1000:03d}"
        full_name = f"{event_id}.jpg"
        thumb_name = f"{event_id}_thumb.jpg"
        try:
            image.save(EVENT_DIR / full_name, "JPEG", quality=85)
            thumb = image.copy()
            thumb.thumbnail((200, 140), Image.BILINEAR)
            thumb.save(EVENT_DIR / thumb_name, "JPEG", quality=80)
        except OSError:
            return {"id": event_id, "snapshot": None, "thumb": None}
        return {
            "id": event_id,
            "snapshot": f"events/{full_name}",
            "thumb": f"events/{thumb_name}",
        }

    def _finalize(self, active: dict[str, Any], stamp: int) -> dict[str, Any] | None:
        duration = max(0, stamp - active["started_ms"])
        if duration < MIN_EVENT_MS:
            self._remove_files(active)
            return None
        event = {
            "id": active.get("id") or str(active["started_ms"]),
            "started_ms": active["started_ms"],
            "started_at": iso_time(active["started_ms"]),
            "duration_ms": duration,
            "peak_ratio": round(active["peak"], 2),
            "snapshot": active.get("snapshot"),
            "thumb": active.get("thumb"),
        }
        self._events.insert(0, event)
        self._trim_events()
        try:
            with LOG_PATH.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return event

    def _trim_events(self) -> None:
        removed = self._events[MAX_EVENTS:]
        self._events = self._events[:MAX_EVENTS]
        for event in removed:
            if any(item.get("snapshot") == event.get("snapshot") for item in self._events):
                continue
            self._remove_files(event)

    @staticmethod
    def _remove_files(active: dict[str, Any]) -> None:
        for key in ("snapshot", "thumb"):
            relative = active.get(key)
            if not relative:
                continue
            try:
                (DATA_DIR / relative).unlink()
            except OSError:
                pass

    def _load_events(self) -> list[dict[str, Any]]:
        if not LOG_PATH.is_file():
            return []
        events: list[dict[str, Any]] = []
        try:
            for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if {"id", "started_ms", "duration_ms", "peak_ratio"} <= set(event):
                    events.append(event)
        except OSError:
            return []
        events.sort(key=lambda item: item["started_ms"], reverse=True)
        return events[:MAX_EVENTS]
