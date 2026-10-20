"""界面组件与主题（赤陶暖调）。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt5.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

THEME = """
QWidget {
    color: #6f5a4a;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
}
QMainWindow, #root { background: #faf5ef; }

QFrame#card {
    background: #fffdfa;
    border: 1px solid rgba(212, 163, 115, 70);
    border-radius: 18px;
}
QFrame#stage {
    background: #f2e7d9;
    border: 1px solid rgba(212, 163, 115, 80);
    border-radius: 14px;
}
QFrame#softBox {
    background: rgba(212, 163, 115, 30);
    border: 1px solid rgba(212, 163, 115, 60);
    border-radius: 12px;
}
QFrame#divider { background: rgba(212, 163, 115, 70); border: none; }
QFrame#fenBox {
    background: rgba(212, 163, 115, 22);
    border: 1px solid rgba(212, 163, 115, 80);
    border-radius: 14px;
}
QLabel#h3 { font-size: 13px; font-weight: 600; color: #5f4b3c; }
QLabel#fenText {
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    color: #5f4b3c;
    background: #fffdfa;
    border: 1px solid rgba(212, 163, 115, 85);
    border-radius: 9px;
    padding: 8px 10px;
}
QComboBox {
    font-size: 12px;
    color: #5f4b3c;
    background: #fffdfa;
    border: 1px solid rgba(181, 101, 74, 110);
    border-radius: 8px;
    padding: 4px 10px;
    min-width: 74px;
}
QComboBox:hover { border-color: #b5654a; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView {
    background: #fffdfa;
    border: 1px solid rgba(212, 163, 115, 120);
    selection-background-color: rgba(212, 163, 115, 80);
    color: #5f4b3c;
}
QFrame#eventRow { border-radius: 10px; background: transparent; }
QFrame#eventRow:hover { background: rgba(212, 163, 115, 34); }
QFrame#eventRow:focus { border: 1px solid rgba(181, 101, 74, 130); }

QLabel#brandTitle { font-size: 18px; font-weight: 600; color: #5f4b3c; }
QLabel#brandKicker { font-size: 10px; color: #b5654a; }
QLabel#h1 { font-size: 19px; font-weight: 600; color: #5f4b3c; }
QLabel#h2 { font-size: 16px; font-weight: 600; color: #5f4b3c; }
QLabel#sub { font-size: 12px; color: #6f5a4a; }
QLabel#muted { font-size: 12px; color: #6f5a4a; }
QLabel#monoValue { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 13px; color: #a5583d; }
QLabel#chip {
    background: rgba(212, 163, 115, 38);
    border: 1px solid rgba(212, 163, 115, 90);
    border-radius: 11px;
    padding: 4px 10px;
    font-size: 11px;
    color: #6f5a4a;
}
QLabel#countChip {
    background: rgba(212, 163, 115, 55);
    border-radius: 9px;
    padding: 1px 8px;
    font-size: 11px;
    color: #6f5a4a;
}
QLabel#emptyTitle { font-size: 16px; font-weight: 600; color: #5f4b3c; }
QLabel#emptyText { font-size: 12px; color: #6f5a4a; }
QLabel#emptyNote { font-size: 12px; color: #6f5a4a; }
QLabel#eventTime { font-size: 13px; font-weight: 500; color: #5f4b3c; }
QLabel#eventDur { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 11px; color: #6f5a4a; }
QLabel#eventSub { font-size: 12px; color: #6f5a4a; }
QLabel#eventThumb { background: rgba(212, 163, 115, 45); border: 1px solid rgba(212, 163, 115, 70); border-radius: 9px; font-size: 10px; color: #6f5a4a; }
QLabel#hint { font-size: 12px; color: #6f5a4a; }
QLabel#footerText, QLabel#version { font-size: 11px; color: #6f5a4a; }
QLabel#statusLine {
    background: rgba(181, 101, 74, 28);
    border: 1px solid rgba(181, 101, 74, 70);
    border-radius: 10px;
    padding: 9px 12px;
    color: #8f4a33;
    font-size: 12px;
}
QLabel#toast {
    background: #7a6350;
    color: #faf5ef;
    border-radius: 11px;
    padding: 10px 16px;
    font-size: 12px;
}
QLabel#selectSize { font-size: 12px; color: #6f5a4a; }

QPushButton {
    font-size: 13px;
    border: 1px solid transparent;
    border-radius: 11px;
    padding: 9px 16px;
    background: transparent;
}
QPushButton:focus { border: 1px solid rgba(181, 101, 74, 150); }
QPushButton#primary {
    background: #a5583d;
    color: #faf5ef;
    font-weight: 600;
    padding: 11px 18px;
}
QPushButton#primary:hover { background: #8f4a33; }
QPushButton#primary:pressed { background: #7f422d; padding-top: 13px; padding-bottom: 9px; }
QPushButton#primary:disabled { background: rgba(165, 88, 61, 90); color: rgba(250, 245, 239, 170); }
QPushButton#outline { color: #a5583d; border: 1px solid rgba(181, 101, 74, 120); padding: 8px 14px; }
QPushButton#outline:hover { background: rgba(212, 163, 115, 40); }
QPushButton#outline:pressed { background: rgba(212, 163, 115, 70); padding-top: 10px; padding-bottom: 6px; }
QPushButton#ghost { color: #6f5a4a; padding: 5px 10px; border-radius: 9px; font-size: 12px; }
QPushButton#ghost:hover { background: rgba(212, 163, 115, 40); color: #a5583d; }
QPushButton#ghost:pressed { background: rgba(212, 163, 115, 75); }

