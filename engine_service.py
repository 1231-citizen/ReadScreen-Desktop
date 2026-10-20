"""皮卡鱼引擎接入：实时 FEN → 最优着法，并推断轮到哪一方走。

引擎路径按 READ_SCREEN_PIKAFISH / READ_SCREEN_NNUE 环境变量覆盖，
默认从工作区结构里查找 <workspace>/project/pikafish/...。
"""

from __future__ import annotations

import copy
import os
import queue
import re
import subprocess
import threading
from pathlib import Path

from PyQt5.QtCore import QThread, pyqtSignal

import xiangqi_rules as rules
from runtime_paths import app_dir

BASE_DIR = Path(__file__).resolve().parent
ENGINE_EXE_NAME = "Pikafish-Windows-x86-64-universal.exe"

# 兼容多种引擎目录布局（按顺序尝试）：
#   1) <root>/pikafish/                                   — 安装包内置的扁平布局
#   2) <root>/pikafish/皮卡鱼象棋/engines/pikafish/        — 「皮卡鱼象棋」客户端原目录
#   3) <root>/皮卡鱼象棋/engines/pikafish/                 — 直接放了客户端文件夹
ENGINE_SUBDIRS = (
    Path("pikafish"),
    Path("pikafish") / "皮卡鱼象棋" / "engines" / "pikafish",
    Path("皮卡鱼象棋") / "engines" / "pikafish",
    Path("engines") / "pikafish",
)

MAX_COUNT = {
    "k": 1, "a": 2, "b": 2, "n": 2, "r": 2, "c": 2, "p": 5,
    "K": 1, "A": 2, "B": 2, "N": 2, "R": 2, "C": 2, "P": 5,
}
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_engine() -> tuple[Path | None, Path | None]:
    exe_env = os.environ.get("READ_SCREEN_PIKAFISH")
    nnue_env = os.environ.get("READ_SCREEN_NNUE")
    if exe_env and Path(exe_env).is_file():
        return Path(exe_env), Path(nnue_env) if nnue_env else None

    roots: list[Path] = []
    for start in (app_dir(), BASE_DIR):
        for root in [start, *start.parents]:
            if root not in roots:
                roots.append(root)

    # 先在每个根目录按已知布局找；再退一步在 pikafish 相关目录里直接找 exe
    for base in roots:
        for sub in ENGINE_SUBDIRS:
            candidate = base / sub
            exe = candidate / ENGINE_EXE_NAME
            if exe.is_file():
                nnue = candidate / "pikafish.nnue"
                return exe, nnue if nnue.is_file() else None

    for base in roots:
        for pikafish_dir in (base / "pikafish", base / "engines"):
            if not pikafish_dir.is_dir():
                continue
            try:
                for found in pikafish_dir.rglob(ENGINE_EXE_NAME):
                    if found.is_file():
                        nnue = found.parent / "pikafish.nnue"
                        return found, nnue if nnue.is_file() else None
            except OSError:
                continue
    return None, None


def validate_fen(fen: str) -> list[str]:
    problems: list[str] = []
    rows = fen.split()[0].split("/")
    if len(rows) != 10:
        problems.append(f"需要 10 行，实际 {len(rows)} 行")
    counts: dict[str, int] = {}
    for index, row in enumerate(rows):
        width = 0
        for ch in row:
            width += int(ch) if ch.isdigit() else 1
            if not ch.isdigit():
                counts[ch] = counts.get(ch, 0) + 1
        if width != 9:
            problems.append(f"第 {index} 行有 {width} 列")
    for ch, count in counts.items():
        limit = MAX_COUNT.get(ch)
        if limit is None:
            problems.append(f"未知棋子 {ch!r}")
        elif count > limit:
            problems.append(f"{ch} 超过 {limit} 个")
    for ch, name in (("k", "黑将"), ("K", "红帅")):
        if counts.get(ch, 0) != 1:
            problems.append(f"{name} 数量为 {counts.get(ch, 0)}")
    return problems


class EngineError(RuntimeError):
    pass


