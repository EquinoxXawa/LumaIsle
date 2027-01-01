"""浮光 · 收起态环境与微型仪表。复用既有背景和采样，绘制不访问设备。"""
from __future__ import annotations

import math
import random
import time

from PySide6 import QtCore, QtGui

from ..core.config import cfg
from .anim import Motion, clamp, ease_out, smooth
from .lyric_flow import alpha, mix, pool
from .theme import W, theme, ui_font, ui_metrics

Qt = QtCore.Qt
Pt, Box = QtCore.QPointF, QtCore.QRectF
Color, Path = QtGui.QColor, QtGui.QPainterPath
NONE = Qt.PenStyle.NoPen
CENTER = Qt.AlignmentFlag.AlignCenter
COVER_STYLES = {"mist": "柔雾", "tide": "潮汐", "aurora": "极光", "plain": "素净"}


def pen(color, width=1.):
    return QtGui.QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def star(p, x, y, size, color):
    path = Path(Pt(x, y-size))
    for dx, dy in ((.68, 0), (0, 1), (-.68, 0), (0, -1)):
        path.quadTo(x, y, x+dx*size, y+dy*size)
    p.fillPath(path, color)


class Aurora:
    def __init__(self):
        self.reload()
        self.parallax = Pt()
        self.battery = self.fullscreen = False
        self.slow_until = 0.
        self._slow = 0
        self.pointer = Pt()
        self.attraction = 0.
        self.ripple = -10.
        self.origin = .5
        self.digits = self.previous = ''
        self.flipped = -1.
        self.next_story = time.monotonic()+random.uniform(35, 90)
        self.story_at = -100.
        self.story = 0
        self.sample_at = -1.
        self.before = {}
        self.bands = None
        self.energy = 0.

    def reload(self):
        options = cfg.get('effects', {})
        self.options = dict(options) if isinstance(options, dict) else {}
        self.enabled = bool(self.options.get('enabled', True))
        style = str(self.options.get('cover_style'))
        self.cover_style = style if style in COVER_STYLES else 'mist'
        level = self.options.get('level', 2)
        self.level = level if level in (0, 1, 2) else 2

    def on(self, key):
        if not self.enabled or not self.options.get(key, True):
            return False
        if key in ('glass', 'daylight', 'rail', 'instruments', 'art'):
            return True
        # 全屏检测只影响自动隐藏和闲时预算，绝不代替用户的动效开关。
        if Motion.reduced or self.level == 0:
            return False
        if key in ('stories', 'spectrum', 'refraction'):
            return self.level == 2 and not self.saving()
        return True

    def saving(self):
        from ..core.config import cfg
        return cfg.get('public.performance') in ('battery','minimal') or cfg.get('public.remote',False) or self.battery or time.monotonic() < self.slow_until

    def frame_ms(self, idle, pet=False):
        """仅用于岛身已停稳时；活动内容、眨眼和静止表盘使用不同的刷新预算。"""
        if Motion.reduced or (idle and (not self.enabled or self.level == 0)):
            return 160
        if self.saving():
            return 33 if not idle or pet else 80
        if not idle:
            return Motion.FRAME_MS
        return 40 if self.fullscreen and not pet else 33

    def step(self, c, dt):
        now = time.monotonic()
        if not self.saving() and 0 < dt < .25:
            self._slow = max(0, self._slow+(1 if dt > .052 and self.level and self.enabled and not Motion.reduced else -1))
            if self._slow >= 6:
                self.slow_until, self._slow = now+12., 0
        k = 1-math.exp(-min(.1, dt)*17)
        self.pointer += (c.look-self.pointer)*k
        self.attraction += (float(c.near and self.on('touch'))-self.attraction)*k
        # 背景的慢层反向漂移，图标用更小的正向偏移；不移动文字及鼠标命中框。
        from ..core.config import cfg
        if (self.on('refraction') and cfg.get('orbit.mode','auto') == 'auto' and cfg.get('orbit.depth', True)
                and not (c.mode() == 'media' and self.cover_style == 'plain')):
            target = Pt(clamp(c.look.x()/180.,-1.,1.),clamp(c.look.y()/35.,-1.,1.)) if c.near else Pt()
            self.parallax += (target-self.parallax)*(1.-math.exp(-min(.1,dt)*9.))
        else:
            self.parallax = Pt()
        if not c.near and c.mode() in ('pet','idle') and self.on('stories') and now >= self.next_story:
            self.story_at, self.story = now, random.randrange(4)
            self.next_story = now+random.uniform(60, 180)
            if self.story == 1:
                self.origin, self.ripple = .74, now+1.46

    def pulse(self, origin=.5):
        self.origin = clamp(origin, 0., 1.)
        self.ripple = time.monotonic()

    def _current(self, p, r, tint, ink, t):
        """低频漫射光幕和细小浮光。只在两侧/下缘活动，不跟随每个采样跳亮。"""
        w, h = r.width(), r.height()
        energy = clamp(self.energy, 0., 1.)
        p.save()
        p.translate(r.topLeft())
        for j, color in enumerate((mix(ink, tint, .38), Color(theme.pal['glow']))):
            phase = t*(.72 if j else .54)+j*2.7
            x = w*(.5+.39*math.sin(phase))-self.parallax.x()*(5+6*j)
            y = h*(.55+.51*math.cos(phase*1.32))-self.parallax.y()*(1+2*j)
            p.save()
            p.translate(x,y)
            p.scale(max(1., w/(h*3.5)),1.)
            pool(p,Pt(),h*(1.17+.22*energy),color,(.19 if theme.dark else .135)+.04*energy)
            p.restore()
        # 余辉沿外侧弧线缓慢移动，中段完全淡出；不产生第二条内框。
        if not self.saving():
            for j in range(5):
                f = (t*(.132+.014*j)+j*.38)%1
                x = 6+(w-12)*(f*.32 if j%2 else 1.-f*.32)
                y = h*(.86-.67*f+.06*math.sin(4*f+j))
                a = math.sin(f*math.pi)**2*(.26+.21*energy)
                pool(p,Pt(x,y),3.5,ink,a*.4)
                p.setPen(NONE);p.setBrush(alpha(ink,a))
                radius = .58+.32*math.sin(t+j)**2
                p.drawEllipse(Pt(x,y),radius,radius)
        p.restore()

    def _media_light(self, p, path, r, c, t):
        """以整个玻璃轮廓作唯一遮罩。封面不再单独描边或逐拍闪白。"""
        w, h = r.width(), r.height()
        x, y = r.x(), r.y()
        style = self.cover_style
        if self.on('glass'):
            # 用同色透明渐变覆盖全宽，避免深浅交替的多条硬边。
            base = Color('#071221' if theme.dark else '#fbfdff')
            depth = QtGui.QLinearGradient(0, y, 0, y+h)
            depth.setColorAt(0, alpha(base, .16))
            depth.setColorAt(1, alpha(base, .31))
            p.fillPath(path, depth)
        if style == 'plain':
            return
        if c.playing() and c.lyrics and self.on('lyric_scene'):
            source = c.light.color() if self.on('art') and c.cover is not None else theme.accent
            self._current(p, r, source, theme.accent_text(), t)
        if not self.on('art') or c.cover is None:
            return
        moving = self.on('music') and c.playing()
        t = t if moving else 0.
        energy = self.energy if moving else 0.
        tint = c.light.color()
        ink = theme.accent_text()
        if style == 'mist':
            # 柔雾：封面颜色像漫射光一样消散，亮度不跟鼓点跳变。
            pool(p, Pt(x+18, y+h*.55), min(144., w*.43), tint, .235)
        elif style == 'tide':
            # 潮汐：频谱的慢包络只控制光带宽度，避免瞬时强闪。
            radius = min(w*.54, 130.+energy*47)
            pool(p, Pt(x+w*.16, y+h*1.21), radius, mix(tint, ink, .7), .34)
            pool(p, Pt(r.right()-34, y+h*1.4), radius*.85, ink, .15+.055*energy)
        else:
            # 极光：两团错相的冷暖漫反射，中央留给正文。
            shift = math.sin(t*.52)*.055
            pool(p, Pt(x+w*(.12+shift), y-h*.45), w*.55, mix(tint, Color('#ab78ed'), .52), .38)
            pool(p, Pt(x+w*(.89-shift), y+h*1.24), w*.49, ink, .25)
        if self.on('refraction') and self.attraction > .01:
            pool(p, r.center()+self.pointer, 86, ink, .075*self.attraction)

    def surface(self, p, path, r, brush, c):
        if not self.enabled:
            return
        t = time.monotonic()
        w, h = r.width(), r.height()
        x, y = r.left(), r.top()
        accent = theme.accent_text()
        p.save()
        p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        if c.mode() == 'media' and c.media.get('title'):
            self._media_light(p, path, r, c, t)
            p.restore()
            return
        if self.on('glass'):
            g = QtGui.QLinearGradient(0, y, 0, y+h)
            for stop, a in ((0, .115), (.065, .043), (.34, .014), (.65, 0), (.94, -.09), (1., .1)):
                g.setColorAt(stop, alpha(Color('white' if a >= 0 else 'black'), abs(a)))
            p.fillPath(path, g)
            # 弧面小半径反射和边沿内阴影，中央不盖字。
            for edge in (x, x+w):
                pool(p, Pt(edge, y+h*.19), h*.72, Color('white'), .11)
            p.strokePath(path, pen(Color(0, 0, 0, 16), 5.))
        if self.on('refraction'):
            # 偏移现有模糊底图，只重采样轮廓内侧约 3 px，不读新的桌面帧。
            if brush is not None:
                lens = QtGui.QBrush(brush)
                tr = lens.transform()
                direction = clamp(self.pointer.x()/max(1., w*.5), -1., 1.)
                tr *= QtGui.QTransform.fromTranslate(1.8+self.attraction*direction*3., 2.5)
                lens.setTransform(tr)
                p.save()
                p.setOpacity(.23)
                p.strokePath(path, QtGui.QPen(lens, 6.))
                p.restore()
            point = r.center()+self.pointer
            if self.attraction > .01:
                pool(p, point, min(108, w*.46), accent, .14*self.attraction)
                g = QtGui.QRadialGradient(point, 66.)
                g.setColorAt(0., alpha(Color('white'), self.attraction*.76))
                g.setColorAt(1., Color(255, 255, 255, 0))
                p.strokePath(path, QtGui.QPen(QtGui.QBrush(g), 2.6))
        if self.on('breath'):
            glow = .036+.021*math.sin(t*.67+.35*math.cos(.46*t))
            pool(p, Pt(x+w*.43, y+h)-self.parallax*9., w*.47, accent, glow)
        if self.on('daylight'):
            local = time.localtime()
            hr = local.tm_hour+local.tm_min/60
            colors = ('#7778db','#6555af','#ffb665','#98d9fa','#f6eddb','#ff9585','#7778db')
            j = int(hr/4)
            tint = mix(Color(colors[j]), Color(colors[j+1]), smooth(hr/4-j))
            strength = .07 + (.028*math.sin(.72*t+.45*math.sin(.32*t)) if self.on('breath') else 0)
            pool(p, Pt(x+w*(.18+hr/40), y+h), w*.45, tint, strength)
        if self.on('horizon') and not (c.inline and c.inline.primary and c.inline.rail):
            pos = 0 if self.saving() else t*.77
            amp = min(4., h*.075)*(1.0 + (.42*c._peak if c.playing() and self.on('music') else 0.))
            for j in (0, 1):
                phase = math.sin(pos+j*2.7)
                base = y+h-3.5+j*1.7
                wave = Path(Pt(x, base))
                wave.cubicTo(x+w*.28, base-amp*(1.3+phase), x+w*.64, base+amp*phase, x+w, base-amp)
                p.strokePath(wave, pen(alpha(accent, .085), .8))
                wave.lineTo(x+w, y+h)
                wave.lineTo(x, y+h)
                p.fillPath(wave, alpha(accent, .044))
        k = (t-self.ripple)/.76
        if 0 <= k < 1 and (self.on('touch') or self.on('horizon')):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(pen(alpha(accent, .32*(1-k)), 1.25))
            p.drawEllipse(Pt(x+self.origin*w, y+h*.84), w*.65*ease_out(k), h*k*.72)
        if self.on('stories') and c.mode() in ('idle', 'pet'):
            self._sky(p, r, t-self.story_at, accent)
        p.restore()

    def _sky(self, p, r, age, ink):
        if not 0 <= age <= 3.6:
            return
        a = math.sin(math.pi*age/3.6)
        x, y = r.x(), r.y()
        w, h = r.width(), r.height()
        if self.story == 0:
            x += w*(.94-.86*smooth(age/2.8))
            y += 3+age*5
            p.setPen(pen(alpha(ink, a*.26)))
            p.drawLine(Pt(x, y), Pt(x+15, y-3.5))
            star(p, x, y, 4*a, alpha(ink, a))
        elif self.story == 1:
            star(p, x+w*.74, y+h*smooth(age/1.7), 4*a, alpha(ink, a))
        elif self.story == 2:
            for j in range(3):
                pool(p, Pt(x+w*(.22+.28*j), y+math.sin(age+j)*h*.3), h*1.8, ink, a*.14)
        else:
            for j in range(5):
                star(p, x+w*(.1+j*.2), y+6+(j%2)*17, 2.8*a, alpha(ink, a*.65))

    def clock(self, p, r, a):
        wall, now = time.localtime(), time.monotonic()
        from ..core.config import cfg
        digits = time.strftime('%I%M' if cfg.get('public.clock12') else '%H%M', wall)
        if digits != self.digits:
            self.previous, self.digits, self.flipped = self.digits, digits, now
        x, y = r.left()+15, r.center().y()
        if self.attraction > .01:
            local = self.pointer.x()+r.center().x()
            pool(p, Pt(clamp(local, x, x+45), y), 25., theme.accent, .11*self.attraction*clamp(1.-abs(local-x-22)/55, 0., 1.))
        moving = self.on('clock')
        p.save()
        p.setClipRect(Box(x-1, y-11, 56, 22), Qt.ClipOperation.IntersectClip)
        p.setFont(ui_font(16, W.DemiBold, num=True))
        for j, ch in enumerate(digits):
            cell = Box(x+j*10+(7 if j >= 2 else 0), y-11, 11, 22)
            k = ease_out((now-self.flipped-(3-j)*.026)/.295) if moving and self.previous else 1.
            if k < 1 and self.previous[j] != ch:
                p.setPen(theme.text(a*(1-k)))
                p.drawText(cell.translated(0, -16*k), CENTER, self.previous[j])
            else:
                k = 1.
            glint = QtGui.QLinearGradient(0, y-10, 0, y+10)
            glint.setColorAt(0., theme.text(a*k))
            glint.setColorAt(1., alpha(mix(theme.text(), theme.accent_text(), .23), a*k))
            p.setPen(QtGui.QPen(QtGui.QBrush(glint), 1.))
            p.drawText(cell.translated(0, 16*(1-k)), CENTER, ch)
        p.setPen(NONE)
        p.setBrush(theme.text(a*(.68+.23*math.sin(now*2.85) if moving else .8)))
        for dy in (-3., 3.):
            p.drawEllipse(Pt(x+24, y+dy), 1.22, 1.22)
        p.restore()
        return now-self.flipped < .4

    def instruments(self, p, r, data, a):
        from .history_plot import trend_path
        from .widgets import fmt_bytes
        now = time.monotonic()
        k = ease_out((now-self.sample_at)/.24) if self.on('transition') else 1.
        names = [('CPU', 'cpu'), ('GPU', 'gpu'), ('内存', 'mem_pct')]
        if r.width() < 317:
            names.pop(1)
        net = r.width() > 247
        cell = (r.width()-(89 if net else 0))/len(names)
        p.save()
        p.setClipRect(r, Qt.ClipOperation.IntersectClip)
        p.setOpacity(a)
        for j, (name, key) in enumerate(names):
            x, y = r.x()+cell*j, r.center().y()
            val = data.get(key)
            prev = self.before.get(key)
            if prev is not None and val is not None:
                val = prev+(val-prev)*k
            p.setFont(ui_font(9, W.Medium))
            p.setPen(theme.text2())
            p.drawText(Box(x, y-15, 40, 13), Qt.AlignmentFlag.AlignVCenter, name)
            p.setFont(ui_font(12, W.DemiBold, num=True))
            ink = theme.status('warning') if val is not None and val >= 85 else theme.accent_text()
            p.setPen(theme.text())
            p.drawText(Box(x, y-3, 47, 18), Qt.AlignmentFlag.AlignVCenter, '—' if val is None else f'{val:.0f}%')
            if val is None or cell < 60:
                continue
            if key == 'mem_pct':
                ring = Box(x+cell-29, y-8, 16, 16)
                p.setPen(pen(theme.stroke(True), 2.4))
                p.drawArc(ring, 0, 5760)
                p.setPen(pen(ink, 2.4))
                p.drawArc(ring, 1440, -round(57.6*val))
            else:
                history = data.get('history', {}).get(key, [])[-13:]
                if len(history) < 2 or None in history:
                    continue
                box = Box(x+35, y-8, cell-44, 18)
                p.save()
                p.setClipRect(box.adjusted(0,-2,0,2), Qt.ClipOperation.IntersectClip)
                pts = [Pt(box.right()+(n-len(history)+2-k)*box.width()/11,
                          box.bottom()-v*.01*box.height()) for n, v in enumerate(history)]
                p.setPen(pen(ink, 1.45))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(trend_path(pts))
                p.restore()
        if net:
            x = r.right()-83
            for j, (key, symbol) in enumerate((('net_up','↑'),('net_down','↓'))):
                speed = data.get(key)
                y = r.center().y()+j*14-7
                p.setPen(theme.accent_text())
                p.setFont(ui_font(12, W.DemiBold))
                bump = math.sin(k*math.pi)*2 if speed else 0
                p.drawText(Box(x, y-9+bump*(2*j-1), 12, 18), CENTER, symbol)
                p.setFont(ui_font(10, W.Medium, num=True))
                p.setPen(theme.text(.88))
                p.drawText(Box(x+15, y-8, 68, 16), Qt.AlignmentFlag.AlignVCenter,
                           fmt_bytes(speed, True) if speed is not None else '—')
        p.restore()


