"""屏幕上的监测边框与浮动灵敏度面板。

边框窗口完全鼠标穿透，不影响被监测区域的操作；
面板紧贴边框外侧，只放一个灵敏度滑杆。
"""

from __future__ import annotations

import math

from PyQt5.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

WDA_EXCLUDEFROMCAPTURE = 0x11


def exclude_from_capture(widget) -> None:
    """让浮层不出现在屏幕截图里：用户看得见，程序截屏看不到。"""
    try:
        import ctypes

        hwnd = int(widget.winId())
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass


PANEL_STYLE = """
QFrame#panelCard {
    background: #fffdfa;
    border: 1px solid rgba(212, 163, 115, 165);
    border-radius: 13px;
}
QLabel#panelLabel { color: #6f5a4a; font-size: 12px; }
QLabel#panelFootLabel { color: #8a7362; font-size: 11px; }
QLabel#panelValue {
    color: #a5583d;
    font-size: 13px;
    font-family: "Cascadia Mono", "Consolas", monospace;
}
QLabel#panelRatio {
    color: #8a7362;
    font-size: 12px;
    font-family: "Cascadia Mono", "Consolas", monospace;
}
QLabel#panelRatio[hot="true"] { color: #b5654a; font-weight: 600; }
/* 红/黑分段按钮用内联样式在 _set_side() 里绘制，见 overlay.py */
QCheckBox#panelCheck {
    font-size: 12px;
    color: #6f5a4a;
    spacing: 6px;
}
QCheckBox#panelCheck::indicator {
    width: 14px; height: 14px;
    border: 1px solid rgba(181, 101, 74, 150);
    border-radius: 4px;
    background: #fffdfa;
}
QCheckBox#panelCheck::indicator:checked { background: #a5583d; border-color: #a5583d; }
QFrame#panelDivider { background: rgba(212, 163, 115, 80); border: none; }
"""


class RegionFrame(QWidget):
    """围着监测区域的细边框，鼠标事件全部穿透到下面的程序。"""

    MARGIN = 6

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._region: dict[str, int] | None = None
        self._running = False
        self._advice: tuple[float, float, float, float, str] | None = None

    def apply(self, region: dict[str, int], running: bool) -> None:
        if self._region != region:
            self._advice = None
        self._region = region
        self._running = running
        margin = self.MARGIN
        self.setGeometry(
            region["x"] - margin,
            region["y"] - margin,
            region["w"] + margin * 2,
            region["h"] + margin * 2,
        )
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        exclude_from_capture(self)

    def set_advice(self, x1: float, y1: float, x2: float, y2: float, text: str) -> None:
        """坐标是监测区域内的像素坐标（左上角为 0,0）。"""
        self._advice = (x1, y1, x2, y2, text)
        self.update()

    def clear_advice(self) -> None:
        if self._advice is not None:
            self._advice = None
            self.update()

    def paintEvent(self, _event) -> None:
        if not self._region:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor("#b5654a") if self._running else QColor("#d4a373")

        rect = QRectF(4.5, 4.5, self.width() - 9, self.height() - 9)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(color, 1.4))
        painter.drawRect(rect)

        pen = QPen(color, 4)
        pen.setCapStyle(Qt.FlatCap)
        painter.setPen(pen)
        length = min(20.0, rect.width() / 3, rect.height() / 3)
        left, top = rect.left(), rect.top()
        right, bottom = rect.right(), rect.bottom()
        for x, y, dx, dy in (
            (left, top, 1, 1),
            (right, top, -1, 1),
            (left, bottom, 1, -1),
            (right, bottom, -1, -1),
        ):
            painter.drawLine(QPointF(x, y), QPointF(x + dx * length, y))
            painter.drawLine(QPointF(x, y), QPointF(x, y + dy * length))

        self._paint_advice(painter)

    def _paint_advice(self, painter: QPainter) -> None:
        if not self._advice:
            return
        x1, y1, x2, y2, text = self._advice
        margin = self.MARGIN
        start = QPointF(x1 + margin, y1 + margin)
        end = QPointF(x2 + margin, y2 + margin)
        color = QColor(181, 101, 74, 215)

        painter.setPen(QPen(color, 5, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(start, end)

        angle = math.atan2(end.y() - start.y(), end.x() - start.x())
        spread = math.radians(26)
        head_len = max(12.0, min(22.0, math.hypot(end.x() - start.x(), end.y() - start.y()) * 0.3))
        left = QPointF(end.x() - head_len * math.cos(angle - spread),
                       end.y() - head_len * math.sin(angle - spread))
        right = QPointF(end.x() - head_len * math.cos(angle + spread),
                        end.y() - head_len * math.sin(angle + spread))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([end, left, right]))

        painter.setBrush(QColor(250, 245, 239, 225))
        painter.setPen(QPen(color, 3))
        painter.drawEllipse(start, 7, 7)

        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + 20
        height = metrics.height() + 8
        mid_x = (start.x() + end.x()) / 2 - width / 2
        label_x = min(max(8.0, mid_x), self.width() - width - 8)
        label_y = min(max(8.0, min(start.y(), end.y()) - height - 14), self.height() - height - 8)
        rect = QRectF(label_x, label_y, width, height)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 253, 250, 238))
        painter.drawRoundedRect(rect, 8, 8)
        painter.setPen(QColor("#8f4a33"))
        painter.drawText(rect, Qt.AlignCenter, text)


