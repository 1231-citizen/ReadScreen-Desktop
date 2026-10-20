"""屏间观测：框选一块屏幕，实时监测其中的变化。

运行：
    D:\\anaconda\\envs\\labelme\\python.exe main.py
"""

from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices, QImage
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QMessageBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from board_reader import BoardReader
from engine_service import EngineWorker, FenTracker, find_engine, red_score, uci_to_cells
from fen_service import FEN_DIR, FenWriter, RecognitionWorker
from monitor import DATA_DIR, Monitor, desktop_bounds, enable_dpi_awareness
from overlay import RegionFrame, SensitivityPanel
from selection import SelectionOverlay
from ui import (
    THEME,
    CheckBox,
    EventRow,
    EmptyState,
    PreviewView,
    StatusPill,
    Toast,
    app_icon,
    brand_pixmap,
    make_card,
    qlabel,
)

APP_VERSION = "1.6.1"
REALTIME_INTERVAL_MS = 700


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.monitor = Monitor(self)
        self._rows: list[EventRow] = []
        self._overlay: SelectionOverlay | None = None
        self._clear_armed = False
        self._ratio = 0.0
        self._threshold = 1.0
        self._panel_region: tuple[int, int, int, int] | None = None
        self._side = "w"
        self._last_result = None
        self._last_fen = ""
        self._fen_stale = False
        self._recognition_busy = False
        self._recognition_source = "manual"
        self._closing = False
        self._realtime_timer = QTimer(self)
        self._realtime_timer.setInterval(REALTIME_INTERVAL_MS)
        self._realtime_timer.timeout.connect(lambda: self._request_recognition("realtime"))

        self.reader = BoardReader()
        self.fen_writer = FenWriter()
        self.recognition = RecognitionWorker(self.reader, self)
        self.tracker = FenTracker("w")
        self.engine_exe, self.engine_nnue = find_engine()
        self._engine_fen = ""
        self._engine_board = None
        self._engine_side = "w"
        self._engine_cache: dict[str, dict] = {}
        self.engine_worker = None
        if self.engine_exe is not None:
            self.engine_worker = EngineWorker(self.engine_exe, self.engine_nnue, 2000, self)

        self.setWindowTitle("屏间观测 · 屏幕区域实时监测")
        self.setWindowIcon(app_icon())
        self.resize(1200, 860)
        self.setMinimumSize(1040, 720)

        self._session_path = DATA_DIR / "session.json"
        self._session_timer = QTimer(self)
        self._session_timer.setSingleShot(True)
        self._session_timer.timeout.connect(self._save_session)

        self._build_ui()
        self.frame = RegionFrame()
        self.panel = SensitivityPanel()
        self._connect()
        self.recognition.result_ready.connect(self._on_recognition)
        self.recognition.start()
        if self.engine_worker is not None:
            self.engine_worker.result_ready.connect(self._on_engine_result)
            self.engine_worker.failed.connect(self._on_engine_failed)
            self.engine_worker.started_ok.connect(self._on_engine_started)
            self.engine_worker.start()
        self._load_events()
        self._restore_session()
        if self.engine_worker is None:
            self.chk_engine.blockSignals(True)
            self.chk_engine.setChecked(False)
            self.chk_engine.blockSignals(False)
            self.chk_engine.setEnabled(False)
            self.engine_label.setText("未找到皮卡鱼引擎")
        self.monitor.emit_state()

    # ------------------------------------------------------------------ 构建界面

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(26, 16, 26, 12)
        outer.setSpacing(16)

        outer.addWidget(self._build_header())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(20)
        body.addWidget(self._build_preview_card(), 1)

        side = QWidget()
        side.setFixedWidth(372)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(18)
        side_layout.addWidget(self._build_control_card())
        side_layout.addWidget(self._build_events_card(), 1)

        body.addWidget(side, 0)

        outer.addLayout(body, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(4, 0, 4, 0)
        footer.addWidget(qlabel("画面与记录只保存在本机 data/events，不会上传。", "footerText"))
        footer.addStretch(1)
        footer.addWidget(qlabel(f"v{APP_VERSION}", "version"))
        outer.addLayout(footer)

        self.toast = Toast(self)

    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setFixedHeight(54)
        lay = QHBoxLayout(header)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        mark = QLabel()
        mark.setPixmap(brand_pixmap(44))
        mark.setFixedSize(44, 44)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(0)
        texts.addWidget(qlabel("屏间观测", "brandTitle"))
        texts.addWidget(qlabel("READ SCREEN", "brandKicker"))

        lay.addWidget(mark)
        lay.addLayout(texts)
        lay.addStretch(1)

        self.status_pill = StatusPill()
        lay.addWidget(self.status_pill)
        lay.addWidget(qlabel("全本机处理", "muted"))
        return header

    def _build_preview_card(self) -> QFrame:
        card = make_card()
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 14)
        lay.setSpacing(14)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(10)
        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(2)
        titles.addWidget(qlabel("实时画面", "h1"))
        titles.addWidget(qlabel("框选后在这里看到这块屏幕的实时变化", "sub"))
        head.addLayout(titles)
        head.addStretch(1)

        self.region_chip = qlabel("未框选", "chip")
        self.btn_reselect = QPushButton("重新框选")
        self.btn_reselect.setObjectName("outline")
        self.btn_reselect.setFixedHeight(32)
        self.btn_reselect.setCursor(Qt.PointingHandCursor)
        head.addWidget(self.region_chip)
        head.addWidget(self.btn_reselect)
        lay.addLayout(head)

        stage = QFrame()
        stage.setObjectName("stage")
        stage.setAttribute(Qt.WA_StyledBackground, True)
        stage.setMinimumHeight(360)
        self.stack = QStackedLayout(stage)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.empty_state = EmptyState(self._open_selection)
        self.preview = PreviewView()
        self.stack.addWidget(self.empty_state)
        self.stack.addWidget(self.preview)
        self.stack.setCurrentWidget(self.empty_state)
        lay.addWidget(stage, 1)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(10)
        foot.addWidget(qlabel("当前变化", "muted"))
        self.ratio_label = qlabel("0.00%", "monoValue")
        self.ratio_label.setMinimumWidth(58)
        self.meter = QProgressBar()
        self.meter.setObjectName("meter")
        self.meter.setTextVisible(False)
        self.meter.setRange(0, 100)
        self.meter.setValue(0)
        self.meter.setFixedSize(132, 6)
        foot.addWidget(self.ratio_label)
        foot.addWidget(self.meter)
        foot.addStretch(1)
        self.clock_label = qlabel("尚未开始", "muted")
        self.foot_count = qlabel("记录 0 条", "muted")
        foot.addWidget(self.clock_label)
        foot.addWidget(self.foot_count)
        lay.addLayout(foot)
        lay.addWidget(self._build_fen_box())

        return card

    def _build_fen_box(self) -> QFrame:
        box = QFrame()
        box.setObjectName("fenBox")
        box.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        head.addWidget(qlabel("棋盘 FEN", "h3"))
        self.fen_state = qlabel("框选棋盘后自动识别", "muted")
        head.addWidget(self.fen_state)
        head.addStretch(1)

        self.btn_read = QPushButton("识别棋盘")
        self.btn_read.setObjectName("outline")
        self.btn_read.setFixedHeight(32)
        self.btn_read.setCursor(Qt.PointingHandCursor)
        self.btn_read.setToolTip("立即识别当前画面里的棋盘")
        self.btn_read.setEnabled(False)
        self.btn_copy = QPushButton("复制")
        self.btn_copy.setObjectName("ghost")
        self.btn_copy.setCursor(Qt.PointingHandCursor)
        self.btn_fen_dir = QPushButton("FEN 目录")
        self.btn_fen_dir.setObjectName("ghost")
        self.btn_fen_dir.setCursor(Qt.PointingHandCursor)
        self.btn_fen_dir.setToolTip("打开 data/fen 文件夹")
        head.addWidget(self.btn_read)
        head.addWidget(self.btn_copy)
        head.addWidget(self.btn_fen_dir)
        lay.addLayout(head)

        self.fen_text = QLabel(
            "识别出的 FEN 会自动写入 data/fen/current.fen，历史追加到 data/fen/history.jsonl。"
        )
        self.fen_text.setObjectName("fenText")
        self.fen_text.setWordWrap(True)
        self.fen_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.fen_text.setMinimumHeight(38)
        lay.addWidget(self.fen_text)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        self.chk_realtime = CheckBox("实时识别")
        self.chk_realtime.setChecked(True)
        self.chk_realtime.setCursor(Qt.PointingHandCursor)
        self.chk_realtime.setToolTip("监测期间每 0.7 秒识别一次当前画面，FEN 变化立即写入文件")
        controls.addWidget(self.chk_realtime)
        controls.addSpacing(10)
        self.chk_auto_fen = CheckBox("变化后识别")
        self.chk_auto_fen.setChecked(True)
        self.chk_auto_fen.setCursor(Qt.PointingHandCursor)
        self.chk_auto_fen.setToolTip("关掉实时识别时，仍可在画面稳定变化后自动识别一次")
        controls.addWidget(self.chk_auto_fen)
        controls.addSpacing(10)
        controls.addWidget(qlabel("轮到", "muted"))
        self.side_combo = QComboBox()
        self.side_combo.addItem("红方 (w)", "w")
        self.side_combo.addItem("黑方 (b)", "b")
        self.side_combo.setToolTip("单张画面看不出轮到谁走，写 FEN 时按这里的选择")
        controls.addWidget(self.side_combo)
        controls.addStretch(1)
        note = qlabel("网格由棋子自动拟合，棋盘不用卡着边线框", "muted")
        controls.addWidget(note)
        lay.addLayout(controls)

        engine_row = QHBoxLayout()
        engine_row.setContentsMargins(0, 0, 0, 0)
        engine_row.setSpacing(8)
        self.chk_engine = CheckBox("引擎最优走法")
        self.chk_engine.setChecked(True)
        self.chk_engine.setCursor(Qt.PointingHandCursor)
        self.chk_engine.setToolTip("用皮卡鱼分析当前 FEN，在框选区域上画出最优着法")
        engine_row.addWidget(self.chk_engine)
        engine_row.addSpacing(8)
        engine_row.addWidget(qlabel("思考", "muted"))
        self.think_combo = QComboBox()
        for label, value in (("1 秒", 1000), ("2 秒", 2000), ("3 秒", 3000)):
            self.think_combo.addItem(label, value)
        # 默认 2 秒：1 秒时同一局面每次可能给出不同着法，2 秒开始结果稳定
        self.think_combo.setCurrentIndex(1)
        engine_row.addWidget(self.think_combo)
        engine_row.addStretch(1)
        self.engine_label = qlabel("引擎待命", "muted")
        self.engine_label.setToolTip("皮卡鱼：最优着法、评分、搜索深度")
        engine_row.addWidget(self.engine_label)
        lay.addLayout(engine_row)
        return box

    def _build_control_card(self) -> QFrame:
        card = make_card()
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(14)

        lay.addWidget(qlabel("监测控制", "h2"))

        box = QFrame()
        box.setObjectName("softBox")
        box.setAttribute(Qt.WA_StyledBackground, True)
        grid = QGridLayout(box)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.addWidget(qlabel("监测区域", "muted"), 0, 0)
        self.region_value = qlabel("尚未框选", "muted")
        self.region_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        grid.addWidget(self.region_value, 0, 1)
        grid.addWidget(qlabel("运行状态", "muted"), 1, 0)
        self.run_value = qlabel("待机", "muted")
        self.run_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        grid.addWidget(self.run_value, 1, 1)
        grid.addWidget(qlabel("灵敏度", "muted"), 2, 0)
        self.sens_value = qlabel("1.0%", "monoValue")
        self.sens_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        grid.addWidget(self.sens_value, 2, 1)
        grid.setColumnStretch(1, 1)
        lay.addWidget(box)

        self.chk_snapshot = CheckBox("保存检测画面（生成截图）")
        self.chk_snapshot.setChecked(True)
        self.chk_snapshot.setCursor(Qt.PointingHandCursor)
        self.chk_snapshot.setToolTip("勾选后每次记录会保存当时的画面；取消则只记录时间与峰值")
        lay.addWidget(self.chk_snapshot)

        self.btn_toggle = QPushButton("开始监测")
        self.btn_toggle.setObjectName("primary")
        self.btn_toggle.setMinimumHeight(44)
        self.btn_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_toggle.setEnabled(False)
        lay.addWidget(self.btn_toggle)

        divider = QFrame()
        divider.setObjectName("divider")
        divider.setAttribute(Qt.WA_StyledBackground, True)
        divider.setFixedHeight(1)
        lay.addWidget(divider)

        hint = qlabel(
            "灵敏度在监测框一侧的浮动面板里调整：面板实时显示这块区域的变化面积，超过阈值才记一次。",
            "hint",
        )
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.status_line = qlabel("", "statusLine")
        self.status_line.setWordWrap(True)
        self.status_line.hide()
        lay.addWidget(self.status_line)

        return card

    def _build_events_card(self) -> QFrame:
        card = make_card()
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 12)
        lay.setSpacing(10)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        head.addWidget(qlabel("变化记录", "h2"))
        self.count_chip = qlabel("0", "countChip")
        head.addWidget(self.count_chip)
        head.addStretch(1)
        self.btn_clear = QPushButton("清空")
        self.btn_clear.setObjectName("ghost")
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        head.addWidget(self.btn_clear)
        lay.addLayout(head)

        self.empty_note = qlabel("还没有记录。画面出现明显变化时会自动出现在这里。", "emptyNote")
        self.empty_note.setWordWrap(True)
        self.empty_note.setAlignment(Qt.AlignCenter)
        self.empty_note.setContentsMargins(8, 18, 8, 18)
        lay.addWidget(self.empty_note)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        container = QWidget()
        container.setObjectName("eventContainer")
        self.event_layout = QVBoxLayout(container)
        self.event_layout.setContentsMargins(0, 0, 0, 0)
        self.event_layout.setSpacing(0)
        self.event_layout.setAlignment(Qt.AlignTop)
        scroll.setWidget(container)
        self.scroll = scroll
        lay.addWidget(scroll, 1)

        return card

    # ------------------------------------------------------------------ 信号

    def _connect(self) -> None:
        self.btn_reselect.clicked.connect(self._open_selection)
        self.btn_toggle.clicked.connect(self._toggle_monitor)
        self.btn_clear.clicked.connect(self._clear_events)
        self.chk_snapshot.toggled.connect(self._on_save_snapshots)
        self.panel.value_changed.connect(self._on_sensitivity)
        self.panel.side_changed.connect(self._on_panel_side)
        self.panel.engine_toggled.connect(self._on_panel_engine_toggled)
        self.btn_read.clicked.connect(lambda: self._request_recognition("manual"))
        self.btn_copy.clicked.connect(self._copy_fen)
        self.btn_fen_dir.clicked.connect(self._open_fen_dir)
        self.chk_auto_fen.toggled.connect(self._on_auto_fen)
        self.chk_realtime.toggled.connect(self._on_realtime)
        self.side_combo.currentIndexChanged.connect(self._on_side_changed)
        self.chk_engine.toggled.connect(self._on_engine_toggled)
        self.think_combo.currentIndexChanged.connect(self._on_think_changed)

        self.monitor.state_changed.connect(self._on_state)
        self.monitor.frame_ready.connect(self._on_frame)
        self.monitor.event_recorded.connect(self._on_event)
        self.monitor.error_raised.connect(self._on_error)

    # ------------------------------------------------------------------ 状态

    def _on_state(self, state: dict) -> None:
        if self._closing:
            return
        region = state.get("region")
        running = bool(state.get("running"))
        ratio = float(state.get("ratio") or 0.0)
        self._ratio = ratio
        threshold = float(state["settings"]["change_pct"])
        self._threshold = threshold

        if region:
            text = f"{region['x']}, {region['y']} · {region['w']}×{region['h']}"
            self.region_chip.setText(text)
            self.region_chip.setToolTip("被监测区域的屏幕坐标与尺寸")
            self.region_value.setText(text)
            self.stack.setCurrentWidget(self.preview)
            self.btn_toggle.setEnabled(True)
        else:
            self.region_chip.setText("未框选")
            self.region_value.setText("尚未框选")
            self.stack.setCurrentWidget(self.empty_state)
            self.btn_toggle.setEnabled(False)

        if running:
            self.status_pill.set_state("live", "监测中")
            self.run_value.setText("监测中")
            self.btn_toggle.setText("暂停监测")
            prefix = "记录中 · " if state.get("active_event") else ""
            self.clock_label.setText(prefix + "更新 " + time.strftime("%H:%M:%S"))
        elif region:
            self.status_pill.set_state("paused", "已暂停")
            self.run_value.setText("已暂停")
            self.btn_toggle.setText("开始监测")
            self.clock_label.setText("已暂停")
        else:
            self.status_pill.set_state("idle", "待框选")
            self.run_value.setText("待机")
            self.btn_toggle.setText("开始监测")
            self.clock_label.setText("尚未开始")

        self.ratio_label.setText(f"{ratio:.2f}%")
        self.sens_value.setText(f"{threshold:.1f}%")
        if abs(self.panel.slider.value() / 10.0 - threshold) > 0.05:
            self.panel.set_value(threshold)
        self.panel.set_ratio(ratio, threshold)
        self.panel.set_side(self.side_combo.currentData() or "w")
        self.panel.set_engine_enabled(self.chk_engine.isChecked())
        self._refresh_meter()

        save = bool(state["settings"].get("save_snapshots", True))
        if self.chk_snapshot.isChecked() != save:
            self.chk_snapshot.blockSignals(True)
            self.chk_snapshot.setChecked(save)
            self.chk_snapshot.blockSignals(False)

        self.btn_read.setEnabled(bool(region) and not self._recognition_busy)
        self._sync_realtime(running)
        self._sync_overlays(region, running)

        error = state.get("error")
        if error:
            self.status_line.setText(error)
            self.status_line.show()
        else:
            self.status_line.hide()

    def _refresh_meter(self) -> None:
        limit = max(self._threshold, 0.2)
        value = int(min(100.0, self._ratio / limit * 100.0))
        self.meter.setValue(value)
        hot = "true" if self._ratio >= self._threshold else "false"
        if self.meter.property("hot") != hot:
            self.meter.setProperty("hot", hot)
            self.meter.style().unpolish(self.meter)
            self.meter.style().polish(self.meter)

    def _on_frame(self, image: QImage) -> None:
        self.preview.set_image(image)

    def _on_error(self, message: str) -> None:
        self.status_line.setText(message)
        self.status_line.show()
        self._toast(message)

    def _on_sensitivity(self, change_pct: float) -> None:
        value = self.monitor.set_sensitivity(change_pct)
        self._threshold = value
        self.sens_value.setText(f"{value:.1f}%")
        self._refresh_meter()
        self._schedule_session()

    def _on_panel_side(self, side: str) -> None:
        """面板上点了红/黑：同步到下拉框，走既有的换方逻辑。"""
        index = self.side_combo.findData(side)
        if index >= 0 and self.side_combo.currentIndex() != index:
            self.side_combo.setCurrentIndex(index)

    def _on_panel_engine_toggled(self, enabled: bool) -> None:
        """面板上开关推荐走法：同步到主界面复选框。"""
        if self.chk_engine.isChecked() != enabled:
            self.chk_engine.setChecked(enabled)
        if not enabled:
            self._invalidate_advice()
            if self.engine_worker is not None:
                self.engine_label.setText("推荐走法已关闭")

    def _on_save_snapshots(self, enabled: bool) -> None:
        self.monitor.set_save_snapshots(enabled)
        if enabled:
            self._toast("已开启检测画面保存")
        else:
            self._toast("已关闭检测画面保存，只记录时间与峰值")
        self._schedule_session()

    # ------------------------------------------------------------------ 棋盘识别

    def _request_recognition(self, source: str = "manual", *_args) -> None:
        if self._recognition_busy:
            return
        if not self.reader.available():
            self.fen_state.setText("缺少模型：models/board_yolo.onnx")
            self._toast("找不到棋盘识别模型")
            return
        if self.monitor.is_running():
            image = self.monitor.latest_image() or self.monitor.capture_once()
        else:
            image = self.monitor.capture_once() or self.monitor.latest_image()
        if image is None:
            self._toast("还没有画面，先框选并开始监测")
            return
        self._recognition_busy = True
        self._recognition_source = source
        if source != "realtime":
            self.btn_read.setEnabled(False)
            self.fen_state.setText("识别中…（首次会加载模型）")
        self.recognition.request(image)

    def _on_recognition(self, result) -> None:
        self._recognition_busy = False
        self.btn_read.setEnabled(self.monitor.region() is not None)
        if not result.ok:
            self.fen_state.setText("识别失败：" + result.message)
            # 识别失败通常是画面被切走/遮住了。箭头已经不再对应当前画面，
            # 一并清掉防重算标记，等画面回来后同一个局面也能重新分析。
            self._invalidate_advice()
            # 下面的 FEN 文本框里还是上一次成功的结果：标记为「已失效」，
            # 避免用户以为这就是当前画面的局面。
            self._mark_fen_stale(True)
            if self._recognition_source == "manual":
                self._toast(result.message)
            return

        info = self.tracker.update(result.fen)
        if info["changed"] and not info["consistent"]:
            self.fen_state.setText("画面变化不像合法走子（识别可能有误），本次不写 FEN")
            self._invalidate_advice()
            if self.engine_worker is not None:
                self.engine_label.setText("等待稳定局面…")
            return

        self._last_result = result
        side = info["side"]
        self._sync_side_combo(side)
        self._last_fen = result.fen_line(side)
        self.fen_text.setText(self._last_fen)
        self._mark_fen_stale(False)
        path = self.fen_writer.save(result, side, note=self._recognition_source)
        stamp = time.strftime("%H:%M:%S")
        name = path.name if path else "current.fen"
        action = "已更新" if self.fen_writer.last_changed else "无变化"
        move_text = f" · 上一步 {info['uci']}" if info.get("uci") else ""
        self.fen_state.setText(
            f"{result.pieces} 枚棋子 · 置信 {result.mean_conf:.2f} · "
            f"{result.elapsed_ms:.0f} ms · {action} {name} {stamp}{move_text}"
        )
        if self.chk_engine.isChecked() and self.engine_worker is not None:
            self._request_engine(result, side)
        else:
            self._invalidate_advice()
        if self._recognition_source == "manual":
            self._toast("已更新 FEN" if self.fen_writer.last_changed else "FEN 没有变化")

    def _mark_fen_stale(self, stale: bool) -> None:
        """识别失败时把 FEN 标灰，提示这是上一次的旧结果。"""
        if getattr(self, "_fen_stale", None) == stale:
            return
        self._fen_stale = stale
        if stale:
            self.fen_text.setStyleSheet("color: #a0a0a0;")
            self.fen_text.setToolTip("当前画面识别失败，下面是上一次成功识别的结果")
        else:
            self.fen_text.setStyleSheet("")
            self.fen_text.setToolTip("")

    def _sync_side_combo(self, side: str) -> None:
        self._side = side
        index = self.side_combo.findData(side)
        if index >= 0 and self.side_combo.currentIndex() != index:
            self.side_combo.blockSignals(True)
            self.side_combo.setCurrentIndex(index)
            self.side_combo.blockSignals(False)

    # ------------------------------------------------------------------ 引擎

    def _invalidate_advice(self) -> None:
        """清掉箭头，同时允许同一个局面重新分析。

        否则「移开画面再移回来」时：箭头已被清掉，但 _engine_fen 还留着旧值，
        相同 FEN 会被 _request_engine 直接跳过，结果就是画不出箭头。

        注意只清 _engine_fen、不清 _engine_cache：同一局面再次出现时直接用回
        上次的分析结果，避免画面前后切换导致建议来回跳。
        """
        self.frame.clear_advice()
        self._engine_fen = ""

    def _request_engine(self, result, side: str) -> None:
        if self.engine_worker is None:
            return
        fen_line = result.fen_line(side)
        if not fen_line or fen_line == self._engine_fen:
            return
        # 同一局面之前算过：直接复用结果，不重新思考（避免建议来回跳）
        cached = self._engine_cache.get(fen_line)
        if cached is not None:
            self._engine_fen = fen_line
            self._engine_board = result
            self._engine_side = side
            self._apply_engine_result(cached, result, side)
            return

        self._engine_fen = fen_line
        self._engine_board = result
        self._engine_side = side
        self.engine_label.setText("引擎思考中…")
        self.frame.clear_advice()
        self.engine_worker.request(fen_line)

    def _apply_engine_result(self, payload: dict, board, side: str) -> None:
        move = payload.get("bestmove") or "-"
        if move in ("(none)", "0000", "none"):
            self.engine_label.setText("没有合法着法（将死 / 困毙）")
            self.frame.clear_advice()
            return
        depth = payload.get("depth")
        ms = payload.get("elapsed_ms")
        mate = payload.get("mate")
        score = red_score(payload, side)
        if mate is not None:
            who = "红方" if side == "w" else "黑方"
            short = f"{move} {who}杀{abs(mate)}"
            detail = f"{move} · {who}绝杀 {abs(mate)} 手 · d{depth}"
        else:
            value = abs(score or 0)
            if (score or 0) > 0:
                who, short = "红优", f"{move} 红+{value}"
            elif (score or 0) < 0:
                who, short = "黑优", f"{move} 黑+{value}"
            else:
                who, short = "均势", f"{move} 均势"
            detail = f"{move} · {who} {value} · d{depth} · {ms:.0f} ms"
        self.engine_label.setText(detail)
        if board is not None:
            self._draw_advice(board, move, short)

    def _on_engine_result(self, payload: dict) -> None:
        if payload.get("fen") != self._engine_fen:
            return
        # 记住结果：同一局面再出现时直接复用，避免建议来回跳
        fen = payload.get("fen")
        if fen:
            self._engine_cache[fen] = payload
            # 简单限量，避免长时间运行无限增长
            if len(self._engine_cache) > 64:
                for stale in list(self._engine_cache)[:-32]:
                    self._engine_cache.pop(stale, None)
        self._apply_engine_result(payload, self._engine_board, self._engine_side)

    def _draw_advice(self, board, move: str, text: str) -> None:
        if len(move) < 4:
            return
        try:
            (r1, c1), (r2, c2) = uci_to_cells(move)
        except (ValueError, IndexError):
            return
        grid = board.grid or {}
        x0, dx = grid.get("x0"), grid.get("dx")
        y0, dy = grid.get("y0"), grid.get("dy")
        if None in (x0, dx, y0, dy):
            return

        def point(row: int, col: int) -> tuple[float, float]:
            if board.rotated:
                col, row = 8 - col, 9 - row
            return x0 + col * dx, y0 + row * dy

        x1, y1 = point(r1, c1)
        x2, y2 = point(r2, c2)
        self.frame.set_advice(x1, y1, x2, y2, text)

    def _on_engine_failed(self, message: str) -> None:
        self._invalidate_advice()
        self.engine_label.setText(message[:80])

    def _on_engine_started(self) -> None:
        if not self.chk_engine.isChecked():
            return
        self.engine_label.setText("引擎就绪")

    def _on_engine_toggled(self, enabled: bool) -> None:
        self._schedule_session()
        if not enabled:
            self._invalidate_advice()
            if self.engine_worker is not None:
                self.engine_label.setText("引擎已关闭")
            return
        if self.engine_worker is None:
            self.engine_label.setText("未找到皮卡鱼引擎")
            return
        self.engine_label.setText("引擎就绪")
        if self._last_result is not None:
            self._engine_fen = ""
            self._request_engine(self._last_result, self._side)

    def _on_think_changed(self, _index: int) -> None:
        value = int(self.think_combo.currentData() or 2000)
        if self.engine_worker is not None:
            self.engine_worker.set_movetime(value)
        self._engine_fen = ""
        self._engine_cache.clear()      # 改了思考时间，旧结果作废
        self._schedule_session()
        if self.chk_engine.isChecked() and self._last_result is not None:
            self._request_engine(self._last_result, self._side)

    def _on_auto_fen(self, enabled: bool) -> None:
        self._schedule_session()
        if enabled and self.monitor.region() is not None:
            QTimer.singleShot(150, lambda: self._request_recognition("auto"))

    def _on_realtime(self, enabled: bool) -> None:
        self._schedule_session()
        self._sync_realtime(self.monitor.is_running())
        if enabled and self.monitor.is_running():
            self._request_recognition("realtime")

    def _sync_realtime(self, running: bool) -> None:
        want = running and self.chk_realtime.isChecked()
        if want and not self._realtime_timer.isActive():
            self._realtime_timer.start()
            self._request_recognition("realtime")
        elif not want and self._realtime_timer.isActive():
            self._realtime_timer.stop()

    def _on_side_changed(self, _index: int) -> None:
        side = self.side_combo.currentData() or "w"
        if side == self._side:
            return
        self._side = side
        self.tracker.reset(side)
        self._engine_board = None
        self._engine_cache.clear()
        self._invalidate_advice()
        if self._last_result is not None:
            self._last_fen = self._last_result.fen_line(side)
            self.fen_text.setText(self._last_fen)
            self.fen_writer.save(self._last_result, side, note="side")
            if self.chk_engine.isChecked():
                self._request_engine(self._last_result, side)
        self._schedule_session()

    def _copy_fen(self) -> None:
        if not self._last_fen:
            self._toast("还没有识别结果")
            return
        QApplication.clipboard().setText(self._last_fen)
        self._toast("FEN 已复制到剪贴板")

    def _open_fen_dir(self) -> None:
        try:
            FEN_DIR.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._toast(f"无法创建 FEN 目录：{exc}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(FEN_DIR)))

    # ------------------------------------------------------------------ 操作

    def _toggle_monitor(self) -> None:
        if self.monitor.is_running():
            self.monitor.stop()
            self._invalidate_advice()
            if self.engine_worker is not None:
                self.engine_label.setText("引擎待命")
            self._schedule_session()
            return
        try:
            self.monitor.start()
        except ValueError as exc:
            self._toast(str(exc))
            return
        self._schedule_session()

    def _open_selection(self) -> None:
        if self._overlay is not None:
            try:
                if self._overlay.isVisible():
                    self._overlay.raise_()
                    return
            except RuntimeError:
                self._overlay = None

        self._hide_region_overlays()
        try:
            image, desktop = self.monitor.desktop_image()
        except Exception as exc:
            self._sync_overlays(self.monitor.region(), self.monitor.is_running())
            self._toast(f"无法读取屏幕：{exc}")
            return

        self._overlay = SelectionOverlay(image, desktop)
        self._overlay.selected.connect(self._on_region_selected)
        self._overlay.canceled.connect(self._on_selection_canceled)
        self._overlay.destroyed.connect(self._forget_overlay)
        self._overlay.show()
        self._overlay.raise_()
        self._overlay.activateWindow()

    def _on_selection_canceled(self) -> None:
        self._sync_overlays(self.monitor.region(), self.monitor.is_running())

    def _forget_overlay(self, *_args) -> None:
        self._overlay = None

    def _on_region_selected(self, region: dict) -> None:
        try:
            self.monitor.set_region(region)
        except ValueError as exc:
            self._toast(str(exc))
            self._sync_overlays(self.monitor.region(), self.monitor.is_running())
            return
        self.stack.setCurrentWidget(self.preview)
        if not self.monitor.is_running():
            try:
                self.monitor.start()
            except ValueError as exc:
                self._toast(str(exc))
                return
        self.tracker.reset(self.side_combo.currentData() or "w")
        self._engine_board = None
        self._engine_cache.clear()
        self._invalidate_advice()
        if self.engine_worker is not None:
            self.engine_label.setText("引擎待命")
        self._toast("已开始监测这块区域")
        QTimer.singleShot(700, lambda: self._request_recognition("auto"))
        self._schedule_session()

    # ------------------------------------------------------------------ 屏幕边框与记忆

    def _sync_overlays(self, region: dict | None, running: bool) -> None:
        if self._closing:
            return
        if not region:
            self._hide_region_overlays()
            return

        self.frame.apply(region, running)
        if not self.frame.isVisible():
            self.frame.show()
        self.frame.raise_()

        key = (region["x"], region["y"], region["w"], region["h"])
        if key != self._panel_region:
            self.panel.place_beside(region, desktop_bounds())
            self._panel_region = key
        if not self.panel.isVisible():
            self.panel.show()
        self.panel.raise_()

    def _hide_region_overlays(self) -> None:
        self.frame.hide()
        self.panel.hide()
        self._panel_region = None

    def _schedule_session(self) -> None:
        self._session_timer.start(400)

    def _save_session(self) -> None:
        data = {
            "region": self.monitor.region(),
            "change_pct": self.monitor.sensitivity(),
            "save_snapshots": self.monitor.save_snapshots(),
            "fen_side": self.side_combo.currentData() or "w",
            "fen_auto": self.chk_auto_fen.isChecked(),
            "fen_realtime": self.chk_realtime.isChecked(),
            "engine": self.chk_engine.isChecked(),
            "think_ms": int(self.think_combo.currentData() or 2000),
            "running": self.monitor.is_running(),
        }
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            self._session_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def _restore_session(self) -> None:
        try:
            data = json.loads(self._session_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        region = data.get("region")
        if not isinstance(region, dict):
            return
        side = str(data.get("fen_side", "w"))
        index = self.side_combo.findData(side)
        if index >= 0:
            self.side_combo.blockSignals(True)
            self.side_combo.setCurrentIndex(index)
            self.side_combo.blockSignals(False)
            self._side = side
        auto = bool(data.get("fen_auto", True))
        self.chk_auto_fen.blockSignals(True)
        self.chk_auto_fen.setChecked(auto)
        self.chk_auto_fen.blockSignals(False)
        realtime = bool(data.get("fen_realtime", True))
        self.chk_realtime.blockSignals(True)
        self.chk_realtime.setChecked(realtime)
        self.chk_realtime.blockSignals(False)
        engine_on = bool(data.get("engine", True))
        self.chk_engine.blockSignals(True)
        self.chk_engine.setChecked(engine_on)
        self.chk_engine.blockSignals(False)
        think_ms = int(data.get("think_ms", 2000))
        think_index = self.think_combo.findData(think_ms)
        if think_index >= 0:
            self.think_combo.blockSignals(True)
            self.think_combo.setCurrentIndex(think_index)
            self.think_combo.blockSignals(False)
        if self.engine_worker is not None:
            self.engine_worker.set_movetime(int(self.think_combo.currentData() or 2000))
        self.tracker.reset(side)
        if not self.reader.available():
            self.fen_state.setText("缺少模型：models/board_yolo.onnx")

        try:
            self.monitor.set_region(region)
            self.monitor.set_sensitivity(float(data.get("change_pct", 1.0)))
            self.monitor.set_save_snapshots(bool(data.get("save_snapshots", True)))
            if data.get("running"):
                self.monitor.start()
        except (TypeError, ValueError):
            return
        self.monitor.emit_state()
        if auto:
            QTimer.singleShot(1500, lambda: self._request_recognition("auto"))

    # ------------------------------------------------------------------ 记录

    def _thumb_path(self, event: dict) -> Path | None:
        relative = event.get("thumb")
        if not relative:
            return None
        path = (DATA_DIR / relative).resolve()
        return path if path.is_file() else None

    def _add_event_row(self, event: dict, top: bool) -> None:
        row = EventRow(event, self._thumb_path(event))
        row.clicked.connect(self._open_event)
        if top:
            self.event_layout.insertWidget(0, row)
        else:
            self.event_layout.addWidget(row)
        self._rows.append(row)
        self._update_counts()

    def _load_events(self) -> None:
        for event in self.monitor.events():
            self._add_event_row(event, top=False)

    def _update_counts(self) -> None:
        count = len(self._rows)
        self.count_chip.setText(str(count))
        self.foot_count.setText(f"记录 {count} 条")
        self.empty_note.setVisible(count == 0)

    def _on_event(self, event: dict) -> None:
        self._add_event_row(event, top=True)
        self.scroll.verticalScrollBar().setValue(0)
        self._toast("记录了一次变化")
        if self.chk_auto_fen.isChecked():
            QTimer.singleShot(250, lambda: self._request_recognition("auto"))

    def _open_event(self, event: dict) -> None:
        path = self.monitor.snapshot_path(event)
        if path is None:
            self._toast("这次变化没有保存截图")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _clear_events(self) -> None:
        if not self._rows:
            self._toast("还没有记录")
            return
        if not self._clear_armed:
            self._clear_armed = True
            self.btn_clear.setText("再点一次清空")
            self.btn_clear.setStyleSheet("color: #a5583d;")
            QTimer.singleShot(3000, self._disarm_clear)
            return

        self._clear_armed = False
        self.btn_clear.setText("清空")
        self.btn_clear.setStyleSheet("")
        removed = self.monitor.clear_events()
        for row in self._rows:
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()
        self._update_counts()
        self._toast(f"已清空 {removed} 条记录")

    def _disarm_clear(self) -> None:
        if self._clear_armed:
            self._clear_armed = False
            self.btn_clear.setText("清空")
            self.btn_clear.setStyleSheet("")

    # ------------------------------------------------------------------ 杂项

    def _toast(self, text: str) -> None:
        self.toast.show_message(text)
        self._place_toast()

    def _place_toast(self) -> None:
        self.toast.adjustSize()
        self.toast.move(
            self.width() - self.toast.width() - 26,
            self.height() - self.toast.height() - 44,
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.toast.isVisible():
            self._place_toast()

    def closeEvent(self, event) -> None:
        if self._closing:
            super().closeEvent(event)
            return
        self._closing = True
        self._session_timer.stop()
        self._realtime_timer.stop()
        self._save_session()

        # 先撤掉所有置顶浮层：它们是独立顶层窗口，
        # 如果留着，Qt 会认为还有窗口没关，主窗口关掉后事件循环不退出。
        self._hide_region_overlays()
        if self._overlay is not None:
            try:
                self._overlay.close()
            except RuntimeError:
                self._overlay = None

        self.recognition.stop()
        if self.engine_worker is not None:
            self.engine_worker.stop()
        self.monitor.stop()
        try:
            self.frame.close()
            self.panel.close()
        except RuntimeError:
            pass
        super().closeEvent(event)
        app = QApplication.instance()
        if app is not None:
            app.quit()


def _setup_logging() -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=str(DATA_DIR / "app.log"),
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(message)s",
            encoding="utf-8",
        )
    except OSError:
        return

    previous = sys.excepthook

    def hook(exc_type, exc_value, exc_tb):
        logging.exception("uncaught exception", exc_info=(exc_type, exc_value, exc_tb))
        try:
            previous(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    sys.excepthook = hook


def _run_diagnose(argv: list[str]) -> int:
    """打包后自检：python/exe --diagnose <图片> [--out result.json]"""
    from PIL import Image

    import board_reader
    from engine_service import PikafishEngine, find_engine

    image_path = None
    out_path = DATA_DIR / "diagnose.json"
    if "--diagnose" in argv:
        index = argv.index("--diagnose")
        if index + 1 < len(argv):
            image_path = Path(argv[index + 1])
    if "--out" in argv:
        index = argv.index("--out")
        if index + 1 < len(argv):
            out_path = Path(argv[index + 1])

    payload: dict = {
        "version": APP_VERSION,
        "frozen": bool(getattr(sys, "frozen", False)),
        "executable": sys.executable,
        "data_dir": str(DATA_DIR),
        "model": str(board_reader.MODEL_PATH),
        "model_exists": board_reader.MODEL_PATH.is_file(),
    }
    engine_exe, engine_nnue = find_engine()
    payload["engine_exe"] = str(engine_exe) if engine_exe else None
    payload["engine_nnue"] = str(engine_nnue) if engine_nnue else None

    if image_path is not None and board_reader.MODEL_PATH.is_file():
        result = board_reader.BoardReader().recognize(Image.open(image_path).convert("RGB"))
        payload.update(
            {
                "image": str(image_path),
                "ok": result.ok,
                "fen": result.fen,
                "pieces": result.pieces,
                "message": result.message,
                "elapsed_ms": round(result.elapsed_ms, 1),
            }
        )
        if result.ok and engine_exe is not None:
            engine = None
            try:
                engine = PikafishEngine(engine_exe, engine_nnue)
                analysis = engine.analyze(result.fen_line("w"), 400)
                payload["engine_bestmove"] = analysis.get("bestmove")
                payload["engine_score"] = analysis.get("score")
                payload["engine_depth"] = analysis.get("depth")
            except Exception as exc:
                payload["engine_error"] = f"{type(exc).__name__}: {exc}"
            finally:
                if engine is not None:
                    engine.close()

    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logging.error("diagnose write failed: %s", exc)
    try:
        print(json.dumps(payload, ensure_ascii=False))
    except Exception:
        pass
    return 0 if payload.get("ok", True) else 1


def main() -> int:
    argv = sys.argv[1:]
    if "--diagnose" in argv:
        return _run_diagnose(argv)

    _setup_logging()
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, False)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    enable_dpi_awareness()

    app = QApplication(sys.argv)
    app.setApplicationName("屏间观测")
    app.setStyle("Fusion")
    app.setStyleSheet(THEME)

    try:
        window = MainWindow()
        window.show()
    except Exception:
        logging.exception("startup failed")
        try:
            QMessageBox.critical(
                None,
                "屏间观测启动失败",
                "详细错误已写入：\n" + str(DATA_DIR / "app.log"),
            )
        except Exception:
            pass
        return 1

    screen = app.primaryScreen().availableGeometry()
    window.move(
        screen.center().x() - window.width() // 2,
        screen.center().y() - window.height() // 2,
    )
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())