def progress(p, r, pos, duration, ink, opacity):
    if not duration or duration <= 0 or r.width() < 48:
        return
    inset = min(35., r.height()*.5+4)
    x, end = r.left()+inset, r.right()-inset
    y = r.bottom()-2.8
    stop = x+clamp(pos/duration, 0., 1.)*(end-x)
    p.save()
    p.setOpacity(opacity)
    g = QtGui.QLinearGradient(x, 0, max(x+1, stop), 0)
    g.setColorAt(0, alpha(ink, 0))
    g.setColorAt(.76, alpha(ink, .42))
    g.setColorAt(1, alpha(ink, .86))
    p.setPen(QtGui.QPen(QtGui.QBrush(g), 1.))
    p.drawLine(Pt(x, y), Pt(stop, y))
    pool(p, Pt(stop, y), 3.5, ink, .16)
    p.restore()


def interlude(p, box, ink, remaining, span, label, opacity, animate=True):
    """潮汐刻度：单颗星沿双弧靠岸。无下句时间时只显示尾奏，不虚构进度。"""
    if box.width() < 34 or opacity <= 0:
        return
    p.save()
    p.setOpacity(p.opacity()*opacity)
    p.setClipRect(box, Qt.ClipOperation.IntersectClip)
    wide = box.width() >= 164
    t = time.monotonic() if animate else 0.
    left = max(0, math.ceil(remaining)) if remaining is not None else 0
    caption = f'{label}   {left//60}:{left%60:02d}' if left else label
    if not wide and left:
        caption = f'{left//60}:{left%60:02d}'
    tw = ui_metrics(11, W.Medium, num=True).horizontalAdvance(caption)
    reach = min(62., max(0., (box.width()-tw-26)/2))
    cx, cy = box.center().x(), box.center().y()
    p.setPen(theme.text(.76))
    p.setFont(ui_font(11, W.Medium, num=True))
    p.drawText(Box(cx-tw/2-2, cy-10, tw+4, 20), CENTER, caption)
    if reach > 12:
        k = 1-clamp(remaining/span, 0., 1.) if remaining is not None and span > 0 else .5
        for direction in (-1,1):
            p.save()
            p.translate(cx+direction*(tw/2+10), cy)
            p.scale(direction, 1.)
            waves = Path(Pt(0,0))
            amp = 4+math.sin(t*1.9)*1.8
            waves.cubicTo(.29*reach, -amp, .61*reach, amp*1.2, reach, 0)
            g = QtGui.QLinearGradient(0,0,reach,0)
            g.setColorAt(0, alpha(ink,.74))
            g.setColorAt(1, alpha(ink,0))
            p.strokePath(waves, QtGui.QPen(QtGui.QBrush(g), 1.35))
            point = waves.pointAtPercent(.88-.8*k)
            pool(p, point, 8, ink, .25)
            star(p, point.x(), point.y(), 4.2+math.sin(t*2)*.65, ink)
            p.restore()
    p.restore()


