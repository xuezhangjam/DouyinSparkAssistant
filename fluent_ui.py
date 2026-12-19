"""Fluent-style Qt components with no Windows API dependencies."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPalette, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QStyle,
    QStyledItemDelegate, QVBoxLayout,
)

ASSETS = Path(__file__).resolve().parent / "fluent_assets"
LIGHT = dict(canvas="#f6f8fb", side="#edf2f8", panel="#ffffff", text="#17202b", muted="#586779",
             line="#dce2e9", accent="#0067c0", over="#005cae", on="#ffffff", selected="#dceafa",
             hover="#e9f0f7", disabled="#8793a0", off="#e6eaf0", positive="#087b4a",
             chip="#e1f5ea", danger="#ba3136", track="#747f8c", log="#fbfcfe")
DARK = dict(canvas="#1f2227", side="#191d23", panel="#292e35", text="#f3f5f8", muted="#b3bfcc",
            line="#3e464f", accent="#76c3ff", over="#a5d6ff", on="#102233", selected="#253e57",
            hover="#333e4a", disabled="#93a0ad", off="#394149", positive="#7ed7a9",
            chip="#183e33", danger="#ff9999", track="#aab5c2", log="#23282f")
colors = LIGHT.copy()


def apply_theme(app, mode="system"):
    dark = mode == "dark" or (mode == "system" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark)
    colors.update(DARK if dark else LIGHT)
    app.setStyle("Fusion")
    palette = app.palette()
    for role, tone in (("Window", "canvas"), ("WindowText", "text"), ("Text", "text"),
                       ("Base", "panel"), ("Button", "panel"), ("ButtonText", "text"),
                       ("Highlight", "accent"), ("HighlightedText", "on"), ("PlaceholderText", "muted")):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(colors[tone]))
    app.setPalette(palette)
    font = QFont()
    font.setFamilies(["Segoe UI", "Microsoft YaHei UI", "Noto Sans CJK SC"])
    font.setPixelSize(14)
    app.setFont(font)
    sheet = """
    QWidget { color: @text; }
    QMainWindow, QDialog, QMessageBox { background: @canvas; }
    QFrame#sidebar { background: @side; }
    QFrame#panel { background: @panel; border: 1px solid @line; border-radius: 9px; }
    QLabel { background: transparent; }
    QLabel#brand { font-size: 20px; font-weight: 600; }
    QLabel#title { font-size: 25px; font-weight: 600; }
    QLabel#section { font-size: 15px; font-weight: 600; }
    QLabel#muted { font-size: 13px; color: @muted; }
    QLabel#status[problem="true"] { color: @danger; background: @off; }
    QLabel#status { font-size: 12px; padding: 4px 10px; border-radius: 10px; background: @chip; color: @positive; }
    QLabel#badge { font-size: 12px; padding: 4px 9px; border-radius: 6px; background: @selected; color: @accent; }
    QPushButton { background: @panel; border: 1px solid @line; border-radius: 5px; padding: 6px 12px; min-height: 18px; }
    QPushButton:hover, QComboBox:hover { background: @hover; }
    QPushButton:pressed { background: @selected; }
    QPushButton#flat, QPushButton#danger { text-align: left; background: transparent; border: 1px solid transparent; padding: 6px 7px; }
    QPushButton#flat:hover, QPushButton#danger:hover { background: @hover; }
    QPushButton#danger { color: @danger; }
    QPushButton#primary { background: @accent; border-color: @accent; color: @on; font-weight: 600; }
    QPushButton#primary:hover { background: @over; border-color: @over; }
    QPushButton:focus, QComboBox:focus, QTimeEdit:focus { border-color: @accent; }
    QPushButton:disabled, QPushButton#danger:disabled, QPushButton#flat:disabled { color: @disabled; }
    QPushButton#primary:disabled { background: @off; color: @muted; border-color: @off; }
    QLineEdit, QComboBox, QPlainTextEdit, QTimeEdit {
        background: @panel; border: 1px solid @line; border-bottom-color: @track;
        border-radius: 5px; padding: 6px 9px; selection-background-color: @accent; selection-color: @on;
    }
    QLineEdit:focus, QPlainTextEdit:focus { border-bottom: 2px solid @accent; padding-bottom: 5px; }
    QComboBox::drop-down { border: 0; width: 28px; }
    QComboBox::down-arrow { image: url("@arrow"); width: 16px; height: 16px; }
    QMenu, QComboBox QAbstractItemView { background: @panel; color: @text; border: 1px solid @line; padding: 4px; }
    QMenu::item { padding: 7px 22px; border-radius: 4px; }
    QMenu::item:selected, QComboBox QAbstractItemView::item:selected { background: @selected; color: @text; }
    QListWidget { border: none; background: transparent; outline: none; }
    QPlainTextEdit#logs { border: 1px solid @line; background: @log; color: @muted; font-size: 13px; }
    QProgressBar { border: none; background: @off; height: 4px; border-radius: 2px; }
    QProgressBar::chunk { background: @accent; border-radius: 2px; }
    QCheckBox { spacing: 7px; background: transparent; }
    QCheckBox:disabled { color: @disabled; }
    QSplitter::handle { background: @line; width: 1px; }
    QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
    QScrollBar::handle:vertical { background: @track; border-radius: 3px; min-height: 24px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QToolTip { background: @panel; color: @text; border: 1px solid @line; padding: 4px; }
    """
    for name, hex_color in colors.items():
        sheet = sheet.replace("@" + name, hex_color)
    arrow = ASSETS / ("chevron_dark.svg" if dark else "chevron_down_20_regular.svg")
    app.setStyleSheet(sheet.replace("@arrow", arrow.as_posix()))


@lru_cache(maxsize=96)
def render_icon(name, color, size):
    source = (ASSETS / (name + ".svg")).read_bytes()
    svg = QSvgRenderer(source.replace(b"<svg ", f'<svg fill="{color}" '.encode(), 1))
    pixmap = QPixmap(2 * size, 2 * size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    svg.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


def icon(name, tone="text", size=18):
    if not name.endswith(("_regular", "_filled")):
        name += "_20_regular"
    result = QIcon(render_icon(name, colors[tone], size))
    result.addPixmap(render_icon(name, colors["disabled"], size), QIcon.Mode.Disabled)
    return result


def app_icon():
    pixmap = QPixmap(256, 256)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(20, 0, 225, 255)
    gradient.setColorAt(0, QColor("#18a7e2"))
    gradient.setColorAt(1, QColor("#1251b5"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(6, 6, 244, 244, 58, 58)
    painter.drawPixmap(29, 29, render_icon("fire_24_filled", "#ffffff", 198))
    painter.end()
    return QIcon(pixmap)


def label(text, name=None):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        item.setObjectName(name)
    return item


def button(text, callback, name=None, glyph=None, tip=None):
    item = QPushButton(text)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    if name:
        item.setObjectName(name)
    if glyph:
        tone = {"primary": "on", "danger": "danger"}.get(name, "text")
        item.setIcon(icon(glyph, tone))
        item.setIconSize(QSize(18, 18))
    if tip:
        item.setToolTip(tip)
        item.setAccessibleName(tip)
    item.clicked.connect(callback)
    return item


def panel(layout, stretch=0):
    card = QFrame()
    card.setObjectName("panel")
    body = QVBoxLayout(card)
    body.setContentsMargins(16, 12, 16, 14)
    body.setSpacing(10)
    layout.addWidget(card, stretch)
    return body


def section(layout, title, glyph):
    row = QHBoxLayout()
    mark = QLabel()
    mark.setPixmap(icon(glyph, "accent", 20).pixmap(20, 20))
    row.addWidget(mark)
    row.addWidget(label(title, "section"))
    layout.addLayout(row)
    return row


def draw_switch(painter, x, y, active, enabled=True):
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if not enabled:
        painter.setOpacity(.55)
    fill = QColor(colors["accent"] if active else colors["track"])
    painter.setPen(QPen(fill, 1))
    painter.setBrush(fill if active else Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(x + .5, y + .5, 39, 19), 9.5, 9.5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors["on"]) if active else fill)
    painter.drawEllipse(QRectF(x + (24 if active else 4), y + 4, 12, 12))
    painter.restore()


class Switch(QCheckBox):
    """Keyboard- and screen-reader-accessible switch for the selected customer."""
    def __init__(self):
        super().__init__()
        self.setAccessibleName("启用当前客户")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(104, 32)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QColor(colors["text"] if self.isEnabled() else colors["muted"]))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, "已启用" if self.isChecked() else "已暂停")
        draw_switch(painter, 60, 6, self.isChecked(), self.isEnabled())
        if self.hasFocus():
            painter.setPen(QColor(colors["accent"]))
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 4, 4)


class ClientDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(180, 66)

    def paint(self, p, option, index):
        alias, subtitle, active = index.data(Qt.ItemDataRole.UserRole + 1)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect.adjusted(0, 2, -2, -2)
        selected = option.state & QStyle.StateFlag.State_Selected
        p.setPen(Qt.PenStyle.NoPen)
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            p.setBrush(QColor(colors["selected" if selected else "hover"]))
            p.drawRoundedRect(r, 6, 6)
        if selected:
            p.setBrush(QColor(colors["accent"]))
            p.drawRoundedRect(r.x(), r.y() + 18, 3, 26, 2, 2)
        x, y = r.left() + 13, r.top() + 13
        tones = (("#d0e7ff", "#105895"), ("#ffe4ce", "#9a4815"), ("#dedcff", "#574ba3"), ("#d0efe8", "#126456"))
        bg, fg = tones[index.row() % len(tones)]
        p.setBrush(QColor(bg))
        p.drawEllipse(x, y, 36, 36)
        p.setBrush(QColor(colors["positive" if active else "track"]))
        p.setPen(QPen(QColor(colors["selected" if selected else "side"]), 2))
        p.drawEllipse(x + 26, y + 26, 11, 11)
        font = QFont(option.font)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(fg))
        p.drawText(QRect(x, y, 36, 36), Qt.AlignmentFlag.AlignCenter, alias[:1].upper())
        x += 47
        width = max(0, r.right() - x - 7)
        p.setPen(QColor(colors["text"]))
        p.drawText(QRect(x, y - 3, width, 22), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(alias, Qt.TextElideMode.ElideRight, width))
        font.setWeight(QFont.Weight.Normal)
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor(colors["muted"]))
        p.drawText(QRect(x, y + 19, width, 20), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(subtitle, Qt.TextElideMode.ElideRight, width))
        p.restore()


class FriendDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(180, 44)

    def paint(self, p, option, index):
        p.save()
        r = option.rect
        active = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        if option.state & QStyle.StateFlag.State_MouseOver:
            p.fillRect(r, QColor(colors["hover"]))
        if index.row():
            p.setPen(QColor(colors["line"]))
            p.drawLine(r.topLeft(), r.topRight())
        p.setPen(QColor(colors["text" if active else "muted"]))
        name = p.fontMetrics().elidedText(index.data(), Qt.TextElideMode.ElideRight, max(0, r.width() - 135))
        p.drawText(r.adjusted(8, 0, -125, 0), Qt.AlignmentFlag.AlignVCenter, name)
        p.setPen(QColor(colors["accent" if active else "muted"]))
        p.drawText(r.adjusted(0, 0, -61, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   "已启用" if active else "已暂停")
        draw_switch(p, r.right() - 48, r.top() + 12, active, bool(option.state & QStyle.StateFlag.State_Enabled))
        if option.state & QStyle.StateFlag.State_HasFocus and option.state & QStyle.StateFlag.State_KeyboardFocusChange:
            p.setPen(QColor(colors["accent"]))
            p.drawRect(r.adjusted(0, 0, -1, -1))
        p.restore()

    def editorEvent(self, event, model, option, index):
        if not option.state & QStyle.StateFlag.State_Enabled:
            return False
        if event.type() == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton or not option.rect.contains(event.position().toPoint()):
                return False
        elif event.type() == QEvent.Type.KeyPress:
            if event.key() not in (Qt.Key.Key_Space, Qt.Key.Key_Select) or event.isAutoRepeat():
                return False
        else:
            return False
        active = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        state = Qt.CheckState.Unchecked if active else Qt.CheckState.Checked
        return model.setData(index, state.value, Qt.ItemDataRole.CheckStateRole)
