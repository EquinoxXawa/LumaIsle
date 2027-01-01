# -*- coding: utf-8 -*-
"""通用控件：全部自绘、跟随主题；背景透明，直接落在毛玻璃上。"""
from __future__ import annotations

import math
import time

from PySide6 import QtCore, QtGui, QtWidgets

from .anim import Motion, Spring, clamp, smooth
from .interaction_state import FrameHandle
from .fluid_controls import glaze,lens
from .lyric_flow import pool
from .animated_numbers import Digits
from .theme import G, UI, W, contrasting_ink, icon_font, theme, ui_font

Qt = QtCore.Qt
AA = QtGui.QPainter.RenderHint.Antialiasing


def painter(w: QtWidgets.QWidget) -> QtGui.QPainter:
    p = QtGui.QPainter(w)
    p.setRenderHint(AA)
    p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    return p


def paint_glass(p: QtGui.QPainter, r: QtCore.QRectF, rad: float = UI.CARD_RADIUS, alpha: float = 1.0,
                accent: QtGui.QColor | None = None, hover: float = 0.0, selected: bool = False):
    """单层雾面玻璃：以轻染色与一条渐变边缘分层，避免多层白色高光叠加。"""
    r = QtCore.QRectF(r).adjusted(0.5, 0.5, -0.5, -0.5)
    path = QtGui.QPainterPath()
    path.addRoundedRect(r, rad, rad)
    p.save()
    p.setOpacity(p.opacity() * clamp(alpha, 0, 1))
    if selected:
        p.fillPath(path, theme.active_pill())
    else:
        base, tone, sheen, _ = theme.glass_colors()
        # 功能卡片以信息为主，背景只保留轻微的色差；不再给每一层做强反光。
        base.setAlpha(75 if theme.dark else 126)
        p.fillPath(path, base)
        tint = QtGui.QColor(accent or tone)
        tint.setAlpha(25 if accent is not None else 10)
        sheen.setAlpha(16 if theme.dark else 44)
        g = QtGui.QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0.0, tint if accent is not None else sheen)
        g.setColorAt(1.0, theme.text(0.025))
        p.fillPath(path, g)
        if hover > 0:
            p.fillPath(path, theme.text(0.08 * hover))
    border = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
    border.setColorAt(0, theme.text(0.18 + 0.08 * hover))
    border.setColorAt(1, theme.text(0.075))
    p.strokePath(path, QtGui.QPen(QtGui.QBrush(border), 1))
    p.restore()


class PopupMotion(QtCore.QObject):
    """顶层浮窗只在显示时轻微淡入；关闭立即释放输入，不延长菜单锁。"""

    def __init__(self, window):
        super().__init__(window)
        self.fade = QtCore.QPropertyAnimation(window, b"windowOpacity", self)
        self.fade.setDuration(Motion.POPUP_MS)
        self.fade.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self.fade.setStartValue(0.76)
        self.fade.setEndValue(1.0)
        window.installEventFilter(self)

    def eventFilter(self, window, event):
        if event.type() == QtCore.QEvent.Type.Show and not Motion.reduced:
            self.fade.stop()
            self.fade.start()
        elif event.type() == QtCore.QEvent.Type.Hide:
            self.fade.stop()
            window.setWindowOpacity(1.0)
        return False


def animate_popup(window):
    if QtGui.QGuiApplication.platformName() == "windows" and not hasattr(window, "_popup_motion"):
        window._popup_motion = PopupMotion(window)


class Themed:
    """混入：主题切换时自动重绘。"""
    def _hook_theme(self):
        theme.changed.connect(self._on_theme)

    def _on_theme(self):
        try:
            self.update()
        except RuntimeError:
            pass


class _FocusRing(QtWidgets.QWidget):
    """自绘控件的键盘焦点，作为前景绘制，不参与布局和鼠标命中。"""
    def paintEvent(self, event):
        p = painter(self)
        p.setPen(QtGui.QPen(theme.accent_text(), 2))
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = min(UI.FIELD_RADIUS, r.height() / 2)
        p.drawRoundedRect(r, radius, radius)


class Focusable(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._focus_ring = None

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                              Qt.FocusReason.ShortcutFocusReason):
            if self._focus_ring is None:
                self._focus_ring = _FocusRing(self)
                self._focus_ring.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self._focus_ring.setGeometry(self.rect())
            self._focus_ring.raise_()
            self._focus_ring.show()
            parent = self.parentWidget()
            while parent:
                if (isinstance(parent, QtWidgets.QScrollArea) and parent.widget() is not None
                        and parent.widget().isAncestorOf(self)):
                    parent.ensureWidgetVisible(self, 6, 6)
                parent = parent.parentWidget()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._focus_ring is not None:
            self._focus_ring.setGeometry(self.rect())

    def focusOutEvent(self, event):
        if self._focus_ring is not None:
            self._focus_ring.hide()
        super().focusOutEvent(event)


