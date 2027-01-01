"""天幕、共鸣与桌面组件共用的轻量绘制层。所有动画只在可见时运行。"""
from __future__ import annotations
import math
import time
from PySide6 import QtCore, QtGui, QtWidgets
from ..core.config import cfg
from .anim import Motion, clamp, smooth
from .lyric_flow import alpha, pool, mix
from .theme import G, W, theme, ui_font, icon_font
from .aurora import pen
from .history_plot import trend_path

Qt, R, V, C, Path = QtCore.Qt, QtCore.QRectF, QtCore.QPointF, QtGui.QColor, QtGui.QPainterPath
A = Qt.AlignmentFlag


def weather_layer(p, r, code, t, compact=False):
    if r.isEmpty():
        return
    p.save()
    w, h = r.width(), r.height()
    p.translate(r.topLeft())
    code = str(code or '01d')
    kind = code[:2]
    night = code.endswith('n')
    sky = C('#839dfa' if night else '#ffdda1')
    if not compact:
        if night:
            p.fillRect(R(0, 0, w, h), C(12, 20, 68, 72))
            for j in range(21):
                x = (j*91.23+w*.38)%w
                y = (j*17.3)%(h*.6)
                p.setPen(pen(alpha(C('white'), .39+.25*math.sin(j+t*1.7)), 1.5))
                p.drawPoint(V(x, y))
        if kind in ('02', '03', '04', '09', '10', '11', '50'):
            for j in range(5):
                x = (j*193+t*(5+j*1.8))%(w+185)-90
                p.save()
                p.translate(x, h*(.08+(j%3)*.13))
                p.scale(3.8, 1)
                pool(p, V(), 36, C('#bdccdb' if kind != '50' else '#edf7fa'), .19 if kind != '50' else .38)
                p.restore()
        if kind == '11':
            pool(p, V(w*.84, 0), w*.34, C('#baceff'), .12*max(0, math.sin(t*.9))**8)
        for j in range(7):
            y = h*(.80+j*.028)
            amp = 1.6*math.sin(.84*t+j*.53)
            wave = Path(V(0, y))
            wave.cubicTo(.24*w, y-amp*3, .78*w, y+amp*3, w, y-amp)
            p.strokePath(wave, pen(alpha(sky, .13+.06*math.cos(t+j)), .85))
        # 海岬灯塔的扇形光束与水面反光共用时间轴。
        s = min(h/124, w/410)
        x = w-69*s
        y = h-88*s
        beam = Path(V(x, y))
        dy = math.sin(t*.46)*16
        beam.lineTo(x-210*s, y+dy-17*s)
        beam.lineTo(x-210*s, y+dy+12*s)
        beam.closeSubpath()
        g = QtGui.QLinearGradient(x, y, x-210*s, y)
        g.setColorAt(0, alpha(sky, .29))
        g.setColorAt(1, alpha(sky, 0))
        p.fillPath(beam, g)
        pool(p, V(x, y), 19*s, sky, .37+.09*math.sin(t*.82))
    if kind in ('09', '10', '11', '13'):
        snow = kind == '13'
        count = 6 if compact else 36
        for j in range(count):
            f = (t*(.13 if snow else .57)*(1+j%4*.23)+j*.618)%1
            x = (j*123.17+math.sin(t+j)*3-f*(4 if snow else 14))%w
            y = h*f
            if compact and .12*w < x < .88*w:
                continue
            ink = alpha(C('#e2faff'), (.36 if compact else .61)*math.sin(math.pi*f))
            p.setPen(pen(ink, 1.55+j%3*.43 if snow else 1.))
            if snow:
                p.drawPoint(V(x, y))
            else:
                p.drawLine(V(x, y), V(x-1.1, y+6))
            if not compact and f > .8:
                p.setPen(pen(alpha(sky, (1.-f)*.68), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(V(x, .94*h), 28*(f-.8), 8*(f-.8))
    p.restore()


def label(p, box, s, px=12, col=None, weight=W.Medium, align=A.AlignLeft | A.AlignVCenter):
    p.setFont(ui_font(px, weight))
    p.setPen(col or theme.text())
    p.drawText(box, align, p.fontMetrics().elidedText(str(s), Qt.TextElideMode.ElideRight, max(1, int(box.width()))))


def paint_plot(p, box, values, tone):
    if len(values) < 2:
        return
    points = [V(box.x()+j*box.width()/(len(values)-1), box.bottom()-box.height()*clamp(v/100, 0, 1)) for j, v in enumerate(values)]
    path = trend_path(points)
    fill = Path(path)
    fill.lineTo(box.bottomRight())
    fill.lineTo(box.bottomLeft())
    fill.closeSubpath()
    g = QtGui.QLinearGradient(box.topLeft(), box.bottomLeft())
    g.setColorAt(0, alpha(tone, .36))
    g.setColorAt(1, alpha(tone, .005))
    p.fillPath(fill, g)
    p.strokePath(path, pen(tone, 1.8))
    pool(p, points[-1], 9, tone, .4)
    p.setPen(pen(tone, 4))
    p.drawPoint(points[-1])


def music_art(p, r, c, t, style):
    p.save()
    p.translate(r.center())
    size = min(r.width(), r.height())
    rad = size*.5
    tone = c.light.color() if c.cover else theme.accent
    if style == 'vinyl':
        # 光源是固定的，只有标签与唱片刻纹在旋转。
        sheen = QtGui.QConicalGradient(V(), -38+math.sin(t*.36)*5)
        for pos, col in [(0, '#101622'), (.16, '#080c15'), (.235, '#455263'), (.29, '#1d2633'), (.42, '#080b11'), (.62, '#131a24'), (.73, '#374452'), (.8, '#131a24'), (1, '#101622')]:
            sheen.setColorAt(pos, C(col))
        p.setPen(pen(alpha(tone, .35), 1.))
        p.setBrush(sheen)
        p.drawEllipse(V(), rad, rad)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for k in range(17):
            radius = rad*(.49+k*.029)
            p.setPen(pen(alpha(C('#bde4fa'), .07 if k%5 else .2), .65))
            p.drawEllipse(V(), radius, radius)
        p.rotate(t*23)
        size *= .47
    art = R(-size/2, -size/2, size, size)
    clip = Path()
    corner = size/2 if style == 'vinyl' else size*.2
    clip.addRoundedRect(art, corner, corner)
    p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
    cover = getattr(c, 'large_art', None) or c.cover
    if cover:
        p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(art.toRect(), cover)
    else:
        p.fillPath(clip, alpha(tone, .18))
        p.setPen(theme.accent_text())
        p.setFont(icon_font(size*.38))
        p.drawText(art, A.AlignCenter, G.MUSIC)
    if style == 'vinyl':
        p.setBrush(C('#0b1220'))
        p.setPen(pen(alpha(C('white'), .55), 1.))
        p.drawEllipse(V(), rad*.045, rad*.045)
    p.restore()


class Living(QtWidgets.QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.beat = QtCore.QTimer(self, interval=40, timeout=self.update)
        self.phase = 0.
        self.last = time.monotonic()
        self.velocity = 0.

    def showEvent(self, e):
        self.last = time.monotonic()
        self.beat.start()

    def hideEvent(self, e):
        self.beat.stop()

    def spin(self, on):
        on = on and cfg.get('effects.enabled', True) and cfg.get('effects.level', 2) > 0
        now = time.monotonic()
        dt = min(.2, now-self.last)
        self.last = now
        self.velocity += (float(bool(on))-self.velocity)*(1-math.exp(-dt*4))
        if not Motion.reduced:
            self.phase += dt*self.velocity
        target = 33 if on and not Motion.reduced else 120 if self.velocity > .02 else 500
        if target != self.beat.interval():
            self.beat.setInterval(target)
        return self.phase


class TileView(Living):

    def __init__(self, ctx, key):
        super().__init__()
        self.ctx = ctx
        self.key = key
        self.setMinimumWidth(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.ctx.island:
            self.ctx.island.follow('sys' if self.key == 'pulse' else 'today')

    def paintEvent(self, e):
        i = self.ctx.island
        if i is None:
            return
        t = self.spin(False)
        w, h = self.width(), self.height()
        accent = theme.accent_text()
        with QtGui.QPainter(self) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            path = Path()
            path.addRoundedRect(R(.5, .5, w-1, h-1), 16, 16)
            p.fillPath(path, theme.card())
            p.setClipPath(path)
            pool(p, V(w*.87, h*.1), w*.6, theme.accent, .18 if self.underMouse() else .09)
            if self.key == 'pulse':
                d = i.compact.monitor
                cpu = d.get('cpu')
                mem = d.get('mem_pct')
                label(p, R(14, 8, w-28, 19), '实时负载   /   CPU', 11, theme.text2())
                label(p, R(14, 26, w*.43, 32), f'{cpu:.0f}%' if cpu is not None else '—', 22, None, W.DemiBold)
                label(p, R(14, 55, w-25, 18), f'内存 {mem:.0f}%' if mem is not None else '等待采样', 10, accent)
                paint_plot(p, R(w*.41, 17, w*.53, h-33), d.get('history', {}).get('cpu', [])[-40:], accent)
            else:
                n = len(i.work.jobs)
                unread = sum(i.compact.badges.values())
                label(p, R(14, 8, w-28, 19), '今日概览   /   '+time.strftime('%m.%d'), 11, theme.text2())
                label(p, R(14, 28, w-28, 25), f'{n} 项任务   ·   {unread} 条未读', 15, None, W.DemiBold)
                label(p, R(14, 54, w-28, 19), '查看时间线与设备  ›', 11, accent)
