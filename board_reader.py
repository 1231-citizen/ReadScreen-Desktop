"""棋盘识别：YOLO（ONNX）检测棋子 → 拟合 9×10 网格 → 输出 FEN。

不依赖 torch / ultralytics：推理走 onnxruntime（labelme 环境自带），
所以主程序继续用 labelme 的 Python 跑，模型文件放在 models/board_yolo.onnx。

命令行自检：
    python board_reader.py <图片> [--side w] [--save out.fen]
"""

from __future__ import annotations

import json
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from runtime_paths import app_dir, resource_path

BASE_DIR = Path(__file__).resolve().parent
MODEL_NAME = "board_yolo.onnx"


def _find_model() -> Path:
    for candidate in (
        app_dir() / "models" / MODEL_NAME,
        resource_path("models", MODEL_NAME),
        BASE_DIR / "models" / MODEL_NAME,
    ):
        if candidate.is_file():
            return candidate
    return resource_path("models", MODEL_NAME)


MODEL_PATH = _find_model()

IMG_SIZE = 960
CONF_THRESHOLD = 0.30
CLASSES = ["r", "n", "b", "k", "a", "c", "p", "R", "N", "B", "K", "A", "C", "P"]
MAX_COUNT = {"R": 2, "N": 2, "B": 2, "A": 2, "C": 2, "K": 1, "P": 5}
RED_ELEPHANT_POINTS = {(9, 2), (9, 6), (7, 0), (7, 4), (7, 8), (5, 2), (5, 6)}
BLACK_ELEPHANT_POINTS = {(0, 2), (0, 6), (2, 0), (2, 4), (2, 8), (4, 2), (4, 6)}


@dataclass
class Detection:
    sym: str
    conf: float
    cx: float
    cy: float
    w: float
    h: float


@dataclass
class BoardResult:
    ok: bool
    fen: str = ""
    pieces: int = 0
    mean_conf: float = 0.0
    rotated: bool = False
    offset: tuple[int, int] = (0, 0)
    pitch: float = 0.0
    elapsed_ms: float = 0.0
    message: str = ""
    grid: dict = field(default_factory=dict)

    def fen_line(self, side: str = "w") -> str:
        return f"{self.fen} {side} - - 0 1" if self.fen else ""


class BoardReader:
    """线程安全的 ONNX 推理封装；模型按需加载一次。"""

    def __init__(self, model_path: Path | None = None) -> None:
        self._model_path = Path(model_path or MODEL_PATH)
        self._session = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 推理

    def available(self) -> bool:
        return self._model_path.is_file()

    def _ensure_session(self):
        if self._session is None:
            with self._lock:
                if self._session is None:
                    import onnxruntime as ort

                    options = ort.SessionOptions()
                    options.intra_op_num_threads = 0
                    options.log_severity_level = 3
                    self._session = ort.InferenceSession(
                        str(self._model_path),
                        sess_options=options,
                        providers=["CPUExecutionProvider"],
                    )
        return self._session

    def _detect(self, image: Image.Image) -> tuple[list[Detection], float, float, float]:
        session = self._ensure_session()
        arr, scale, pad_x, pad_y = _letterbox(image)
        outputs = session.run(None, {session.get_inputs()[0].name: arr})
        raw = outputs[0][0]
        detections: list[Detection] = []
        for x1, y1, x2, y2, conf, cls in raw:
            if float(conf) < CONF_THRESHOLD:
                continue
            X1 = (float(x1) - pad_x) / scale
            Y1 = (float(y1) - pad_y) / scale
            X2 = (float(x2) - pad_x) / scale
            Y2 = (float(y2) - pad_y) / scale
            detections.append(
                Detection(
                    sym=CLASSES[int(cls)],
                    conf=float(conf),
                    cx=(X1 + X2) / 2.0,
                    cy=(Y1 + Y2) / 2.0,
                    w=X2 - X1,
                    h=Y2 - Y1,
                )
            )
        return detections, scale, pad_x, pad_y

    # ------------------------------------------------------------------ 对外入口

    def recognize(self, image: Image.Image, side: str = "w") -> BoardResult:
        began = time.perf_counter()
        image = image.convert("RGB")
        if image.width < 80 or image.height < 80:
            return BoardResult(False, message="框选区域太小，至少 80×80 像素")
        if not self.available():
            return BoardResult(False, message=f"缺少模型文件：{self._model_path}")

        try:
            detections, *_ = self._detect(image)
        except Exception as exc:  # 模型加载/推理失败
            return BoardResult(False, message=f"识别失败：{type(exc).__name__}: {exc}")

        cleaned = _drop_size_outliers(detections)
        if len(cleaned) < 4:
            return BoardResult(False, message="没有检测到棋子，确认框选的是棋盘画面")

        try:
            solved = _solve_board(cleaned, image.size)
        except ValueError as exc:
            return BoardResult(False, message=str(exc), pieces=len(cleaned))

        solved.fen = _fen_from_board(solved._fen, side)  # type: ignore[attr-defined]
        solved.pieces = int(np.count_nonzero([solved._fen[r][c] for r in range(10) for c in range(9)]))  # type: ignore[attr-defined]
        solved.mean_conf = float(np.mean([d.conf for d in cleaned]))
        solved.elapsed_ms = (time.perf_counter() - began) * 1000.0
        solved.message = "识别完成"
        return solved