class ToggleSwitch(QtWidgets.QAbstractButton):
    """用拇指位置与勾号同时表达开关状态；保留 Qt 的键盘和无障碍语义。"""
    def __init__(self, name):
        super().__init__()
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setCheckable(True)
        self.setFixedSize(46, 28)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._value = 0.0
        self._slide = QtCore.QVariantAnimation(self, duration=155)
        self._slide.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._slide.valueChanged.connect(self._paint_value)
        self.toggled.connect(self._changed)
        theme.changed.connect(self.update)

    def _paint_value(self, value):
        self._value = float(value)
        self.update()

    def _changed(self, on):
        self._slide.stop()
        if not self.isVisible() or Motion.reduced:
            self._paint_value(on)
        else:
            self._slide.setStartValue(self._value)
            self._slide.setEndValue(float(on))
            self._slide.start()

    def hideEvent(self, event):
        self._slide.stop()
        self._paint_value(self.isChecked())
        super().hideEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            if not event.isAutoRepeat():
                self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = painter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.text(0.21 if self.underMouse() else 0.16))
        track = QtCore.QRectF(3, 3, 40, 22)
        p.drawRoundedRect(track, 11, 11)
        p.setOpacity(self._value)
        p.setBrush(theme.accent)
        p.drawRoundedRect(track, 11, 11)
        p.setPen(theme.on_fg())
        p.setFont(icon_font(10))
        p.drawText(QtCore.QRectF(6, 3, 14, 22), Qt.AlignmentFlag.AlignCenter, G.CHECK)
        p.setOpacity(1.0)
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 28), 1))
        p.setBrush(QtGui.QColor("#ffffff"))
        tip=QtCore.QPointF(14+18*self._value,14)
        stretch=1.6*math.sin(self._value*math.pi)
        p.drawEllipse(tip,8.5+stretch,8.5-stretch*.32)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QtGui.QPen(theme.accent_text(), 1.5))
            p.drawRoundedRect(QtCore.QRectF(1, 1, 44, 26), 13, 13)


class Hoverable(Focusable, Themed):
    clicked = QtCore.Signal()
    right_clicked = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = Spring(0, *Motion.HOVER, eps=0.01)
        self._press = Spring(0, *Motion.PRESS, eps=0.01)
        self._springs = [self._hover, self._press]
        self._timer = FrameHandle(self)
        self.setMouseTracking(True)
        self.light_point = QtCore.QPointF()
        self._last = time.perf_counter()
        self._hook_theme()

    def _kick(self):
        if not self._timer.isActive():
            self._last = time.perf_counter()
            self._timer.start()

    def _tick(self):
        now = time.perf_counter()
        dt = now - self._last
        self._last = now
        for spring in self._springs:
            spring.step(dt)
        self.update()
        if all(spring.rest for spring in self._springs):
            self._timer.stop()

    def hideEvent(self, e):
        self._timer.stop()
        self._hover.snap(0)
        self._press.snap(0)
        for spring in self._springs[2:]:
            spring.snap(spring.target)
        super().hideEvent(e)

    def mouseMoveEvent(self,e):
        self.light_point=e.position()
        if not Motion.reduced:
            self.update()
        super().mouseMoveEvent(e)

    def enterEvent(self, e):
        self.light_point=e.position()
        self._hover.to(1)
        self._kick()

    def leaveEvent(self, e):
        self._hover.to(0)
        self._press.to(0)
        self._kick()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press.to(1)
            self._kick()
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._press.target and self._press.x < 0.12:
            # 短于一帧的点击也能看见回弹，业务信号仍在释放时直接发送。
            self._press.v = max(self._press.v, 30.0)
        self._press.to(0)
        self._kick()
        if self.rect().contains(e.position().toPoint()):
            if e.button() == Qt.MouseButton.LeftButton:
                self.clicked.emit()
            elif e.button() == Qt.MouseButton.RightButton:
                self.right_clicked.emit()
        e.accept()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self._press.v = 30.0
                self._kick()
                self.clicked.emit()
            return
        super().keyPressEvent(event)

    def press_scale(self) -> float:
        return 1.0 - 0.045 * clamp(self._press.x, 0.0, 1.0)


class IconButton(Hoverable):
    """圆形图标按钮：悬停时出现半透明白底。"""
    def __init__(self, glyph: str, size: int = 32, icon_px: int = 15, tip: str = "", parent=None,
                 filled: bool = False):
        super().__init__(parent)
        self.glyph = glyph
        self.icon_px = icon_px
        self.filled = filled
        self.active = False
        self.color: QtGui.QColor | None = None
        self.setFixedSize(size, size)
        if tip:
            self.setAccessibleName(tip)
            self.setToolTip(tip)

    def set_glyph(self, g: str):
        if g != self.glyph:
            self.glyph = g
            self.update()

    def set_active(self, on: bool):
        if on != self.active:
            self.active = on
            self.update()

    def paintEvent(self, e):
        p = painter(self)
        if not self.isEnabled():
            p.setOpacity(0.42)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        s = self.press_scale()
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        if self.active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.color or theme.fill())
            p.drawEllipse(r)
        elif self.filled or self._hover.x > 0.01:
            bg = QtGui.QColor(theme.card() if self.filled else theme.hover())
            if self.filled:
                bg.setAlphaF(min(1.0, bg.alphaF() + 0.12 * self._hover.x))
            else:
                bg.setAlphaF(bg.alphaF() * self._hover.x)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawEllipse(r)
        p.setFont(icon_font(self.icon_px))
        fg = contrasting_ink(self.color or theme.fill()) if self.active else (self.color or theme.text(0.9))
        p.setPen(fg)
        if self._hover.x and not Motion.reduced:
            p.translate(r.center())
            angle={G.GEAR:34,G.REFRESH:76,G.ADD:90,G.CLOSE:70}.get(self.glyph,0)
            p.rotate(angle*self._hover.x)
            p.scale(1+.07*self._hover.x,1+.07*self._hover.x)
            p.translate(-r.center())
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.glyph)


