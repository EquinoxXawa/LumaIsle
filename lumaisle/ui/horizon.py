"""光屿的海岬：原生矢量场景，按主题、尺寸、像素密度缓存静态层。"""
from __future__ import annotations

import math
from PySide6 import QtCore, QtGui, QtWidgets

from .theme import W, icon_font, theme, ui_font
from .widgets import Label, hbox, painter

Qt = QtCore.Qt
Point, Rect = QtCore.QPointF, QtCore.QRectF


def ink(color, alpha):
    value = QtGui.QColor(color)
    value.setAlpha(alpha)
    return value


class Heading(QtWidgets.QWidget):
    """共用的页名、摘要和右侧操作区。"""
    def __init__(self, title, hint='', *actions):
        super().__init__()
        self.title = Label(title, 16, W.DemiBold)
        self.title.setMinimumWidth(self.title.sizeHint().width())
        self.hint = Label(hint, 11, level=2)
        self.setLayout(hbox(self.title, (self.hint, 1), *actions, spacing=10, margins=(6, 0, 2, 0)))
        self.setFixedHeight(36)


class Cape(QtWidgets.QWidget):
    """海天背景保留左侧排字区；远景随主题换色，不需要照片或外部素材。"""
    def __init__(self, height=124):
        super().__init__()
        self.setFixedHeight(height)
        self.conditions=''
        self._sky=QtCore.QTimer(self,interval=50,timeout=self.update)
        self._key = None
        theme.changed.connect(self.update)

    def showEvent(self,event):
        from .anim import Motion
        if not Motion.reduced:self._sky.start()

    def hideEvent(self,event):self._sky.stop()

    def paintEvent(self, event):
        import time
        from .anim import Motion
        from .atmosphere import weather_layer
        from ..core.config import cfg
        key = (self.size(), self.devicePixelRatioF(), theme.pal_name,theme.accent.name())
        if key != self._key:
            self._key = key
            self._art = QtGui.QPixmap(self.size() * key[1])
            self._art.setDevicePixelRatio(key[1])
            self._art.fill(Qt.GlobalColor.transparent)
            p = painter(self._art)
            self.draw_coast(p)
            p.end()
        p = painter(self)
        p.drawPixmap(0, 0, self._art)
        fx=getattr(getattr(self.window(),'compact',None),'fx',None)
        if not Motion.reduced and cfg.get('hub.environment',True) and cfg.get('effects.weather',True) and cfg.get('effects.enabled',True) and cfg.get('effects.level',2)>0 and (fx is None or fx.level>0):
            interval=125 if fx is not None and fx.saving() else 50
            if self._sky.interval()!=interval:self._sky.setInterval(interval)
            if self.isVisible() and not self._sky.isActive():self._sky.start()
            mask=QtGui.QPainterPath();r=Rect(self.rect());mask.addRoundedRect(r,19,19);p.setClipPath(mask)
            weather_layer(p,r,self.conditions or ('01n' if time.localtime().tm_hour not in range(6,19) else '01d'),time.monotonic())
        else:self._sky.stop()

    def draw_coast(self, p):
        w, h = self.width(), self.height()
        r = Rect(0, 0, w, h)
        clip = QtGui.QPainterPath()
        clip.addRoundedRect(r, 19, 19)
        p.setClipPath(clip)
        glow = QtGui.QColor(theme.pal['glow'])
        deep = QtGui.QColor(*theme.pal['tint2'][:3])
        sky = QtGui.QLinearGradient(0, 0, w, h * .55)
        sky.setColorAt(0, theme.card(1.25))
        sky.setColorAt(.65, ink(glow, 102))
        sky.setColorAt(1, ink(theme.accent, 100 if theme.dark else 55))
        p.fillRect(r, sky)
        p.setPen(Qt.PenStyle.NoPen)
        # 右锚点保持灯塔比例，空间不足时裁去左侧远山。
        p.save()
        s = min(h / 124, w / 410)
        p.translate(w, h)
        p.scale(s, s)
        p.translate(-360, -124)
        light = QtGui.QColor('#FFF2C1' if theme.dark else '#FFFBED')
        sun = Point(213, 43)
        haze = QtGui.QRadialGradient(sun, 108)
        haze.setColorAt(0, ink(light, 144))
        haze.setColorAt(.32, ink(light, 45))
        haze.setColorAt(1, ink(light, 0))
        p.setBrush(haze)
        p.drawEllipse(sun, 108, 108)
        p.setBrush(light)
        p.drawEllipse(sun, 21, 21)
        def poly(color, *coords):
            p.setBrush(color)
            p.drawPolygon(QtGui.QPolygonF([Point(x, y) for x, y in coords]))
        for x, y in [(53, 34), (145, 19), (169, 38), (332, 42), (85, 12), (314, 15), (231, 12)]:
            p.setBrush(ink(light, 185))
            p.drawEllipse(Point(x, y), 1.1, 1.1)
        rock = deep if theme.dark else theme.accent
        poly(ink(rock, 78), (-30, 88), (76, 65), (94, 68), (132, 51), (142, 52), (187, 70),
             (201, 68), (246, 79), (314, 56), (362, 44), (362, 94))
        poly(ink(rock, 100), (-16, 91), (92, 78), (115, 73), (146, 77), (165, 73), (221, 86), (360, 74), (362, 100))
        sea = QtGui.QLinearGradient(0, 83, 0, 124)
        sea.setColorAt(0, ink(theme.accent, 90))
        sea.setColorAt(1, ink(rock, 150))
        p.fillRect(Rect(-w/s, 83, w/s + 362, 43), sea)
        for j in range(12):
            length = 30 - j * 1.7
            p.fillRect(Rect(213 - length / 2 + 6 * math.sin(4 * j), 84 + 2.8*j, length, 1.3), ink(light, 197 - 13*j))
        for j in range(27):
            p.fillRect(Rect((j * 79) % 352, 85 + (j * 13) % 40, 6 + j % 11, .8), ink(light, 53))
        # 灯室、栏杆、斜射的光束和礁石。
        poly(ink(light, 48), (288, 39), (165, 18), (160, 43), (288, 43))
        poly(ink(rock, 234), (221, 113), (239, 96), (260, 92), (275, 80), (303, 79), (340, 64), (362, 67), (362, 126), (250, 126))
        poly(ink(rock, 162), (306, 125), (327, 97), (362, 86), (362, 126))
        poly(light, (286, 46), (296, 46), (302, 82), (280, 82))
        poly(ink(rock, 102), (292, 46), (296, 46), (302, 82), (293, 82))
        poly(rock, (284, 57), (298, 57), (299, 63), (283, 63))
        p.fillRect(Rect(288, 73, 5, 9), rock)
        p.fillRect(Rect(284, 35, 14, 11), rock)
        p.fillRect(Rect(286, 37, 10, 7), light)
        p.fillRect(Rect(281, 45, 20, 2), rock)
        p.fillRect(Rect(290, 23, 1.5, 7), rock)
        poly(rock, (281, 35), (291, 28), (301, 35))
        for x,y,scale in [(246, 33, 1), (260, 24, .7), (232, 23, .52)]:
            p.setPen(QtGui.QPen(ink(rock, 165), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            wing = QtGui.QPainterPath(Point(x-6*scale, y-2*scale))
            wing.quadTo(x-2*scale, y-3*scale, x, y+scale)
            wing.quadTo(x+2*scale, y-3*scale, x+6*scale, y-4*scale)
            p.drawPath(wing)
        p.restore()
        shade = QtGui.QLinearGradient(0, 0, w, 0)
        shade.setColorAt(0, ink(deep, 238 if theme.dark else 199))
        shade.setColorAt(.35, ink(deep, 190 if theme.dark else 155))
        shade.setColorAt(.7, ink(deep, 0))
        p.fillRect(r, shade)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QtGui.QPen(theme.stroke(), 1))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 19, 19)