# ---------------------------------------------------------------------- 预处理


def _letterbox(image: Image.Image) -> tuple[np.ndarray, float, float, float]:
    width, height = image.size
    scale = min(IMG_SIZE / width, IMG_SIZE / height)
    new_w = max(1, int(round(width * scale)))
    new_h = max(1, int(round(height * scale)))
    canvas = Image.new("RGB", (IMG_SIZE, IMG_SIZE), (114, 114, 114))
    pad_x = (IMG_SIZE - new_w) // 2
    pad_y = (IMG_SIZE - new_h) // 2
    canvas.paste(image.resize((new_w, new_h), Image.BILINEAR), (pad_x, pad_y))
    arr = np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1)[None] / 255.0
    return arr, scale, pad_x, pad_y


def _drop_size_outliers(detections: list[Detection]) -> list[Detection]:
    if not detections:
        return []
    sizes = np.array([min(d.w, d.h) for d in detections])
    median = float(np.median(sizes))
    if median <= 1:
        return detections
    return [d for d in detections if 0.55 * median <= min(d.w, d.h) <= 1.6 * median]


# ---------------------------------------------------------------------- 网格拟合


def _cluster_1d(values: list[float], tol: float) -> list[tuple[float, int]]:
    ordered = sorted(values)
    groups: list[list[float]] = []
    for value in ordered:
        if groups and value - groups[-1][-1] <= tol:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [(float(np.median(group)), len(group)) for group in groups]


def _fit_axis(clusters: list[tuple[float, int]], limit: int) -> tuple[float, float, np.ndarray, float]:
    """把一维聚类中心拟合成等距格点；格点跨度超过 limit 时丢掉计数最少的离群簇。"""
    clusters = list(clusters)
    while len(clusters) >= 2:
        centers = np.array([c for c, _ in clusters], dtype=float)
        diffs = np.diff(centers)
        base = float(diffs.min())
        if base <= 0:
            raise ValueError("格点拟合失败：棋子中心重合")
        step = float(np.mean([d for d in diffs if d < base * 1.6]))
        if step <= 0:
            raise ValueError("格点拟合失败：格距异常")
        indices = np.round((centers - centers[0]) / step).astype(int)
        if len(set(indices.tolist())) != len(indices):
            clusters.pop(int(np.argmin([n for _, n in clusters])))
            continue
        span = int(indices.max()) + 1
        if span > limit:
            clusters.pop(int(np.argmin([n for _, n in clusters])))
            continue
        matrix = np.vstack([np.ones_like(indices), indices]).T.astype(float)
        solution, *_ = np.linalg.lstsq(matrix, centers, rcond=None)
        origin, fitted_step = float(solution[0]), float(solution[1])
        residual = float(np.abs(centers - (origin + indices * fitted_step)).max())
        return origin, fitted_step, indices, residual
    raise ValueError("棋子太少，无法拟合棋盘网格")


def _solve_board(detections: list[Detection], image_size: tuple[int, int]) -> BoardResult:
    pitch = float(np.median([min(d.w, d.h) for d in detections]))
    col_clusters = _cluster_1d([d.cx for d in detections], pitch * 0.35)
    row_clusters = _cluster_1d([d.cy for d in detections], pitch * 0.35)
    if len(col_clusters) < 2 or len(row_clusters) < 2:
        raise ValueError("棋子太少，无法拟合棋盘网格")

    x0, dx, x_index, x_res = _fit_axis(col_clusters, 9)
    y0, dy, y_index, y_res = _fit_axis(row_clusters, 10)

    best: tuple[float, list[list[str]], bool, int, int] | None = None
    x_span = int(x_index.max()) + 1
    y_span = int(y_index.max()) + 1
    for col_offset in range(0, 9 - x_span + 1):
        for row_offset in range(0, 10 - y_span + 1):
            screen = [["" for _ in range(9)] for _ in range(10)]
            for det in detections:
                col = int(round((det.cx - x0) / dx)) + col_offset
                row = int(round((det.cy - y0) / dy)) + row_offset
                if not (0 <= col <= 8 and 0 <= row <= 9):
                    continue
                if screen[row][col] and _confidence_of(screen[row][col]) >= det.conf:
                    continue
                screen[row][col] = f"{det.sym}:{det.conf:.3f}"
            plain = [[_symbol_of(cell) for cell in row] for row in screen]
            for rotated in (False, True):
                score, fen_board = _score_position(plain, rotated)
                score += sum(d.conf for d in detections) * 0.05
                if best is None or score > best[0]:
                    best = (score, fen_board, rotated, col_offset, row_offset)

    if best is None:
        raise ValueError("棋子分布超出 9×10 棋盘")
    score, fen_board, rotated, col_offset, row_offset = best
    _validate_position(fen_board)

    result = BoardResult(
        ok=True,
        rotated=rotated,
        offset=(col_offset, row_offset),
        pitch=pitch,
        grid={
            "x0": round(x0, 2),
            "dx": round(dx, 2),
            "y0": round(y0, 2),
            "dy": round(dy, 2),
            "x_residual": round(x_res, 2),
            "y_residual": round(y_res, 2),
            "columns": len(col_clusters),
            "rows": len(row_clusters),
            "col_offset": col_offset,
            "row_offset": row_offset,
        },
    )
    result._fen = fen_board  # type: ignore[attr-defined]
    return result


