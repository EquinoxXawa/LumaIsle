"""展开时复用导航栏的可用区域，避免系统提示改变窗口几何或抢走输入焦点。"""
from __future__ import annotations

import time
from PySide6 import QtCore, QtGui
from ..core.config import cfg
from .anim import Motion, smooth
from .meter import Meter
from .signal_flow import enabled, protected, SENSITIVE
from .theme import theme, G, W, ui_font, icon_font
from .lyric_flow import alpha, pool

Qt = QtCore.Qt
R = QtCore.QRectF


class PanelFeedback:
    """同一时间只更新一个声场/日冕，普通消息按来源合并并限长。"""
    def __init__(self, nav):
        self.nav = nav
        self.meter = Meter()
        self.queue = {}
        self.notice = None
        self.started = self.until = self.last = 0.
        self.timer = QtCore.QTimer(nav, timeout=self.tick)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.wake = QtCore.QTimer(nav, singleShot=True, timeout=self.tick)
        self.wake.setTimerType(Qt.TimerType.PreciseTimer)
        self.opacity = 0.
        self.yield_nav = False

    def reset(self):
        self.timer.stop()
        self.wake.stop()
        self.queue.clear()
        self.meter.reset()
        self.notice = None
        self.opacity = 0.
        self.yield_nav = False
        self.nav.update()

    def _motion(self):
        return (not Motion.reduced and cfg.get('signals.motion', 1) != 2
                and cfg.get('effects.enabled', True) and cfg.get('effects.alerts', True)
                and cfg.get('effects.level', 2) != 0)

    def level(self, act, until=None):
        now = time.monotonic()
        if not self.meter.kind:
            self.yield_nav = False
            self.started = now
            if self.notice and self.until > now:
                self.queue[self.notice[0]] = (self.notice, 2.4, now+6.)
            self.notice = None
        self.meter.post(act)
        if until is not None:
            self.meter.until = until
        self.until = self.meter.until
        self.tick()

    def message(self, source, glyph, title, body, duration, tone='info'):
        now = time.monotonic()
        # 不保存通知载荷、原文件、账号或消息对象。
        notice = (source, glyph or G.BELL, str(title or '新消息')[:80],
                  ' '.join(str(body or '')[:180].split()), tone)
        seconds = min(6., max(1.5, duration))
        if self.meter.kind or (self.notice and source != self.notice[0] and now < self.until):
            self.queue[source] = (notice, seconds, now+9.)
            if len(self.queue) > 5:
                self.queue.pop(next(iter(self.queue)))
            return
        if self.notice is None:
            self.yield_nav = False
            self.started = now
        self.notice = notice
        self.until = now+seconds
        self.tick()

    def redact(self):
        self.queue = {k:v for k,v in self.queue.items() if k not in SENSITIVE}
        if self.notice and self.notice[0] in SENSITIVE:
            self.until = 0.
            self.tick()

    def tick(self):
        now = time.monotonic()
        dt = max(0., now-self.last)
        self.last = now
        animate = self._motion()
        self.wake.stop()
        if self.meter.kind:
            if now >= self.until or not enabled(self.meter.kind):
                self.meter.reset()
            else:
                self.meter.step(now, min(dt,.05), None, animate)
        if self.notice and (now >= self.until or not enabled(self.notice[0])):
            self.notice = None
        while not self.meter.kind and not self.notice:
            if not self.queue:
                self.reset()
                return
            notice, seconds, expiry = self.queue.pop(next(iter(self.queue)))
            if now < expiry and enabled(notice[0]):
                self.notice = notice
                self.started, self.until = now, now+seconds
        left = self.until-now
        age = now-self.started
        self.opacity = smooth(age/.135)*smooth(left/.19) if animate else 1.
        self.nav.update()
        if animate and (age < .16 or left < .21 or self.meter.moving or self.meter.digits.moving()):
            interval = max(8, Motion.FRAME_MS)
            if not self.timer.isActive() or self.timer.interval()!=interval:
                self.timer.start(interval)
        else:
            self.timer.stop()
            self.wake.start(max(1, round((left-(.20 if animate else 0))*1000)))

    def paint(self, p, r):
        if self.opacity <= 0 or r.width() < 110:
            return
        p.save()
        p.setOpacity(self.opacity)
        p.translate(0, -3*(1-self.opacity))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.card())
        p.drawRoundedRect(r, 15, 15)
        if self.meter.kind:
            meter = self.meter
            meter.rect = r
            meter.track = r.adjusted(47,0,-55,0)
            meter.paint(p, inline=True)
        elif self.notice:
            source, glyph, title, detail, tone = self.notice
            if source in SENSITIVE and protected(self.nav.host.compact.privacy):
                title, detail = '内容已保护', ''
            color = theme.accent_text() if tone=='info' else theme.status(tone)
            p.setClipRect(r)
            pool(p, QtCore.QPointF(24,r.center().y()), 51, color, .17)
            p.setFont(icon_font(15))
            p.setPen(color)
            p.drawText(R(4,r.top(),36,r.height()), Qt.AlignmentFlag.AlignCenter, glyph)
            p.setFont(ui_font(12,W.DemiBold))
            text = title if not detail or title==detail else title+'   ·   '+detail
            p.setPen(theme.text())
            p.drawText(r.adjusted(40,0,-11,0), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(r.width()-51)))
        p.restore()
