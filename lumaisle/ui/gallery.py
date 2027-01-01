"""主题试衣间：预览不写盘，只有显式应用才保存。"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .theme import G, PALETTES, THEME_NAMES, UI, W, contrasting_ink, icon_font, theme, ui_font
from .widgets import Hoverable, Label, PillButton, ScrollArea, hbox, painter, vbox

Qt = QtCore.Qt


class ThemeSample(Hoverable):
    """使用真实色板绘制缩略预览，不复制屏幕内容。"""
    def __init__(self, key, name):
        super().__init__()
        self.key = key
        self.name = name
        self.selected = False
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setFixedHeight(112)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(3, 3, -3, -3)
        radius = UI.INSET
        pal = PALETTES.get(self.key, PALETTES['harbor'])
        accent = QtGui.QColor(pal['on'])
        surface = QtGui.QColor(*pal['tint'][:3])
        end = QtGui.QColor(*pal.get('tint2', pal['tint'])[:3])
        grad = QtGui.QLinearGradient(r.topLeft(), r.bottomRight())
        grad.setColorAt(0, surface)
        grad.setColorAt(1, end)
        if self.key == 'auto':
            grad.setColorAt(0.49, surface)
            grad.setColorAt(0.51, QtGui.QColor('#e6edfa'))
            grad.setColorAt(1, QtGui.QColor('#fbfcff'))
        p.translate(r.center())
        p.scale(self.press_scale(), self.press_scale())
        p.translate(-r.center())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.text(0.06 + 0.05 * self._hover.x))
        p.drawRoundedRect(r, radius, radius)
        band = r.adjusted(4, 4, -4, -31)
        p.setBrush(grad)
        p.drawRoundedRect(band, radius - 3, radius - 3)
        # 每张预览用同一片剪影呈现该主题的天空、海面、远光和强调色。
        p.save()
        coast = QtGui.QPainterPath()
        coast.addRoundedRect(band, radius - 3, radius - 3)
        p.setClipPath(coast)
        p.translate(band.x(), band.y())
        w, h = band.width(), band.height()
        sun = QtGui.QColor(pal['glow'])
        halo = QtGui.QRadialGradient(0.82 * w, h * 0.32, w * 0.49)
        sun.setAlpha(155)
        halo.setColorAt(0, sun)
        sun.setAlpha(0)
        halo.setColorAt(1, sun)
        p.fillRect(QtCore.QRectF(0, 0, w, h), halo)
        sun = QtGui.QColor(accent)
        sun.setAlpha(209)
        p.setBrush(sun)
        p.drawEllipse(QtCore.QPointF(0.82 * w, h * 0.32), 6, 6)
        for j, level in enumerate((0.58, 0.79)):
            path = QtGui.QPainterPath(QtCore.QPointF(0, h * level))
            path.cubicTo(w * 0.22, h * (level - 0.56), w * 0.43, h * (level + 0.58), w, h * (level - 0.14))
            path.lineTo(w, h)
            path.lineTo(0, h)
            path.closeSubpath()
            sun.setAlpha(41 + 23 * j)
            p.fillPath(path, sun)
        p.restore()
        x, y = band.center().toTuple()
        # 光屿胶囊、双眼与主题强调色，避免把主题名当作预览。
        capsule = QtCore.QRectF(x - 35, y - 12, 70, 24)
        p.setBrush(QtGui.QColor(*pal['tint2'][:3], 220))
        p.setPen(QtGui.QPen(QtGui.QColor(*pal['text'][:3], 42), 1))
        p.drawRoundedRect(capsule, 12, 12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(*pal['text'][:3]))
        for dx in (-24, -16):
            p.drawRoundedRect(QtCore.QRectF(x + dx, y - 4, 4, 8), 2, 2)
        p.setBrush(accent)
        for j, h in enumerate((5, 11, 15, 8)):
            p.drawRoundedRect(QtCore.QRectF(x + 6 + 5 * j, y - h / 2, 3, h), 1.5, 1.5)
        text = r.adjusted(10, r.height() - 29, -28 if self.selected else -8, -2)
        p.setFont(ui_font(12, W.DemiBold if self.selected else W.Medium))
        p.setPen(theme.text())
        p.drawText(text, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, int(text.width())))
        if self.selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.accent)
            check = QtCore.QRectF(r.right() - 25, r.bottom() - 24, 17, 17)
            p.drawEllipse(check)
            p.setFont(icon_font(10))
            p.setPen(contrasting_ink(theme.accent))
            p.drawText(check, Qt.AlignmentFlag.AlignCenter, G.CHECK)
        p.setBrush(Qt.BrushStyle.NoBrush)
        border = theme.stroke(True) if self.selected and self.hasFocus() else (
            theme.accent_text() if self.selected else theme.stroke())
        p.setPen(QtGui.QPen(border, 1.2 if self.selected and self.hasFocus() else 1.6 if self.selected else 1))
        p.drawRoundedRect(r, radius, radius)


class ThemeGallery(QtWidgets.QWidget):
    finished = QtCore.Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.choice = 'auto'
        self.samples = {}
        self._columns = 0
        self.scroll = ScrollArea()
        self.grid = QtWidgets.QGridLayout(self.scroll.inner)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        for key, name in THEME_NAMES:
            tile = ThemeSample(key, name)
            tile.clicked.connect(lambda k=key: self.preview(k))
            self.samples[key] = tile
        self.cancel = PillButton('取消')
        self.apply = PillButton('应用主题', G.CHECK, primary=True)
        self.cancel.clicked.connect(lambda: self.finished.emit(False))
        self.apply.clicked.connect(lambda: self.finished.emit(True))
        self.caption = Label('', UI.CAPTION, level=2)
        self.setLayout(vbox(hbox(Label('主题预览', 17, W.DemiBold), None, self.cancel, self.apply),
                            self.caption, (self.scroll, 1), spacing=UI.GAP, margins=(4, 4, 4, 4)))
        self._arrange(3)

    def _arrange(self, count):
        if count == self._columns:
            return
        self._columns = count
        for i, tile in enumerate(self.samples.values()):
            tile.setFixedHeight(100 if count == 2 else 112)
            self.grid.addWidget(tile, i // count, i % count)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange(2 if self.width() < UI.NARROW else 3)

    def preview(self, key):
        self.choice = key if key in self.samples else 'auto'
        theme.set_mode(self.choice)
        self.caption.setText(f'预览中 · {dict(THEME_NAMES)[self.choice]}　按 Esc 取消')
        for name, tile in self.samples.items():
            tile.selected = name == self.choice
            tile.setAccessibleDescription('当前预览' if tile.selected else '')
            tile.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.finished.emit(False)
            return
        moves = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1,
                 Qt.Key.Key_Up: -self._columns, Qt.Key.Key_Down: self._columns}
        if event.key() in moves:
            keys = list(self.samples)
            index = keys.index(self.choice) + moves[event.key()]
            if 0 <= index < len(keys):
                self.preview(keys[index])
                self.samples[self.choice].setFocus(Qt.FocusReason.ShortcutFocusReason)
            return
        super().keyPressEvent(event)