def _confidence_of(cell: str) -> float:
    return float(cell.split(":", 1)[1]) if ":" in cell else 0.0


def _symbol_of(cell: str) -> str:
    return cell.split(":", 1)[0] if cell else ""


def _score_position(screen: list[list[str]], rotated: bool) -> tuple[float, list[list[str]]]:
    board = [["" for _ in range(9)] for _ in range(10)]
    for row in range(10):
        for col in range(9):
            symbol = screen[row][col]
            if not symbol:
                continue
            if rotated:
                board[9 - row][8 - col] = symbol
            else:
                board[row][col] = symbol

    score = 0.0
    counts: dict[str, int] = {}
    for row in range(10):
        for col in range(9):
            symbol = board[row][col]
            if symbol:
                counts[symbol] = counts.get(symbol, 0) + 1
    if counts.get("K") == 1:
        score += 30
    if counts.get("k") == 1:
        score += 30
    for symbol, limit in MAX_COUNT.items():
        over_red = counts.get(symbol, 0) - limit
        over_black = counts.get(symbol.lower(), 0) - limit
        if over_red > 0:
            score -= 60 * over_red
        if over_black > 0:
            score -= 60 * over_black

    for row in range(10):
        for col in range(9):
            symbol = board[row][col]
            if not symbol:
                continue
            upper = symbol.upper()
            red = symbol.isupper()
            if upper == "K":
                palace = (row >= 7 and 3 <= col <= 5) if red else (row <= 2 and 3 <= col <= 5)
                score += 25 if palace else -40
            elif upper == "A":
                palace = (row >= 7 and 3 <= col <= 5) if red else (row <= 2 and 3 <= col <= 5)
                score += 6 if palace else -20
            elif upper == "B":
                points = RED_ELEPHANT_POINTS if red else BLACK_ELEPHANT_POINTS
                score += 5 if (row, col) in points else -25
            elif upper == "P":
                legal = (0 <= row <= 6) if red else (3 <= row <= 9)
                score += 2 if legal else -15
    return score, board


def _validate_position(board: list[list[str]]) -> None:
    counts: dict[str, int] = {}
    for row in range(10):
        for col in range(9):
            symbol = board[row][col]
            if symbol:
                counts[symbol] = counts.get(symbol, 0) + 1
    if counts.get("K") != 1 or counts.get("k") != 1:
        raise ValueError("没有找到双方将帅，识别不完整")
    for symbol in set(counts) | set(s.upper() for s in counts):
        limit = MAX_COUNT.get(symbol)
        if limit is not None and counts.get(symbol, 0) > limit:
            raise ValueError(f"{symbol} 数量超限，识别结果不可信")
    red_king = [(r, c) for r in range(10) for c in range(9) if board[r][c] == "K"][0]
    black_king = [(r, c) for r in range(10) for c in range(9) if board[r][c] == "k"][0]
    if not (7 <= red_king[0] <= 9 and 3 <= red_king[1] <= 5):
        raise ValueError("红帅不在九宫，网格推断失败")
    if not (0 <= black_king[0] <= 2 and 3 <= black_king[1] <= 5):
        raise ValueError("黑将不在九宫，网格推断失败")


def _fen_from_board(board: list[list[str]], side: str = "w") -> str:
    ranks = []
    for row in range(10):
        text = ""
        empty = 0
        for col in range(9):
            symbol = board[row][col]
            if symbol:
                if empty:
                    text += str(empty)
                    empty = 0
                text += symbol
            else:
                empty += 1
        if empty:
            text += str(empty)
        ranks.append(text)
    return "/".join(ranks)


# ---------------------------------------------------------------------- 命令行


def _main(argv: list[str]) -> int:
    if not argv:
        print("usage: python board_reader.py <image> [--side w|b] [--save out.fen]")
        return 2
    image_path = Path(argv[0])
    side = "w"
    save_path: Path | None = None
    if "--side" in argv:
        side = argv[argv.index("--side") + 1]
    if "--save" in argv:
        save_path = Path(argv[argv.index("--save") + 1])
    reader = BoardReader()
    result = reader.recognize(Image.open(image_path), side=side)
    payload = {
        "ok": result.ok,
        "fen": result.fen,
        "pieces": result.pieces,
        "mean_conf": round(result.mean_conf, 3),
        "rotated": result.rotated,
        "elapsed_ms": round(result.elapsed_ms, 1),
        "message": result.message,
        "grid": result.grid,
    }
    print(json.dumps(payload, ensure_ascii=False))
    if result.ok and save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_text(result.fen_line(side) + "\n", encoding="utf-8")
        print(f"saved {save_path}")
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(_main(sys.argv[1:]))