class _EntryPainter(QtWidgets.QStyledItemDelegate):
    """仅绘制可见行；条目数量增加时不新增子控件和动画定时器。"""
    def sizeHint(self, option, index):
        return QtCore.QSize(140, 57)

    def paint(self, p, option, index):
        state = QtWidgets.QStyle.StateFlag
        current = bool(option.state & state.State_Selected)
        hover = bool(option.state & state.State_MouseOver)
        glyph, title, detail, note, tone, thumb = self.parent().items[index.row()]
        p.save()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        r = Rect(option.rect).adjusted(1, 2, -2, -2)
        p.setPen(QtGui.QPen(theme.accent_text(), 1) if option.state & state.State_HasFocus else Qt.PenStyle.NoPen)
        p.setBrush(ink(theme.accent, 39) if current else theme.hover() if hover else theme.text(.04))
        p.drawRoundedRect(r, 12, 12)
        accent = theme.status(tone) if tone else theme.accent_text()
        block = Rect(r.x()+10, r.y()+10, 33, 33)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink(accent, 32))
        p.drawRoundedRect(block, 10, 10)
        if thumb is not None and not thumb.isNull():
            out = QtCore.QSizeF(thumb.size()).scaled(block.size(), Qt.AspectRatioMode.KeepAspectRatio)
            pic = Rect(Point(), out)
            pic.moveCenter(block.center())
            p.drawImage(pic, thumb)
        else:
            p.setFont(icon_font(16))
            p.setPen(accent)
            p.drawText(block, Qt.AlignmentFlag.AlignCenter, glyph)
        p.setFont(ui_font(11, W.Medium, num=True))
        nw = min(r.width()*.34, p.fontMetrics().horizontalAdvance(note)+6)
        p.setPen(accent if tone else theme.text2())
        p.drawText(Rect(r.right()-nw-12, r.top()+7, nw, 19), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(note, Qt.TextElideMode.ElideRight, int(nw)))
        for line, y, size, color, width in [(title, 6, 13, theme.text(), r.width()-70-nw),
                                             (detail, 26, 11, theme.text2(), r.width()-66)]:
            p.setFont(ui_font(size, W.DemiBold if size == 13 else W.Normal))
            p.setPen(color)
            p.drawText(Rect(r.left()+54, r.top()+y, width, 20), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(' '.join(line.split()), Qt.TextElideMode.ElideRight, int(width)))
        p.restore()