class PikafishEngine:
    """常驻 UCI 引擎进程，带一个读行线程，分析不会卡住调用方。"""

    def __init__(self, exe: Path, nnue: Path | None, threads: int = 2, hash_mb: int = 128) -> None:
        self._exe = Path(exe)
        self._nnue = Path(nnue) if nnue else None
        self._write_lock = threading.Lock()
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._proc = subprocess.Popen(
            [str(self._exe)],
            cwd=str(self._exe.parent),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=CREATE_NO_WINDOW,
        )
        self._reader = threading.Thread(target=self._read_lines, name="pikafish-reader", daemon=True)
        self._reader.start()
        self._send("uci")
        self._wait("uciok", 20)
        if self._nnue is not None:
            self._send(f"setoption name EvalFile value {self._nnue}")
        self._send(f"setoption name Threads value {threads}")
        self._send(f"setoption name Hash value {hash_mb}")
        self._send("isready")
        self._wait("readyok", 20)

    # ------------------------------------------------------------------ 基础

    def _read_lines(self) -> None:
        try:
            for line in self._proc.stdout:  # type: ignore[union-attr]
                self._lines.put(line.rstrip("\r\n"))
        except Exception:
            pass
        self._lines.put(None)

    def _send(self, command: str) -> None:
        if self._proc.poll() is not None:
            raise EngineError("引擎进程已退出")
        with self._write_lock:
            try:
                self._proc.stdin.write(command + "\n")  # type: ignore[union-attr]
                self._proc.stdin.flush()  # type: ignore[union-attr]
            except OSError as exc:
                raise EngineError(f"写入引擎失败：{exc}") from exc

    def _wait(self, token: str, timeout: float) -> None:
        import time

        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise EngineError(f"引擎无响应（等待 {token}）")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty:
                raise EngineError(f"引擎无响应（等待 {token}）") from None
            if line is None:
                raise EngineError("引擎进程意外退出")
            if line.startswith(token):
                return

    def analyze(self, fen: str, movetime_ms: int = 800) -> dict:
        problems = validate_fen(fen)
        if problems:
            raise EngineError("局面不合法：" + "；".join(problems))
        while True:  # 丢掉上一次残留的输出
            try:
                self._lines.get_nowait()
            except queue.Empty:
                break
        self._send(f"position fen {fen}")
        self._send(f"go movetime {int(movetime_ms)}")
        best = None
        last_info: dict | None = None
        import time

        began = time.perf_counter()
        deadline = began + movetime_ms / 1000.0 + 8.0
        while True:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                raise EngineError("引擎分析超时")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty:
                raise EngineError("引擎分析超时") from None
            if line is None:
                raise EngineError("引擎进程意外退出")
            if line.startswith("info") and " pv " in line:
                last_info = _parse_info(line)
            elif line.startswith("bestmove"):
                parts = line.split()
                best = parts[1] if len(parts) > 1 else None
                break
        if not best:
            raise EngineError("引擎没有返回 bestmove")
        elapsed = (time.perf_counter() - began) * 1000.0
        info = last_info or {}
        return {
            "bestmove": best,
            "depth": info.get("depth"),
            "score": info.get("score"),
            "mate": info.get("mate"),
            "pv": info.get("pv", []),
            "elapsed_ms": round(elapsed, 1),
            "fen": fen,
        }

    def stop(self) -> None:
        try:
            self._send("stop")
        except EngineError:
            pass

    def close(self) -> None:
        try:
            self._send("quit")
            self._proc.wait(timeout=3)
        except Exception:
            try:
                self._proc.kill()
            except Exception:
                pass


def _parse_info(line: str) -> dict:
    info: dict = {}
    match = re.search(r"depth (\d+)", line)
    if match:
        info["depth"] = int(match.group(1))
    match = re.search(r"score (cp|mate) (-?\d+)", line)
    if match:
        if match.group(1) == "cp":
            info["score"] = int(match.group(2))
        else:
            info["mate"] = int(match.group(2))
    match = re.search(r"nps (\d+)", line)
    if match:
        info["nps"] = int(match.group(1))
    match = re.search(r" pv (.+)$", line)
    if match:
        info["pv"] = match.group(1).split()
    return info