QCheckBox { font-size: 12px; color: #6f5a4a; spacing: 8px; }
QCheckBox::indicator {
    width: 15px; height: 15px;
    border: 1px solid rgba(181, 101, 74, 150);
    border-radius: 4px;
    background: #fffdfa;
}
QCheckBox::indicator:hover { border-color: #b5654a; }
QCheckBox::indicator:checked { background: #a5583d; border-color: #a5583d; }
QCheckBox::indicator:checked:hover { background: #8f4a33; }
QSlider { min-height: 22px; }
QSlider::groove:horizontal { height: 6px; background: rgba(212, 163, 115, 95); border-radius: 3px; }
QSlider::sub-page:horizontal { background: #b5654a; border-radius: 3px; }
QSlider::handle:horizontal {
    width: 14px; height: 14px; margin: -7px 0;
    border-radius: 10px; background: #b5654a; border: 3px solid #fffdfa;
}
QSlider::handle:horizontal:hover { background: #8f4a33; }

QProgressBar#meter {
    background: rgba(212, 163, 115, 80);
    border: none;
    border-radius: 3px;
}
QProgressBar#meter::chunk { background: #b5654a; border-radius: 3px; }
QProgressBar#meter[hot="true"]::chunk { background: #8b9d77; }

QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QWidget#eventContainer { background: transparent; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(212, 163, 115, 130); border-radius: 4px; min-height: 26px; }
QScrollBar::handle:vertical:hover { background: rgba(181, 101, 74, 150); }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

QToolTip {
    background: #7a6350;
    color: #faf5ef;
    border: none;
    padding: 6px 9px;
    border-radius: 6px;
    font-size: 12px;
}
"""


def qlabel(text: str = "", name: str | None = None, parent: QWidget | None = None) -> QLabel:
    label = QLabel(text, parent)
    if name:
        label.setObjectName(name)
    return label


def make_card(parent: QWidget | None = None) -> QFrame:
    card = QFrame(parent)
    card.setObjectName("card")
    card.setAttribute(Qt.WA_StyledBackground, True)
    return card


def _draw_mark(painter: QPainter, size: float) -> None:
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.3, size * 0.3)
    painter.fillPath(path, QColor("#b5654a"))
    pen = QPen(QColor("#faf5ef"), size * 0.072)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(
        QRectF(size * 0.24, size * 0.25, size * 0.52, size * 0.35),
        size * 0.07,
        size * 0.07,
    )
    painter.drawLine(QPointF(size * 0.5, size * 0.6), QPointF(size * 0.5, size * 0.72))
    painter.drawLine(QPointF(size * 0.37, size * 0.72), QPointF(size * 0.63, size * 0.72))


def brand_pixmap(size: int = 44) -> QPixmap:
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(ratio, ratio)
    _draw_mark(painter, size)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def app_icon() -> QIcon:
    return QIcon(brand_pixmap(64))


class StatusPill(QFrame):
    STATES = {
        "idle": ("rgba(212, 163, 115, 32)", "rgba(212, 163, 115, 95)", "#d4a373"),
        "live": ("rgba(139, 157, 119, 45)", "rgba(139, 157, 119, 115)", "#8b9d77"),
        "paused": ("rgba(122, 99, 80, 24)", "rgba(122, 99, 80, 75)", "#7a6350"),
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statusPill")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(13, 6, 13, 6)
        lay.setSpacing(8)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        self.text = qlabel("待框选")
        lay.addWidget(self.dot)
        lay.addWidget(self.text)
        self.set_state("idle", "待框选")

    def set_state(self, state: str, text: str) -> None:
        background, border, dot = self.STATES.get(state, self.STATES["idle"])
        self.setStyleSheet(
            f"QFrame#statusPill {{ background: {background}; border: 1px solid {border}; "
            "border-radius: 14px; }"
        )
        self.dot.setStyleSheet(f"background: {dot}; border-radius: 4px;")
        self.text.setText(text)


class PreviewView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image = None
        self.setMinimumHeight(320)

    def set_image(self, image) -> None:
        self._image = image
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 13, 13)
        painter.fillPath(path, QColor("#f2e7d9"))

        image = self._image
        if image is None or image.isNull():
            painter.setPen(QColor("#6f5a4a"))
            painter.drawText(self.rect(), Qt.AlignCenter, "正在等待画面…")
            return

        painter.setClipPath(path)
        target = QSize(image.width(), image.height())
        target.scale(self.size(), Qt.KeepAspectRatio)
        x = (self.width() - target.width()) // 2
        y = (self.height() - target.height()) // 2
        painter.drawImage(
            QRectF(x, y, target.width(), target.height()),
            image,
        )


class EmptyArt(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(96, 72)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(self.width() / 96, self.height() / 72)

        dashed = QPen(QColor("#d4a373"), 1.6)
        dashed.setDashPattern([4, 4])
        painter.setPen(dashed)
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(1.5, 1.5, 93, 69), 10, 10)

        bracket = QPen(QColor("#b5654a"), 2.4)
        bracket.setCapStyle(Qt.RoundCap)
        bracket.setJoinStyle(Qt.RoundJoin)
        painter.setPen(bracket)
        for path in (
            [(14, 28), (14, 18), (18, 14), (28, 14)],
            [(68, 14), (78, 14), (82, 18), (82, 28)],
            [(82, 44), (82, 54), (78, 58), (68, 58)],
            [(28, 58), (18, 58), (14, 54), (14, 44)],
        ):
            painter.drawPolyline(*[QPointF(x, y) for x, y in path])

        painter.setPen(QPen(QColor("#b5654a"), 2))
        painter.drawEllipse(QRectF(39, 27, 18, 18))
        painter.drawLine(QPointF(48, 31), QPointF(48, 36))
        painter.drawLine(QPointF(48, 36), QPointF(52, 38))


class EmptyState(QWidget):
    def __init__(self, on_select, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 28, 28, 28)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignCenter)

        art = EmptyArt()
        title = qlabel("先框选一块屏幕", "emptyTitle")
        text = qlabel("在整屏截图上拖出矩形，之后这块区域的变化会在本机持续记录。", "emptyText")
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignCenter)
        text.setMaximumWidth(360)

        button = QPushButton("框选屏幕区域")
        button.setObjectName("primary")
        button.setMinimumHeight(42)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(on_select)

        lay.addWidget(art, 0, Qt.AlignHCenter)
        lay.addWidget(title, 0, Qt.AlignHCenter)
        lay.addWidget(text, 0, Qt.AlignHCenter)
        lay.addSpacing(4)
        lay.addWidget(button, 0, Qt.AlignHCenter)


class CheckBox(QCheckBox):
    """带勾的复选框：指示器由样式表画成实心块，这里补一个白色勾。"""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        rect = self.style().subElementRect(QStyle.SE_CheckBoxIndicator, option, self)
        if rect.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor("#fffdfa"), 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        painter.drawLine(
            QPointF(x + w * 0.26, y + h * 0.52),
            QPointF(x + w * 0.44, y + h * 0.70),
        )
        painter.drawLine(
            QPointF(x + w * 0.44, y + h * 0.70),
            QPointF(x + w * 0.76, y + h * 0.32),
        )


def rounded_pixmap(source: QPixmap, width: int, height: int, radius: float) -> QPixmap:
    scaled = source.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (scaled.width() - width) // 2)
    y = max(0, (scaled.height() - height) // 2)
    cropped = scaled.copy(x, y, width, height)
    result = QPixmap(width, height)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, width, height), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    return result


def format_time(ms: int) -> str:
    moment = datetime.fromtimestamp(ms / 1000)
    days = (datetime.now().date() - moment.date()).days
    if days == 0:
        return moment.strftime("今天 %H:%M:%S")
    if days == 1:
        return moment.strftime("昨天 %H:%M:%S")
    return moment.strftime("%m-%d %H:%M:%S")


class EventRow(QFrame):
    clicked = pyqtSignal(object)

    def __init__(self, event: dict, thumb_path: Path | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("eventRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedHeight(64)
        self._event = event

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 8, 10, 8)
        lay.setSpacing(12)

        thumb = qlabel("", "eventThumb")
        thumb.setFixedSize(78, 46)
        thumb.setAlignment(Qt.AlignCenter)
        if thumb_path and thumb_path.is_file():
            pixmap = QPixmap(str(thumb_path))
            if not pixmap.isNull():
                thumb.setPixmap(rounded_pixmap(pixmap, 78, 46, 8))
        if thumb.pixmap() is None or thumb.pixmap().isNull():
            thumb.setText("无截图")
        lay.addWidget(thumb)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(2)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        time_label = qlabel(format_time(event["started_ms"]), "eventTime")
        duration = qlabel(f"{event['duration_ms'] / 1000:.1f}s", "eventDur")
        top.addWidget(time_label)
        top.addStretch(1)
        top.addWidget(duration)

        sub = qlabel(f"峰值 {event['peak_ratio']:.1f}%", "eventSub")
        body.addLayout(top)
        body.addWidget(sub)
        lay.addLayout(body, 1)

        if event.get("snapshot"):
            self.setToolTip("点击打开这次变化的截图")
        else:
            self.setToolTip("这次记录没有保存画面")

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit(self._event)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit(self._event)
            event.accept()
            return
        super().keyPressEvent(event)


class Toast(QLabel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAlignment(Qt.AlignCenter)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str) -> None:
        self.setText(text)
        self.adjustSize()
        self.show()
        self.raise_()
        self._timer.start(2600)
