"""整屏框选层：在桌面截图上拖出要监测的矩形。"""

from __future__ import annotations

from PyQt5.QtCore import QPoint, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from monitor import to_qimage
from overlay import exclude_from_capture


class SelectionOverlay(QWidget):
    selected = pyqtSignal(dict)
    canceled = pyqtSignal()

    HINT = "拖拽框选区域 · Enter 确认 · Esc 取消"

    def __init__(self, screenshot, desktop: dict) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowTitle("框选屏幕区域")
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setGeometry(desktop["x"], desktop["y"], desktop["w"], desktop["h"])

        self._desktop = desktop
        self._pixmap = QPixmap.fromImage(to_qimage(screenshot, max_width=0))
        self._selection: QRect | None = None
        self._anchor: QPoint | None = None
        self._dragging = False

        self._build_bar()

    # ------------------------------------------------------------------ 子控件

    def _build_bar(self) -> None:
        self._bar = QFrame(self)
        self._bar.setObjectName("selectBar")
        self._bar.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self._bar)
        lay.setContentsMargins(14, 10, 10, 10)
        lay.setSpacing(10)

        self._size_label = QLabel("至少 16 × 16", self._bar)
        self._size_label.setObjectName("selectSize")

        cancel = QPushButton("取消", self._bar)
        cancel.setObjectName("outline")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self._cancel)

        confirm = QPushButton("确认并开始监测", self._bar)
        confirm.setObjectName("primary")
        confirm.setCursor(Qt.PointingHandCursor)
        confirm.clicked.connect(self._confirm)

        lay.addWidget(self._size_label)
        lay.addSpacing(6)
        lay.addWidget(cancel)
        lay.addWidget(confirm)

        self._bar.setStyleSheet(
            "QFrame#selectBar { background: #faf5ef; border: 1px solid rgba(181, 101, 74, 120);"
            " border-radius: 13px; }"
        )
        self._bar.hide()

    # ------------------------------------------------------------------ 生命周期

    def showEvent(self, event) -> None:
        super().showEvent(event)
        exclude_from_capture(self)
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)
        self.grabKeyboard()

    def closeEvent(self, event) -> None:
        self.releaseKeyboard()
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self._cancel()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._confirm()
        else:
            super().keyPressEvent(event)

    # ------------------------------------------------------------------ 绘制

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(self.rect(), self._pixmap)

        self._paint_dim(painter)
        self._paint_hint(painter)

        if self._selection and self._selection.width() > 2 and self._selection.height() > 2:
            self._paint_selection(painter)

    def _paint_dim(self, painter: QPainter) -> None:
        dim = QColor(122, 99, 80, 118)
        full = self.rect()
        selection = self._selection
        if not selection or selection.width() <= 2 or selection.height() <= 2:
            painter.fillRect(full, dim)
            return
        painter.fillRect(QRect(full.left(), full.top(), full.width(), selection.top() - full.top()), dim)
        painter.fillRect(
            QRect(full.left(), selection.bottom() + 1, full.width(), full.bottom() - selection.bottom()),
            dim,
        )
        painter.fillRect(
            QRect(full.left(), selection.top(), selection.left() - full.left(), selection.height() + 1),
            dim,
        )
        painter.fillRect(
            QRect(selection.right() + 1, selection.top(), full.right() - selection.right(), selection.height() + 1),
            dim,
        )

    def _paint_hint(self, painter: QPainter) -> None:
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(self.HINT) + 32
        height = metrics.height() + 16
        rect = QRectF((self.width() - width) / 2, 24, width, height)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(250, 245, 239, 238))
        painter.drawRoundedRect(rect, 12, 12)
        painter.setPen(QColor("#6f5a4a"))
        painter.drawText(rect, Qt.AlignCenter, self.HINT)

    def _paint_selection(self, painter: QPainter) -> None:
        selection = self._selection
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor("#b5654a"), 2))
        painter.drawRect(selection)

        painter.setBrush(QColor("#faf5ef"))
        painter.setPen(QPen(QColor("#b5654a"), 2))
        for x, y in (
            (selection.left(), selection.top()),
            (selection.right(), selection.top()),
            (selection.left(), selection.bottom()),
            (selection.right(), selection.bottom()),
        ):
            painter.drawRoundedRect(QRectF(x - 4, y - 4, 8, 8), 2, 2)

        size = self._screen_size()
        text = f"{size.width()} × {size.height()} px"
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + 20
        height = metrics.height() + 8
        x = min(max(8, selection.center().x() - width / 2), self.width() - width - 8)
        if selection.bottom() + height + 12 < self.height():
            y = selection.bottom() + 10
        else:
            y = selection.top() - height - 10
        box = QRectF(x, y, width, height)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(250, 245, 239, 240))
        painter.drawRoundedRect(box, 8, 8)
        painter.setPen(QColor("#5f4b3c"))
        painter.drawText(box, Qt.AlignCenter, text)

    # ------------------------------------------------------------------ 拖拽

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._anchor = event.pos()
            self._selection = None
            self._bar.hide()
            self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and self._anchor is not None:
            self._selection = self._rect_between(self._anchor, event.pos())
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or not self._dragging:
            return
        self._dragging = False
        if self._anchor is not None:
            self._selection = self._rect_between(self._anchor, event.pos())
        self._anchor = None
        if self._selection and (
            self._selection.width() < 16 or self._selection.height() < 16
        ):
            self._selection = None
        if self._selection:
            self._update_bar()
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._confirm()

    def _rect_between(self, start: QPoint, end: QPoint) -> QRect:
        left, right = sorted((start.x(), end.x()))
        top, bottom = sorted((start.y(), end.y()))
        rect = QRect(left, top, right - left, bottom - top)
        return rect.intersected(self.rect())

    # ------------------------------------------------------------------ 结果

    def _screen_size(self) -> QSize:
        selection = self._selection or QRect()
        sx = self._desktop["w"] / max(1, self.width())
        sy = self._desktop["h"] / max(1, self.height())
        return QSize(round(selection.width() * sx), round(selection.height() * sy))

    def _update_bar(self) -> None:
        size = self._screen_size()
        self._size_label.setText(f"{size.width()} × {size.height()} px")
        self._bar.adjustSize()
        x = (self.width() - self._bar.width()) // 2
        y = self.height() - self._bar.height() - 34
        self._bar.move(max(8, x), max(8, y))
        self._bar.show()
        self._bar.raise_()

    def _region(self) -> dict[str, int] | None:
        if not self._selection:
            return None
        size = self._screen_size()
        if size.width() < 16 or size.height() < 16:
            return None
        sx = self._desktop["w"] / max(1, self.width())
        sy = self._desktop["h"] / max(1, self.height())
        selection = self._selection
        return {
            "x": self._desktop["x"] + round(selection.left() * sx),
            "y": self._desktop["y"] + round(selection.top() * sy),
            "w": size.width(),
            "h": size.height(),
        }

    def _confirm(self) -> None:
        region = self._region()
        if not region:
            return
        self.selected.emit(region)
        self.close()

    def _cancel(self) -> None:
        self.canceled.emit()
        self.close()