class SensitivityPanel(QWidget):
    value_changed = pyqtSignal(float)
    side_changed = pyqtSignal(str)        # "w" / "b"
    engine_toggled = pyqtSignal(bool)

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowTitle("灵敏度")
        self.setToolTip("拖动标题或卡片空白处可移动面板")
        self.setStyleSheet(PANEL_STYLE)
        self.setFixedWidth(248)

        shell = QVBoxLayout(self)
        shell.setContentsMargins(8, 8, 8, 8)
        card = QFrame()
        card.setObjectName("panelCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        shell.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 9, 12, 11)
        lay.setSpacing(4)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        title = QLabel("灵敏度")
        title.setObjectName("panelLabel")
        title.setToolTip("拖动标题或卡片空白处可移动面板")
        self.value_label = QLabel("1.0%")
        self.value_label.setObjectName("panelValue")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.value_label)
        lay.addLayout(head)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(2, 200)
        self.slider.setValue(10)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(10)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.setToolTip("变化面积超过该比例才记录")
        lay.addWidget(self.slider)

        self.slider.valueChanged.connect(self._on_slider)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(6)
        foot_title = QLabel("当前变化")
        foot_title.setObjectName("panelFootLabel")
        self.ratio_label = QLabel("0.00%")
        self.ratio_label.setObjectName("panelRatio")
        foot.addWidget(foot_title)
        foot.addStretch(1)
        foot.addWidget(self.ratio_label)
        lay.addLayout(foot)

        divider = QFrame()
        divider.setObjectName("panelDivider")
        divider.setAttribute(Qt.WA_StyledBackground, True)
        divider.setFixedHeight(1)
        lay.addWidget(divider)

        # 轮到哪一方：两个互斥的分段按钮
        side_row = QHBoxLayout()
        side_row.setContentsMargins(0, 0, 0, 0)
        side_row.setSpacing(6)
        side_title = QLabel("轮到")
        side_title.setObjectName("panelFootLabel")
        side_row.addWidget(side_title)
        self.btn_side_red = QPushButton("红方")
        self.btn_side_black = QPushButton("黑方")
        for btn, value in ((self.btn_side_red, "w"), (self.btn_side_black, "b")):
            btn.setObjectName("segBtn")
            btn.setCheckable(True)
            btn.setFixedHeight(24)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _checked, v=value: self._set_side(v))
            side_row.addWidget(btn, 1)
        lay.addLayout(side_row)

        # 推荐走法开关
        self.chk_engine = QCheckBox("显示推荐走法")
        self.chk_engine.setObjectName("panelCheck")
        self.chk_engine.setChecked(True)
        self.chk_engine.setCursor(Qt.PointingHandCursor)
        self.chk_engine.setToolTip("关闭后不再画最优走法箭头（引擎也随之停止计算）")
        self.chk_engine.toggled.connect(self.engine_toggled.emit)
        lay.addWidget(self.chk_engine)

        self._side = "w"
        self._set_side("w", emit=False)
        self._threshold = 1.0
        self._ratio = 0.0

        self._drag_origin: QPoint | None = None
        for widget in (card, title, self.value_label):
            widget.installEventFilter(self)

    # ------------------------------------------------------------------ 数值

    def showEvent(self, event) -> None:
        super().showEvent(event)
        exclude_from_capture(self)

    def set_value(self, change_pct: float) -> None:
        self._threshold = float(change_pct)
        value = max(2, min(200, int(round(change_pct * 10))))
        if self.slider.value() == value:
            self.value_label.setText(f"{change_pct:.1f}%")
            self._refresh_ratio()
            return
        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)
        self.value_label.setText(f"{change_pct:.1f}%")
        self._refresh_ratio()

    def _set_side(self, side: str, emit: bool = True) -> None:
        side = "w" if side not in ("w", "b") else side
        if self._side == side and emit:
            # 点当前已选中的一侧：保持选中，不回退
            pass
        self._side = side
        self.btn_side_red.setChecked(side == "w")
        self.btn_side_black.setChecked(side == "b")
        # 直接用内联样式画选中态：属性选择器在动态 QSS 下容易被缓存住不刷新
        for btn in (self.btn_side_red, self.btn_side_black):
            if btn.isChecked():
                btn.setStyleSheet(
                    "QPushButton { background: #a5583d; border: 1px solid #a5583d;"
                    " color: #fffdfa; font-weight: 600; border-radius: 7px;"
                    " font-size: 12px; padding: 3px 0px; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: transparent;"
                    " border: 1px solid rgba(181, 101, 74, 110); color: #8a7362;"
                    " border-radius: 7px; font-size: 12px; padding: 3px 0px; }"
                    "QPushButton:hover { border-color: #b5654a; color: #b5654a; }"
                )
        if emit:
            self.side_changed.emit(side)

    def set_side(self, side: str) -> None:
        """外部同步走子方（不触发信号）。"""
        if side != self._side:
            self._set_side(side, emit=False)

    def set_engine_enabled(self, enabled: bool) -> None:
        """外部同步开关状态（不触发信号）。"""
        if self.chk_engine.isChecked() != bool(enabled):
            self.chk_engine.blockSignals(True)
            self.chk_engine.setChecked(bool(enabled))
            self.chk_engine.blockSignals(False)

    def set_ratio(self, ratio: float, threshold: float | None = None) -> None:
        self._ratio = max(0.0, float(ratio))
        if threshold is not None:
            self._threshold = float(threshold)
        self._refresh_ratio()

    def _refresh_ratio(self) -> None:
        self.ratio_label.setText(f"{self._ratio:.2f}%")
        hot = "true" if self._ratio >= self._threshold else "false"
        if self.ratio_label.property("hot") != hot:
            self.ratio_label.setProperty("hot", hot)
            self.ratio_label.style().unpolish(self.ratio_label)
            self.ratio_label.style().polish(self.ratio_label)

    def _on_slider(self, value: int) -> None:
        change_pct = round(value / 10.0, 1)
        self._threshold = change_pct
        self.value_label.setText(f"{change_pct:.1f}%")
        self._refresh_ratio()
        self.value_changed.emit(change_pct)

    # ------------------------------------------------------------------ 摆放

    def place_beside(self, region: dict[str, int], desktop: dict[str, int]) -> None:
        self.adjustSize()
        width, height = self.width(), self.height()
        gap = 14

        x = region["x"] + region["w"] + gap
        y = region["y"] + 4
        if x + width > desktop["x"] + desktop["w"] - 8:
            x = region["x"] - width - gap
        if x < desktop["x"] + 8:
            # 左右都放不下：优先放在下方，再不行放上方。
            x = region["x"] + region["w"] - width
            y = region["y"] + region["h"] + gap
            if y + height > desktop["y"] + desktop["h"] - 8:
                y = region["y"] - height - gap

        x = max(desktop["x"] + 8, min(x, desktop["x"] + desktop["w"] - width - 8))
        y = max(desktop["y"] + 8, min(y, desktop["y"] + desktop["h"] - height - 8))
        self.move(x, y)

    # ------------------------------------------------------------------ 拖动

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._drag_origin = event.globalPos() - self.frameGeometry().topLeft()
            return True
        if event.type() == QEvent.MouseMove and self._drag_origin is not None:
            self.move(event.globalPos() - self._drag_origin)
            return True
        if event.type() == QEvent.MouseButtonRelease:
            self._drag_origin = None
            return True
        return super().eventFilter(obj, event)