class FenTracker:
    """根据前后两个局面推断是谁走的，从而确定轮到哪一方。"""

    def __init__(self, side: str = "w") -> None:
        self.reset(side)

    def reset(self, side: str) -> None:
        self.side = side
        self.board = ""
        self.last_move: tuple[tuple[int, int], tuple[int, int]] | None = None
        self.mismatch = 0
        self.pending = ""

    def update(self, board_fen: str) -> dict:
        if not board_fen:
            return {"changed": False, "consistent": True, "side": self.side, "move": None}
        if not self.board:
            self.board = board_fen
            return {"changed": False, "consistent": True, "side": self.side, "move": None}
        if board_fen == self.board:
            self.mismatch = 0
            self.pending = ""
            return {"changed": False, "consistent": True, "side": self.side, "move": None}

        previous = rules.board_from_fen(self.board)
        target = rules.board_from_fen(board_fen)
        for mover in ("r", "b"):
            for move in rules.legal_moves(previous, mover):
                candidate = copy.deepcopy(previous)
                rules.apply_move(candidate, move)
                if candidate == target:
                    self.last_move = move
                    self.side = "b" if mover == "r" else "w"
                    self.board = board_fen
                    self.mismatch = 0
                    self.pending = ""
                    return {
                        "changed": True,
                        "consistent": True,
                        "side": self.side,
                        "move": move,
                        "uci": move_to_uci(move),
                    }

        # 认不出来时先不换基准：连续两次看到同一个新画面才接受，
        # 避免棋子移动动画/瞬时误检把基准带偏。
        if board_fen == self.pending:
            self.mismatch += 1
        else:
            self.pending = board_fen
            self.mismatch = 1
        if self.mismatch >= 2:
            self.board = board_fen
            self.mismatch = 0
            self.pending = ""
        return {"changed": True, "consistent": False, "side": self.side, "move": None}


def move_to_uci(move: tuple[tuple[int, int], tuple[int, int]]) -> str:
    (r1, c1), (r2, c2) = move
    return f"{chr(ord('a') + c1)}{9 - r1}{chr(ord('a') + c2)}{9 - r2}"


def uci_to_cells(uci: str) -> tuple[tuple[int, int], tuple[int, int]]:
    (file1, rank1), (file2, rank2) = (uci[0], int(uci[1])), (uci[2], int(uci[3]))
    return (9 - rank1, ord(file1) - ord("a")), (9 - rank2, ord(file2) - ord("a"))


def red_score(result: dict, side: str) -> int | None:
    """把引擎的「轮到方视角」分数换算成红方视角（正数红优）。"""
    score = result.get("score")
    if score is None:
        return None
    return score if side == "w" else -score


class EngineWorker(QThread):
    result_ready = pyqtSignal(dict)
    failed = pyqtSignal(str)
    started_ok = pyqtSignal()

    def __init__(self, exe: Path, nnue: Path | None, movetime_ms: int = 800, parent=None) -> None:
        super().__init__(parent)
        self._exe = exe
        self._nnue = nnue
        self._movetime = movetime_ms
        self._condition = threading.Condition()
        self._pending: str | None = None
        self._stopping = False
        self._engine: PikafishEngine | None = None
        self._started_once = False

    def set_movetime(self, movetime_ms: int) -> None:
        self._movetime = movetime_ms

    def request(self, fen: str) -> None:
        with self._condition:
            self._pending = fen
            self._condition.notify()

    def stop(self) -> None:
        with self._condition:
            self._stopping = True
            self._pending = None
            self._condition.notify()
        engine = self._engine
        if engine is not None:
            engine.stop()
        self.wait(5000)

    def run(self) -> None:
        while True:
            with self._condition:
                while self._pending is None and not self._stopping:
                    self._condition.wait()
                if self._stopping:
                    break
                fen = self._pending
                self._pending = None
                movetime = self._movetime
            if self._engine is None:
                try:
                    self._engine = PikafishEngine(self._exe, self._nnue)
                except Exception as exc:
                    self.failed.emit(f"引擎启动失败：{exc}")
                    continue
                if not self._started_once:
                    self._started_once = True
                    self.started_ok.emit()
            try:
                result = self._engine.analyze(fen, movetime)
                self.result_ready.emit(result)
            except EngineError as exc:
                self.failed.emit(str(exc))
                try:
                    self._engine.close()
                except Exception:
                    pass
                self._engine = None
        if self._engine is not None:
            self._engine.close()