def signal_mark(p, event, center, t, ink):
    """胶囊和提醒卡共用矢量符号。t 为 0..1，末帧为静态图标。"""
    p.save()
    p.translate(center)
    p.setPen(pen(ink,1.65));p.setBrush(Qt.BrushStyle.NoBrush)
    if event == 'mail':
        lift = ease_out(t)
        p.drawPolyline([Pt(-9,-3), Pt(0,2-11*lift), Pt(9,-3)])
        p.fillRect(Box(-6,-2-5*lift,12,9),alpha(ink,.32))
        p.drawLine(Pt(-3,-3*lift),Pt(3,-3*lift))
        p.drawRoundedRect(Box(-9,-3,18,11),2,2)
        p.drawPolyline([Pt(-8,-2), Pt(0,3), Pt(8,-2)])
    elif event == 'device':
        p.drawArc(Box(-9, -9, 18, 18), 125*16, round(110*16*ease_out(t)))
        p.drawArc(Box(-9, -9, 18, 18), -55*16, round(110*16*ease_out(t)))
        p.drawPolyline([Pt(-3,-3),Pt(3,3),Pt(0,6),Pt(0,-6),Pt(3,-3),Pt(-3,3)])
    elif event == 'need':
        y=-2.4*math.sin(math.pi*t)
        p.drawRoundedRect(Box(-7,y-6,5,11),2.5,2.5)
        p.drawRoundedRect(Box(2,y-6,5,11),2.5,2.5)
        pool(p,Pt(0,0),13,ink,.25*math.sin(math.pi*t)**2)
    elif event in ('done','download'):
        if event=='download' and t<.46:
            p.drawLine(Pt(0,-8),Pt(0,2));p.drawPolyline([Pt(-4,-2),Pt(0,2),Pt(4,-2)])
            p.drawLine(Pt(-8,7),Pt(-8+16*ease_out(t/.46),7))
        else:
            k=ease_out((t-.46)/.54 if event=='download' else t)
            p.setPen(pen(ink,2.15))
            p.drawLine(Pt(-7,0),Pt(-7+5*min(1.,k*3),5*min(1.,k*3)))
            if k>1/3:
                p.drawLine(Pt(-2,5),Pt(-2+10*(k*1.5-.5),5-11*(k*1.5-.5)))
            pool(p,Pt(0,0),22-12*k,ink,.25*(1-k))
    p.restore()