class PillButton(Hoverable):
    """胶囊按钮：图标 + 文字。"""
    def __init__(self, text: str, glyph: str = "", parent=None, height: int = 30, primary: bool = False):
        super().__init__(parent)
        self.text = text
        self.glyph = glyph
        self.primary = primary
        self._accent = Spring(float(primary), *Motion.SELECT, eps=0.006)
        self._springs.append(self._accent)
        self.setFixedHeight(height)
        self._fit()

    def _fit(self):
        self.setAccessibleName(self.text)
        fm = QtGui.QFontMetrics(ui_font(12.5, W.Medium))
        w = fm.horizontalAdvance(self.text) + 30 + (20 if self.glyph else 0)
        self.setMinimumWidth(min(w, self.maximumWidth()))

    def set_text(self, t: str):
        self.text = t
        self._fit()
        self.update()

    def set_primary(self, on: bool):
        on = bool(on)
        if on != self.primary:
            self.primary = on
            if self.isVisible():
                self._accent.glide(float(on), Motion.SELECT)
                self._kick()
            else:
                self._accent.snap(float(on))
            self.update()

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        s = self.press_scale()
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        if not self.isEnabled():
            p.setOpacity(0.48)
        rad = r.height() / 2
        mix = clamp(self._accent.x, 0.0, 1.0)
        if mix < 1.0:
            paint_glass(p, r, rad, alpha=0.95, hover=self._hover.x)
        if mix > 0:
            p.save()
            p.setOpacity(p.opacity() * mix)
            path = QtGui.QPainterPath()
            path.addRoundedRect(r, rad, rad)
            acc = theme.accent
            g = QtGui.QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0.0, QtGui.QColor(acc).lighter(105))
            g.setColorAt(0.55, acc)
            g.setColorAt(1.0, QtGui.QColor(acc).darker(112))
            p.fillPath(path, QtGui.QBrush(g))
            p.strokePath(path, QtGui.QPen(QtGui.QColor(255, 255, 255, 44), 1.0))
            p.restore()
        if self._hover.x > 0.02 and mix > 0:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(255, 255, 255, int(18 * self._hover.x)))
            p.drawRoundedRect(r, rad, rad)
        if self._hover.x>.01:
            glaze(p,r,rad,self._hover.x,self._press.x,self.light_point if not Motion.reduced else None)
        p.setPen(theme.on_fg(0.98) if mix >= 0.5 else theme.text(0.92))
        x = r.x() + 13
        if self.glyph:
            p.setFont(icon_font(13))
            p.drawText(QtCore.QRectF(x, r.y(), 16, r.height()), Qt.AlignmentFlag.AlignCenter, self.glyph)
            x += 20
        p.setFont(ui_font(12.5, W.Medium))
        tw = r.right() - x - 11
        align = Qt.AlignmentFlag.AlignCenter if getattr(self,'center_text',False) else Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        p.drawText(QtCore.QRectF(x, r.y(), tw, r.height()), align,
                   QtGui.QFontMetrics(p.font()).elidedText(self.text, Qt.TextElideMode.ElideRight, int(tw)))


class Label(QtWidgets.QWidget, Themed):
    """主题文字：level 1/2/3 = 主/次/弱。支持省略号与可选滚动(marquee)。"""
    clicked = QtCore.Signal()

    def __init__(self, text: str = "", px: float = 13, weight=W.Normal, level: int = 1, parent=None,
                 align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, num: bool = False,
                 color: QtGui.QColor | None = None, wrap: bool = False):
        super().__init__(parent)
        self._text = text
        self.font_ = ui_font(max(UI.CAPTION, px), weight, num)
        self.level = level
        self.align = align
        self.color = color
        self.wrap = wrap
        fm = QtGui.QFontMetrics(self.font_)
        if not wrap:
            self.setFixedHeight(fm.height() + 2)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred if not wrap else QtWidgets.QSizePolicy.Policy.Expanding,
                           QtWidgets.QSizePolicy.Policy.Fixed if not wrap else QtWidgets.QSizePolicy.Policy.Expanding)
        self._hook_theme()

    def sizeHint(self):
        fm = QtGui.QFontMetrics(self.font_)
        return QtCore.QSize(fm.horizontalAdvance(self._text) + 4, fm.height() + 2)

    def hasHeightForWidth(self):
        return bool(self.wrap)

    def heightForWidth(self, w):
        if not self.wrap:
            return super().heightForWidth(w)
        fm = QtGui.QFontMetrics(self.font_)
        width = max(20, int(w))
        rect = fm.boundingRect(QtCore.QRect(0, 0, width, 100000),
                               int(QtCore.Qt.TextFlag.TextWordWrap), self._text)
        return rect.height() + 2

    def minimumSizeHint(self):
        return QtCore.QSize(0, QtGui.QFontMetrics(self.font_).height() + 2)

    def setText(self, t: str):
        t = t or ""
        if t != self._text:
            self._text = t
            self.updateGeometry()
            self.update()

    def text(self) -> str:
        return self._text

    def set_color(self, c: QtGui.QColor | None):
        self.color = c
        self.update()

    def mouseReleaseEvent(self, e):
        self.clicked.emit()

    def paintEvent(self, e):
        p = painter(self)
        p.setFont(self.font_)
        c = self.color or (theme.text() if self.level == 1 else theme.text2() if self.level == 2 else theme.text3())
        p.setPen(c)
        r = QtCore.QRectF(self.rect())
        if self.wrap:
            p.drawText(r, int(self.align) | int(Qt.TextFlag.TextWordWrap), self._text)
        else:
            fm = QtGui.QFontMetrics(self.font_)
            p.drawText(r, self.align, fm.elidedText(self._text, Qt.TextElideMode.ElideRight, int(r.width())))