class Stream(QtWidgets.QListWidget):
    """按业务 ID 保持焦点和滚动位置；供消息、任务、暂存与设备使用。"""
    def __init__(self, name):
        super().__init__()
        self.setAccessibleName(name)
        self.items = []
        self.keys = []
        self.setItemDelegate(_EntryPainter(self))
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        theme.changed.connect(self._colors)
        self._colors()

    def _colors(self):
        self.setStyleSheet('QListWidget{background:transparent; border:none;outline:0}'
                           'QScrollBar:vertical{background:transparent;width:6px}'
                           f'QScrollBar::handle:vertical{{background:{theme.qss_color(theme.text(.28))};border-radius:3px;min-height:26px}}'
                           'QScrollBar::add-line,QScrollBar::sub-line{height:0}'
                           'QScrollBar::add-page,QScrollBar::sub-page{background:transparent}')
        self.viewport().update()

    def populate(self, rows, *, reset=False):
        keys = [row[0] for row in rows]
        values = [row[1:] for row in rows]
        if not reset and self.keys == keys:
            # 实时读数只需更新内容，不销毁整列或打断滚轮、键盘选择。
            for j, value in enumerate(values):
                if value != self.items[j]:
                    _, title, detail, note, _, _ = value
                    self.items[j] = value
                    item = self.item(j)
                    item.setText(title)
                    item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, f'{note} {detail}')
                    self.viewport().update(self.visualItemRect(item))
            return
        y = self.verticalScrollBar().value()
        old = self.keys[self.currentRow()] if 0 <= self.currentRow() < len(self.keys) else None
        with QtCore.QSignalBlocker(self):
            self.clear()
            self.keys, self.items = keys, values
            for _, title, detail, note, _, _ in values:
                item = QtWidgets.QListWidgetItem(title, self)
                item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, f'{note} {detail}')
            self.setCurrentRow(keys.index(old) if not reset and old in keys else 0)
            self.doItemsLayout()
            self.verticalScrollBar().setValue(0 if reset else y)