def activity_icon(p, rect, act, elapsed, a):
    from .theme import G
    kind = act.get('type')
    cue = act.get('cue')
    if cue in ('download','mail','device'):
        ink = theme.status('success') if cue=='download' else theme.accent_text()
        p.save();p.setOpacity(a)
        signal_mark(p, cue, rect.center(), clamp(elapsed/.68,0.,1.), ink)
        p.restore()
        return True
    success = act.get('glyph') == G.CHECK
    failure = act.get('status') == 'error'
    if not (success or failure or kind in ('volume', 'brightness')):
        return False
    p.save()
    p.setOpacity(a)
    p.translate(rect.center())
    p.setBrush(Qt.BrushStyle.NoBrush)
    v = clamp(act.get('value', 0.), 0., 1.)
    if kind == 'brightness':
        ink = mix(theme.accent_text(), Color('#ffc869' if theme.dark else '#ad551b'), v)
        p.setPen(pen(ink, 1.65))
        p.drawEllipse(Pt(), 3.3+v, 3.3+v)
        p.rotate(v*35)
        for _ in range(8):
            p.rotate(45)
            p.drawLine(Pt(0,6.2), Pt(0,7.2+v*3))
    elif kind == 'volume':
        p.setPen(pen(theme.text(), 1.65))
        p.drawPolyline([Pt(-9,-3),Pt(-6,-3),Pt(-1,-7),Pt(-1,7),Pt(-6,3),Pt(-9,3),Pt(-9,-3)])
        p.setPen(pen(theme.accent_text(), 1.55))
        if act.get('muted') or v == 0:
            for side in (-1, 1):
                p.drawLine(Pt(3,3*side), Pt(9,-3*side))
        else:
            for j in range(3):
                radius = 4.5+3*j
                f = clamp((v-.32*j)*9, 0., 1.)
                if f:
                    p.drawArc(Box(-radius,-radius,2*radius,2*radius), round(-650*f), round(1300*f))
    elif failure:
        p.translate(2.7*math.sin(elapsed*51)*max(0.,1-elapsed/.28), 0)
        p.setPen(pen(theme.status('error'), 2))
        for side in (-1,1):
            p.drawLine(Pt(-5,side*5), Pt(5,-side*5))
    else:
        k = ease_out(elapsed/.32)
        p.setPen(pen(theme.status('success'), 2.3))
        path = Path(Pt(-7,0))
        path.lineTo(-2,5)
        path.lineTo(8,-6)
        p.drawPath(path.trimmed(0., k) if hasattr(path,'trimmed') else path)
    p.restore()
    return True