class EmptyHint(Label):
    """空态小岛：只在首次出现时起伏一次，保留原始文案和键盘可访问性。"""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._clock=FrameHandle(self)
        self._start=0.
        self.setAccessibleName(self.text())

    def setText(self,value):
        super().setText(value)
        self.setAccessibleName(self.text())

    def showEvent(self,event):
        super().showEvent(event)
        self._start=time.monotonic()
        if not Motion.reduced:self._clock.start()

    def hideEvent(self,event):
        self._clock.stop()
        super().hideEvent(event)

    def _tick(self):
        self.update()
        if time.monotonic()-self._start>.8 or Motion.reduced:self._clock.stop()

    def paintEvent(self,event):
        if self.height()<88:
            return super().paintEvent(event)
        k=1. if Motion.reduced else smooth((time.monotonic()-self._start)/.77)
        with painter(self) as p:
            p.translate(self.width()/2,self.height()/2-19)
            p.setPen(theme.text2());p.setFont(self.font_)
            p.drawText(QtCore.QRectF(-self.width()/2,18,self.width(),self.height()/2),
                       Qt.AlignmentFlag.AlignTop|Qt.AlignmentFlag.AlignHCenter|Qt.TextFlag.TextWordWrap,self.text())
            p.translate(0,5*(1-k)-math.sin(k*math.pi)*3.)
            pool(p,QtCore.QPointF(),24,theme.accent,.15)
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(theme.accent_text())
            for x in (-6,6):p.drawRoundedRect(QtCore.QRectF(x-2.5,-7,5,8-4*math.sin(k*math.pi)**8),2.5,2.5)
            wave=QtGui.QPainterPath(QtCore.QPointF(-23,7));wave.cubicTo(-12,2,10,13,23,6)
            p.strokePath(wave,QtGui.QPen(theme.text(.42),1.4))


class Slider(Focusable, Themed):
    """图标、轨道、读数互不覆盖，绘制和指针换算共享同一段轨道。"""
    moved = QtCore.Signal(float)        # 拖动中（0..1）
    released = QtCore.Signal(float)
    icon_clicked = QtCore.Signal()

    def __init__(self, glyph: str, parent=None, height: int = 34):
        super().__init__(parent)
        self.glyph = glyph
        self.value = 0.0
        self.shown = Spring(0, *Motion.SELECT, eps=0.002)
        self.hot = Spring(0,*Motion.HOVER,eps=.006)
        self.digits=Digits()
        self._motion_at = -10.
        self._ambient = None
        if glyph in (G.VOLUME,G.MUTE,G.VOLUME_LOW,G.SUN):
            self._ambient = QtCore.QTimer(self,interval=40,timeout=self._drift)
        self.dragging = False
        self.label = ""
        self.show_value = True
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._t = FrameHandle(self)
        self._last = time.perf_counter()
        self._hook_theme()

    def _drift(self):
        if self._t.isActive() or not self.isVisible():
            return
        fx = getattr(getattr(self.window(), 'compact', None), 'fx', None)
        if Motion.reduced or not self.isEnabled() or (fx and (not fx.on('alerts') or fx.saving())):
            self._ambient.stop()
            return
        if self.glyph==G.MUTE or not self.value:
            self._ambient.stop()
        else:
            self.update()

    def showEvent(self,event):
        super().showEvent(event)
        if self._ambient and not Motion.reduced:
            self._ambient.start()

    def set_value(self, v: float, animate: bool = True):
        if self.dragging:
            return
        value = clamp(v, 0, 1)
        if self._ambient and self.isVisible() and not Motion.reduced and not self._ambient.isActive():
            self._ambient.start()
        if value != self.value and self.isVisible() and animate:
            self._motion_at = time.monotonic()
        self.value = value
        self.shown.to(self.value)
        if not animate or not self.isVisible():
            self._t.stop()
            self.shown.snap(self.value)
            self.update()
            return
        self._kick()

    def _kick(self):
        if not self._t.isActive():
            self._last = time.perf_counter()
            self._t.start()

    def _tick(self):
        now = time.perf_counter()
        self.shown.step(now-self._last)
        self.hot.step(now-self._last)
        self._last = now
        self.update()
        if (self.shown.rest and self.hot.rest and not self.digits.moving()
                and (Motion.reduced or time.monotonic()-self._motion_at >= .68)):
            self._t.stop()

    def enterEvent(self,event):
        self.hot.to(1);self._kick();super().enterEvent(event)

    def leaveEvent(self,event):
        self.hot.to(0);self._kick();super().leaveEvent(event)

    def hideEvent(self, event):
        self._t.stop()
        if self._ambient:self._ambient.stop()
        self.hot.snap(0)
        self.shown.snap(self.value)
        self._icon_press = False
        self.dragging = False
        super().hideEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        step = getattr(self, "keyboard_step", 0.02)
        values = {Qt.Key.Key_Left: self.value - step, Qt.Key.Key_Right: self.value + step,
                  Qt.Key.Key_Down: self.value - step, Qt.Key.Key_Up: self.value + step,
                  Qt.Key.Key_Home: 0.0, Qt.Key.Key_End: 1.0}
        if key not in values:
            return super().keyPressEvent(event)
        self.set_value(values[key], animate=True)
        self.moved.emit(self.value)
        self.released.emit(self.value)

    def _track(self):
        left = self.height() + 6
        right = self.width() - (48 if self.show_value else 10)
        return left, max(left + 1, right)

    def _val_at(self, x: float) -> float:
        left, right = self._track()
        return clamp((x - left) / (right - left), 0, 1)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        if e.position().x() < self.height() * 0.9 and self.receivers(QtCore.SIGNAL("icon_clicked()")):
            self._icon_press = True
            return
        self._icon_press = False
        self.dragging = True
        self._motion_at = time.monotonic()
        self.value = self._val_at(e.position().x())
        self.shown.to(self.value)
        self._kick()
        self.moved.emit(self.value)

    def mouseMoveEvent(self, e):
        if self.dragging:
            self.value = self._val_at(e.position().x())
            self._motion_at = time.monotonic()
            self._kick()
            self.shown.snap(self.value)  # 拖动直接跟手，外部状态变化才插值
            self.update()
            self.moved.emit(self.value)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if getattr(self, "_icon_press", False):
            self._icon_press = False
            if self.rect().contains(e.position().toPoint()):
                self.icon_clicked.emit()
            return
        if self.dragging:
            self.dragging = False
            self.update()
            self.released.emit(self.value)

    def wheelEvent(self, e):
        """滑块不响应滚轮（只允许点击与拖动），滚轮事件交给外层。"""
        e.ignore()

    def paintEvent(self, e):
        p = painter(self)
        left, right = self._track()
        cy = self.height() / 2
        v = clamp(self.shown.x, 0, 1)
        x = left + v * (right - left)
        if self.glyph in (G.MUTE,G.VOLUME,G.VOLUME_LOW,G.SUN) and right-left>=62 and self.show_value:
            from .meter import field,speaker,sun
            audio=self.glyph!=G.SUN
            muted=self.glyph==G.MUTE
            center=QtCore.QPointF(self.height()/2,cy)
            tone=theme.accent_text() if audio else theme.status('warning')
            now=time.monotonic()
            tail=max(0.,1.-(now-self._motion_at)/.68)
            flowing = self._ambient and self._ambient.isActive() and not Motion.reduced
            idle = .1+.08*math.sin(now*3.) if flowing else 0.
            pulse=0. if Motion.reduced else min(1.,abs(self.shown.v)*.4+tail*tail+self.hot.x*.25+idle)
            if audio:
                speaker(p,center,tone,v,muted,now,pulse)
            else:
                sun(p,center,tone,v,pulse)
            field(p,left,right,cy,v,audio,muted,now if pulse else 0.,pulse,self.hot.x,detail=False)
            self.digits.draw(p,'value',QtCore.QRectF(right+4,cy-11,42,22),self.label or f'{v:.0%}',12,theme.text(),not Motion.reduced,now)
            return
        p.setFont(icon_font(16))
        p.setPen(theme.text2())
        p.drawText(QtCore.QRectF(0, 0, self.height(), self.height()), Qt.AlignmentFlag.AlignCenter, self.glyph)
        p.setPen(QtGui.QPen(theme.track(), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QtCore.QPointF(left, cy), QtCore.QPointF(right, cy))
        if v > 0:
            p.setPen(QtGui.QPen(theme.fill(), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QtCore.QPointF(left, cy), QtCore.QPointF(x, cy))
        p.setPen(QtGui.QPen(theme.fill(), 2.5))
        p.setBrush(QtGui.QColor("#FFFFFF" if not theme.dark else "#192433"))
        radius = 7 if self.dragging or self.hasFocus() else 5.5
        lens(p,QtCore.QPointF(x,cy),radius+self.hot.x,theme.fill(),self.hot.x)
        if self.show_value:
            p.setFont(ui_font(12, W.DemiBold, num=True))
            p.setPen(theme.text())
            p.drawText(self.rect().adjusted(0, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       self.label or f"{round(v * 100)}%")


class Tile(Hoverable):
    """控制中心磁贴：圆形图标 + 标题 + 副标题；on 时图标圆为蓝色。"""
    def __init__(self, glyph: str, title: str, parent=None, height: int = 52):
        super().__init__(parent)
        self.glyph = glyph
        self.title = title
        self.setAccessibleName(title)
        self.sub = ""
        self.on = False
        self.enabled_ = True
        self.on_spring = Spring(0, *Motion.SELECT, eps=0.005)
        self._springs.append(self.on_spring)
        self.setFixedHeight(height)
        self.setMinimumWidth(120)

    def set_state(self, on: bool, sub: str = "", enabled: bool = True):
        changed = on != self.on or sub != self.sub or enabled != self.enabled_
        self.on, self.sub, self.enabled_ = on, sub, enabled
        if changed:
            if self.isVisible():
                self.on_spring.glide(float(bool(on)), Motion.SELECT)
                self._kick()
            else:
                self.on_spring.snap(float(bool(on)))
            self.update()

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        s = self.press_scale()
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.card(1.0 + 0.5 * self._hover.x))
        p.drawRoundedRect(r, 16, 16)
        d = r.height() - 16
        cr = QtCore.QRectF(r.x() + 8, r.y() + 8, d, d)
        t = clamp(self.on_spring.x, 0.0, 1.0)
        off = theme.track()
        on = theme.on_color()
        col = QtGui.QColor(
            round(off.red() + (on.red() - off.red()) * t),
            round(off.green() + (on.green() - off.green()) * t),
            round(off.blue() + (on.blue() - off.blue()) * t),
            round(off.alpha() + (255 - off.alpha()) * t))
        p.setBrush(col)
        p.drawEllipse(cr)
        p.setFont(icon_font(15))
        p.setPen(theme.on_fg() if t > 0.5 else theme.text(0.85))
        p.drawText(cr, Qt.AlignmentFlag.AlignCenter, self.glyph)
        tx = cr.right() + 9
        tw = r.right() - tx - 6
        a = 1.0 if self.enabled_ else 0.45
        p.setFont(ui_font(12.5, W.DemiBold))
        p.setPen(theme.text(a))
        fm = QtGui.QFontMetrics(p.font())
        if self.sub:
            p.drawText(QtCore.QRectF(tx, r.y() + 7, tw, r.height() / 2 - 5),
                       Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(self.title, Qt.TextElideMode.ElideRight, int(tw)))
            p.setFont(ui_font(11))
            fm2 = QtGui.QFontMetrics(p.font())
            p.setPen(theme.text2(a))
            p.drawText(QtCore.QRectF(tx, r.center().y() + 1, tw, r.height() / 2 - 6),
                       Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       fm2.elidedText(self.sub, Qt.TextElideMode.ElideRight, int(tw)))
        else:
            p.drawText(QtCore.QRectF(tx, r.y(), tw, r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(self.title, Qt.TextElideMode.ElideRight, int(tw)))


class Segmented(Focusable, Themed):
    """分段选择：选中项半透明白色圆角底，底块弹性滑动。"""
    changed = QtCore.Signal(int)

    def __init__(self, items: list[str], parent=None, height: int = 28):
        super().__init__(parent)
        self.items = items
        self.setAccessibleName(" / ".join(items))
        self.index = 0
        self.pos_ = Spring(0, *Motion.SELECT, eps=0.002)
        self._last = time.perf_counter()
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        fm = QtGui.QFontMetrics(ui_font(12, W.Medium))
        self.setMinimumWidth(sum(fm.horizontalAdvance(t) + 24 for t in items))
        self._t = FrameHandle(self)
        self._hook_theme()

    def set_index(self, i: int, emit: bool = False):
        i = int(clamp(i, 0, len(self.items) - 1))
        if i != self.index:
            self.index = i
            self.setAccessibleDescription(self.items[i])
            if self.isVisible():
                self.pos_.glide(i, Motion.SELECT)
                if not self._t.isActive():
                    self._last = time.perf_counter()
                    self._t.start()
            else:
                self.pos_.snap(i)
            self.update()
            if emit:
                self.changed.emit(i)

    def _tick(self):
        now = time.perf_counter()
        self.pos_.step(now - self._last)
        self._last = now
        self.update()
        if self.pos_.rest:
            self._t.stop()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.set_index(self.index + (1 if event.key() == Qt.Key.Key_Right else -1), emit=True)
            return
        if event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.set_index(0 if event.key() == Qt.Key.Key_Home else len(self.items) - 1, emit=True)
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):
        self._t.stop()
        self.pos_.snap(self.index)
        super().hideEvent(event)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.rect().contains(e.position().toPoint()):
            return
        n = len(self.items)
        self.set_index(int(e.position().x() / max(1, self.width()) * n), emit=True)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect())
        n = len(self.items)
        cw = r.width() / n
        sel = QtCore.QRectF(r.x() + cw * self.pos_.x + 2, r.y() + 2, cw - 4, r.height() - 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.text(0.065))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setBrush(theme.active_pill())
        stretch=min(cw*.11,abs(self.pos_.v)*.55)
        sel=sel.adjusted(-stretch,0,stretch,0)
        p.drawRoundedRect(sel, sel.height()/2, sel.height()/2)
        if self.isEnabled():
            glaze(p,sel,sel.height()/2,.12,0)
        p.setFont(ui_font(12, W.Medium))
        for i, t in enumerate(self.items):
            p.setPen(theme.pill_text() if i == self.index else theme.text2())
            p.drawText(QtCore.QRectF(r.x() + cw * i, r.y(), cw, r.height()), Qt.AlignmentFlag.AlignCenter, t)


class Sparkline(QtWidgets.QWidget, Themed):
    def __init__(self, parent=None, color: QtGui.QColor | None = None, fixed_max: float | None = None):
        super().__init__(parent)
        self.values: list[float] = []
        self.color = color
        self.fixed_max = fixed_max
        self.baseline: float | None = None
        self._hook_theme()

    def set_values(self, vals, baseline: float | None = None):
        self.values = [float(v) for v in vals if v is not None]
        self.baseline = baseline
        self.update()

    def paintEvent(self, e):
        if len(self.values) < 2:
            return
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 2, -1, -2)
        vs = self.values
        lo = 0.0 if self.fixed_max else min(vs + ([self.baseline] if self.baseline is not None else []))
        hi = self.fixed_max or max(vs + ([self.baseline] if self.baseline is not None else []))
        if hi - lo < 1e-9:
            hi = lo + 1
        n = len(vs)
        pts = [QtCore.QPointF(r.x() + r.width() * i / (n - 1), r.bottom() - (v - lo) / (hi - lo) * r.height())
               for i, v in enumerate(vs)]
        col = QtGui.QColor(self.color or theme.text(0.8))
        path = QtGui.QPainterPath(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        fill = QtGui.QPainterPath(path)
        fill.lineTo(r.right(), r.bottom())
        fill.lineTo(r.x(), r.bottom())
        fill.closeSubpath()
        g = QtGui.QLinearGradient(0, r.top(), 0, r.bottom())
        c1 = QtGui.QColor(col)
        c1.setAlpha(70)
        c2 = QtGui.QColor(col)
        c2.setAlpha(0)
        g.setColorAt(0, c1)
        g.setColorAt(1, c2)
        p.fillPath(fill, g)
        if self.baseline is not None:
            y = r.bottom() - (self.baseline - lo) / (hi - lo) * r.height()
            pen = QtGui.QPen(theme.text3(), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QtCore.QPointF(r.x(), y), QtCore.QPointF(r.right(), y))
        p.setPen(QtGui.QPen(col, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)


class FlatRow(QtWidgets.QWidget, Themed):
    """无卡片列表行：透明底 + 单条细分隔线，用于设置页分组列表。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumHeight(UI.ROW_HEIGHT)
        self._hook_theme()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        c = theme.stroke()
        p.setPen(QtGui.QPen(c, 1.0))
        y = self.height() - 0.5
        p.drawLine(QtCore.QPointF(12.0, y), QtCore.QPointF(self.width() - 12.0, y))
        p.end()


class Card(QtWidgets.QFrame, Themed):
    """轻卡片：极淡的白色圆角底（无描边、无分割线）。"""
    def __init__(self, parent=None, radius: float = 18, alpha: float = 1.0):
        super().__init__(parent)
        self.radius = radius
        self.alpha = alpha
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._hook_theme()

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        paint_glass(p, r, self.radius, alpha=self.alpha)
        if self.underMouse() and not Motion.reduced:
            pt=QtCore.QPointF(self.mapFromGlobal(QtGui.QCursor.pos()))
            mask=QtGui.QPainterPath();mask.addRoundedRect(r,self.radius,self.radius);p.setClipPath(mask)
            pool(p,pt,115,theme.accent,.058)
        p.end()


class ScrollArea(QtWidgets.QScrollArea):
    """透明滚动区，细滚动条。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QScrollArea{background:transparent;border:none}")
        self.viewport().setStyleSheet("background:transparent")
        self.inner = QtWidgets.QWidget()
        self.inner.setAutoFillBackground(False)
        self.inner.setObjectName("scrollInner")
        self.inner.setStyleSheet("#scrollInner{background:transparent}")
        self.setWidget(self.inner)
        self.inner.setAutoFillBackground(False)   # setWidget 会强制打开
        theme.changed.connect(self._style_bar)
        self._style_bar()

    def _style_bar(self):
        c = theme.qss_color(theme.text(0.25))
        self.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical{background:transparent;width:6px;margin:4px 0 4px 0}"
            f"QScrollBar::handle:vertical{{background:{c};border-radius:3px;min-height:24px}}"
            f"QScrollBar::handle:vertical:hover{{background:{theme.qss_color(theme.accent_text())};}}"
            "QScrollBar::add-line,QScrollBar::sub-line{height:0}"
            "QScrollBar::add-page,QScrollBar::sub-page{background:transparent}")


def hbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QtWidgets.QHBoxLayout:
    lay = QtWidgets.QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def vbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QtWidgets.QVBoxLayout:
    lay = QtWidgets.QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def _add(lay, it):
    if it is None:
        lay.addStretch(1)
    elif isinstance(it, int):
        lay.addSpacing(it)
    elif isinstance(it, QtWidgets.QLayout):
        lay.addLayout(it)
    elif isinstance(it, tuple):
        if isinstance(it[0], QtWidgets.QLayout):
            lay.addLayout(it[0], it[1])
        else:
            lay.addWidget(it[0], it[1])
    else:
        lay.addWidget(it)


def rounded_pixmap(img: QtGui.QImage | QtGui.QPixmap | None, size: int, radius: float,
                   dpr: float = 2.0) -> QtGui.QPixmap | None:
    if img is None:
        return None
    src = QtGui.QPixmap.fromImage(img) if isinstance(img, QtGui.QImage) else img
    if src.isNull():
        return None
    px = round(size * dpr)
    out = QtGui.QPixmap(px, px)
    out.fill(Qt.GlobalColor.transparent)
    p = QtGui.QPainter(out)
    p.setRenderHint(AA)
    p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    path = QtGui.QPainterPath()
    path.addRoundedRect(QtCore.QRectF(0, 0, px, px), radius * dpr, radius * dpr)
    p.setClipPath(path)
    scaled = src.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    p.drawPixmap((px - scaled.width()) // 2, (px - scaled.height()) // 2, scaled)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class LineEdit(QtWidgets.QLineEdit):
    """需要键盘焦点的输入框：点击时通知灵动岛临时接受焦点。"""
    focus_wanted = QtCore.Signal()

    def __init__(self, placeholder: str = "", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setAccessibleName(placeholder)
        self.setProperty("wants_focus", True)
        self.setFixedHeight(UI.FIELD_HEIGHT)
        self._halo=QtCore.QVariantAnimation(self,duration=185)
        self._halo.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._halo.valueChanged.connect(lambda _:self.update())
        self.setFont(ui_font(UI.BODY))
        theme.changed.connect(self._style)
        self._style()

    def _style(self):
        self.setStyleSheet(
            f"QLineEdit{{background:{theme.qss_color(theme.card())};border:1px solid {theme.qss_color(theme.stroke(True))};border-radius:{UI.FIELD_RADIUS}px;"
            f"padding:0 14px;color:{theme.qss_color(theme.text())};"
            f"selection-color:{theme.on_fg().name()};selection-background-color:{theme.accent.name()}}}"
            f"QLineEdit:focus,QPlainTextEdit:focus{{border:1px solid {theme.accent_text().name()}}}")
        pal = self.palette()
        pal.setColor(QtGui.QPalette.ColorRole.PlaceholderText, theme.text3())
        self.setPalette(pal)

    def focusInEvent(self,e):
        super().focusInEvent(e)
        if not Motion.reduced:
            self._halo.setStartValue(0.);self._halo.setEndValue(1.);self._halo.start()

    def paintEvent(self,event):
        super().paintEvent(event)
        if self.hasFocus() and not Motion.reduced:
            length=(self.width()-26)*float(self._halo.currentValue() or 0.)*.5
            with QtGui.QPainter(self) as p:
                p.setPen(QtGui.QPen(theme.accent_text(),1.6))
                mid=self.width()*.5
                p.drawLine(QtCore.QPointF(mid-length,self.height()-2),QtCore.QPointF(mid+length,self.height()-2))

    def mousePressEvent(self, e):
        self.focus_wanted.emit()
        super().mousePressEvent(e)


class TextEdit(QtWidgets.QPlainTextEdit):
    focus_wanted = QtCore.Signal()
    submit = QtCore.Signal()

    def __init__(self, placeholder: str = "", parent=None, px: float = 14):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setAccessibleName(placeholder)
        self.setProperty("wants_focus", True)
        self.setFont(ui_font(px))
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setTabChangesFocus(True)
        self.viewport().setAutoFillBackground(False)
        theme.changed.connect(self._style)
        self._style()

    def _style(self):
        self.setStyleSheet(
            f"QPlainTextEdit{{background:{theme.qss_color(theme.card())};border:1px solid {theme.qss_color(theme.stroke())};border-radius:{UI.FIELD_RADIUS}px;"
            f"padding:8px 10px;color:{theme.qss_color(theme.text())};"
            f"selection-color:{theme.on_fg().name()};selection-background-color:{theme.accent.name()}}}"
            f"QLineEdit:focus,QPlainTextEdit:focus{{border:1px solid {theme.accent_text().name()}}}"
            "QScrollBar:vertical{width:0}")
        pal = self.palette()
        pal.setColor(QtGui.QPalette.ColorRole.PlaceholderText, theme.text3())
        self.setPalette(pal)

    def mousePressEvent(self, e):
        self.focus_wanted.emit()
        super().mousePressEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submit.emit()
            return
        super().keyPressEvent(e)


def fmt_bytes(n: float, per_s: bool = False) -> str:
    units = ["B", "K", "M", "G", "T"]
    i = 0
    n = float(n or 0)
    while n >= 1024 and i < len(units) - 1:
        n /= 1024
        i += 1
    s = f"{n:.0f}" if n >= 100 or i == 0 else f"{n:.1f}"
    return f"{s}{units[i]}" + ("/s" if per_s else "")


def fmt_time(sec: float) -> str:
    sec = max(0, int(sec or 0))
    return f"{sec // 60}:{sec % 60:02d}"


def glyph_pixmap(glyph: str, px: int, color: QtGui.QColor) -> QtGui.QPixmap:
    pm = QtGui.QPixmap(px * 2, px * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pm)
    p.setFont(icon_font(px * 2 * 0.8))
    p.setPen(color)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


_ = math  # 保留导入（部分页面使用）
