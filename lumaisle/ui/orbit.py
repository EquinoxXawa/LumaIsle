"""星伴：在主岛同一透明画布内完成分离、命中和回收，不新增置顶窗口。"""
from __future__ import annotations

from dataclasses import replace
import math
import time

from PySide6 import QtCore, QtGui

from ..core.config import cfg
from .anim import Motion, Spring, clamp, smooth
from .signal_flow import SignalFeed, Badge, protected, SENSITIVE
from .meter import Meter
from .symbiosis import Symbiosis, notice_row
from .theme import G, W, icon_font, theme, ui_font, ui_metrics

Rect = QtCore.QRectF
Qt = QtCore.Qt
# auto 是之前的默认值：自动升级到共生。orbit 保留旧版智能分岛。
MODES = ('auto', 'single', 'orbit', 'dual', 'satellite')


def privacy_badge(items):
    devices = {'mic': (G.LIVE, '麦克风'), 'cam': ('\uE722', '摄像头'), 'screen': (G.MONITOR, '屏幕捕获')}
    kinds = {d.get('kind') for d in items}
    if 'webcam' in kinds:
        kinds.discard('webcam')
        kinds.add('cam')
    kind = next((k for k in ('screen', 'cam', 'mic') if k in kinds), '')
    icon, name = devices.get(kind, (G.EYE, '隐私设备'))
    return Badge(icon, str(len(kinds)) if len(kinds) > 1 else '', name + '使用中', ('@privacy', None),
                 'warning' if kind == 'mic' else 'error')


def job_badge(jobs):
    job = jobs[0]
    label = job.chip if len(jobs) == 1 else f'{len(jobs)} 项'
    detail = job.title
    if job.page == 'agents' and not cfg.get('agents.preview', True):
        detail = job.status
    route = job.route if len(jobs) == 1 else ('home', 'tasks')
    return Badge(job.glyph, label, detail, route, job.tone or 'info', job.tone != 'warning')


class Satellite:
    def __init__(self):
        self.badge = None
        self.rect = Rect()
        self.phase = Spring(0., 300., .78, .002)
        self.width = Spring(40., 460., .95)
        self.hover = False
        self.direction = 1
        self.animated = False
        self.glow = False

    def hit(self, point):
        if self.phase.target and self.phase.x > .65 and self.rect.contains(point):
            return self.badge.route
        return None

    def step(self, badge, direction, body, room, pointer, dt, motion, opts):
        if badge:
            self.badge = badge
            self.direction = direction
        self.animated = motion and opts.get('motion', True)
        self.glow = opts.get('glow', True)
        self.phase.to(float(bool(badge)))
        if self.animated:
            self.phase.step(dt)
        else:
            self.phase.snap(self.phase.target)
        if self.phase.x < .012 or not self.badge:
            if not badge:
                self.badge = None
            self.rect = Rect()
            self.hover = False
            return
        self.hover = bool(pointer is not None and opts.get('hover', True) and self.hit(pointer))
        text = self.badge.label
        w = 34 if not text else 42 + ui_metrics(11, W.DemiBold).horizontalAdvance(text)
        if self.hover and self.badge.detail:
            w = max(w, 184)
        self.width.to(min(w, room))
        if self.animated:
            self.width.step(dt)
        else:
            self.width.snap(self.width.target)
        # 以主岛边缘为锚，扩展只朝外，不推动主岛和歌词。
        t = self.phase.x
        w = min(room, self.width.x) * min(1., .32 + .68*t)
        h = min(34., body.height()) * min(1., .36 + .64*t)
        gap = 10*t - 12*(1-t)
        x = body.right()+gap if self.direction == 1 else body.left()-gap-w
        y = body.center().y() - h/2
        if abs(self.direction) == 2:
            x = body.center().x()-w/2
            y = body.bottom()+gap if self.direction == 2 else body.top()-gap-h
        self.rect = Rect(x, y, w, h)

    def paint(self, p, island):
        if self.rect.isEmpty():
            return
        r, b = self.rect, self.badge
        t = clamp(self.phase.x, 0., 1.)
        p.save()
        p.setOpacity(smooth(t))
        path = QtGui.QPainterPath()
        path.addRoundedRect(r, r.height()/2, r.height()/2)
        if t < .94:
            # 收窄的贝塞尔液桥，靠近断点时将中段收为零。
            body = island.body
            sign = 1 if self.direction > 0 else -1
            vertical = abs(self.direction) == 2
            start = body.height()/2 if vertical else body.width()/2
            d = (r.center()-body.center()).manhattanLength() - start
            a = min(11., r.height()*.42) * smooth((.94-t)/.55)
            neck = QtGui.QPainterPath(QtCore.QPointF(-5, -a))
            neck.cubicTo(d*.32, a*.18, d*.6, 0, d, -a)
            neck.lineTo(d, a)
            neck.cubicTo(d*.6, 0, d*.32, -a*.18, -5, a)
            neck.closeSubpath()
            tr = QtGui.QTransform().translate(body.center().x(), body.center().y())
            tr.rotate(90*sign if vertical else (180 if sign < 0 else 0))
            path = path.united(tr.translate(start, 0).map(neck))
        tone = theme.status(b.tone)
        p.strokePath(path, QtGui.QPen(QtGui.QColor(0, 0, 0, 24), 4.))
        brush = island.backdrop.brush_for(island.backdrop.state, island._win_origin)
        if brush is not None:
            p.fillPath(path, brush)
        else:
            p.fillPath(path, QtGui.QColor('#171923' if theme.dark else '#f5f7fe'))
        p.fillPath(path, theme.tint_brush(r))
        if self.glow:
            pool = QtGui.QRadialGradient(r.left()+16, r.bottom(), max(40., r.width()*.7))
            light = QtGui.QColor(tone)
            light.setAlpha(58 if self.hover else 36)
            pool.setColorAt(0, light)
            light.setAlpha(0)
            pool.setColorAt(1, light)
            p.fillPath(path, pool)
        rim = QtGui.QLinearGradient(0, r.top(), 0, r.bottom())
        rim.setColorAt(0, theme.rim_top())
        rim.setColorAt(1, theme.rim_bottom())
        p.strokePath(path, QtGui.QPen(QtGui.QBrush(rim), 1.))
        p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        p.setOpacity(smooth((t-.36)/.64))
        p.setFont(icon_font(13))
        p.setPen(tone)
        center = QtCore.QPointF(r.left()+17, r.center().y())
        p.drawText(Rect(center.x()-10, center.y()-10, 20, 20), Qt.AlignmentFlag.AlignCenter, b.glyph)
        if b.live:
            pen = QtGui.QPen(tone, 1.35)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            angle = -int(time.monotonic()*195 % 360) if self.animated else 55
            p.drawArc(Rect(center.x()-11, center.y()-11, 22, 22), angle*16, 118*16)
        box = r.adjusted(33, 0, -8, 0)
        if box.width() > 3:
            detail = self.hover and b.detail and box.width() > 72
            for text, offset, size, color in ([(b.detail, -6, 11, theme.text()), (b.label, 7, 10, tone)]
                                              if detail and b.label else
                                              [(b.detail if detail else b.label, 0, 11, theme.text())]):
                p.setFont(ui_font(size, W.DemiBold))
                p.setPen(color)
                label = p.fontMetrics().elidedText(str(text), Qt.TextElideMode.ElideMiddle, int(box.width()))
                p.drawText(box.translated(0, offset), Qt.AlignmentFlag.AlignVCenter, label)
        p.restore()


class Orbit(SignalFeed):
    def __init__(self):
        super().__init__()
        self.meter = Meter()
        self.inline = Symbiosis()
        self.tasks, self.privacy, self.notice = Satellite(), Satellite(), Satellite()
        self.parts = self.tasks, self.privacy, self.notice

    @property
    def moving(self):
        return self.inline.moving or self.meter.moving or not self.meter.height.rest or not self.meter.level.rest or any(not s.phase.rest or not s.width.rest and s.phase.target for s in self.parts)

    def clear(self):
        self.inline.reset()
        self.meter.reset()
        self.clear_feed()
        for part in self.parts:
            part.rect = Rect()
            part.phase.snap(0.)
            part.hover = False
            part.badge = None

    def hit(self, point):
        if self.meter.rect.contains(point):
            return ('@meter',None)
        if self.inline.primary:
            return self.inline.hit(point)
        for part in self.parts:
            route = part.hit(point)
            if route:
                return route
        return None

    def bounds(self):
        return self.tasks.rect.united(self.privacy.rect).united(self.notice.rect).toAlignedRect()

    @staticmethod
    def available(i):
        return (not i.expanded and not i.edge_strip and not i._fs_hidden and i.mode == 'anchored'
                and i.isVisible() and cfg.get('orbit.mode', 'auto') != 'single')

    def dismiss(self):
        self.current = None
        self.inline.leave_at = 0.
        self.inline.entered = None

    def next_notice(self):
        if not self.queue or not self.current or self.current.source=='privacy':
            return
        from .signal_flow import Pending
        previous=self.current
        following=self.queue.pop(0)
        self.queue.append(Pending(previous,0.,time.monotonic(),self.clock.left))
        self.queue.insert(0,following)
        self.dismiss()

    def post(self, island, source, badge, seconds):
        if not self.available(island) or (island.quiet and source!='privacy') or (source!='privacy' and not cfg.get('orbit.'+source, True)):
            return False
        if (island.expand_mode() == 'never' or island.passthrough()) and cfg.get('orbit.mode','auto')!='auto':
            return False
        if source == 'device' and badge.detail:
            badge = replace(badge,label=badge.detail,detail=badge.label)
        badge = replace(badge,source=source)
        self.submit(badge.redact() if protected(island.compact.privacy) else badge, seconds)
        island._kick()
        return True

    def layout(self, island, dt, pointer=None):
        old = self.bounds()
        c, jobs = island.compact, island.work.jobs
        c.orbit_privacy = False
        if not self.available(island):
            if island.expanded and self.queue and not island._fs_hidden:
                self.inline.reset()
                self.current = None
                self.meter.reset()
            else:
                self.clear()
            c.pet.task = ''
            c.jobs = () if protected(c.privacy) or island.expanded and cfg.get('orbit.mode','auto')=='auto' else jobs
            return old.adjusted(-14, -14, 14, 14) if not old.isEmpty() else old
        if island.content_a.x > .01:
            return old  # 收束时先保留刚到达的事件，胶囊落稳后再展示。
        if not (jobs or c.privacy or self.current or self.queue or self.inline.primary or self.meter.kind or not old.isEmpty()):
            c.pet.task = ''
            c.jobs = ()
            return old
        opts = cfg.get('orbit', {})
        if not isinstance(opts, dict):
            opts = {}
        mode = opts.get('mode', 'auto')
        if pointer is None or island.passthrough() or island.expand_mode() == 'never':
            pointer = None
        motion = c.fx.on('alerts') and not Motion.reduced
        now = time.monotonic()
        if self.meter.kind and not cfg.get('signals.controls',True):
            self.meter.reset()
        self.meter.step(now,dt,pointer,motion and opts.get('motion',True) and cfg.get('signals.motion',1)!=2)
        hidden = protected(c.privacy)
        if hidden:
            self.redact()
            if self.inline.primary and self.inline.primary.kind in SENSITIVE and not (self.inline.cached_notice and self.inline.cached_notice[0].masked):
                self.inline.reset()
        if island.quiet:
            self.queue[:] = [q for q in self.queue if q.badge.source == 'privacy']
            if self.current and self.current.source != 'privacy':
                self.current = None
        reading = pointer is not None and (self.inline.holds(pointer) if mode == 'auto' else self.notice.rect.contains(pointer))
        reading = ((reading and cfg.get('signals.hold',True)) or bool(self.meter.kind)
                   or self.inline.fx.focus is not None or self.inline.fx.result is not None)
        def copy(badge):
            row = notice_row(badge, cfg.get('agents.preview',True))
            return row.summary or row.title
        result=self.inline.fx.result
        if self.current and result and self.inline.cached_notice and self.inline.cached_notice[0] is self.current:
            action,state,_,stamp=result
            if state=='success' and now-stamp>.95 and math.isfinite(self.clock.left):
                self.dismiss()
            elif state=='busy' and now-stamp>8.:
                island._action_ticket+=1
                self.inline.fx.error='操作超时，未确认结果。'
                self.inline.fx.feedback(action,'error','重试')
                self.clock.start(now,math.inf)
        self.advance(now,reading,mode=='auto' and not island.passthrough() and island.expand_mode()!='never',copy)
        if hidden:
            jobs = tuple(j for j in jobs if j.page=='home')
        source = {'msg': 'download', 'agents': 'agents', 'trans': 'translate', 'home': 'timer'}
        enabled, inline = [], []
        modules = c.music_modules if c.mode() == 'media' else c.idle_modules
        if not island.quiet:
            for j in jobs:
                target = enabled if 'jobs' in modules and opts.get(source.get(j.page, j.page), True) else inline
                target.append(j)
        c.jobs = tuple(inline)
        if mode == 'auto':
            self.inline.step(island, enabled, self.current, pointer, dt, opts)
            return old
        if self.inline.primary:
            self.inline.reset()
        c.pet.task = ''
        body = island.body
        screen = island._avail().translated(-QtCore.QPointF(island._win_origin)).intersected(Rect(island.rect()))
        rooms = {1: screen.right()-body.right()-16, -1: body.left()-screen.left()-16}
        side = 1 if rooms[1] >= 100 or rooms[1] >= rooms[-1] else -1
        vertical = -2 if body.center().y() > screen.center().y() else 2
        center_room = 2 * min(body.center().x()-screen.left(), screen.right()-body.center().x())-10
        if rooms[side] < 56:
            side = vertical
        task = job_badge(enabled) if enabled else None
        private = (privacy_badge(c.privacy) if c.privacy and opts.get('privacy', True)
                   and cfg.get('privacy.indicator', True) else None)
        if mode == 'dual':
            private = None  # 原隐私指示灯仍常驻主岛。
        privacy_side = -side if abs(side)==1 and rooms[-side] >= 56 else vertical
        if privacy_side == vertical and (self.current or side == vertical and task):
            private = None
        notice_side = vertical if task and mode != 'dual' and side != vertical else side
        if self.current and notice_side == side:
            task = None
        # 任务变为完成回执时沿用原有位置与速度，不缩回去再生成一次。
        for previous, new, active in ((self.tasks, self.notice, self.current), (self.notice, self.tasks, task)):
            if active and previous.direction == side == notice_side and previous.phase.x > .1 and not new.phase.x:
                new.phase, previous.phase = previous.phase, new.phase
                new.width, previous.width = previous.width, new.width
        for slot, badge, direction in ((self.tasks, task, side), (self.privacy, private, privacy_side),
                                       (self.notice, self.current, notice_side)):
            if not badge and any(other and pos == slot.direction for other, pos in
                                 ((task, side), (private, privacy_side), (self.current, notice_side))):
                slot.phase.snap(0.)
            room = rooms.get(direction, center_room)
            slot.step(badge, direction, body, max(32., room), pointer, dt, motion, opts)
        c.orbit_privacy = bool(private and self.privacy.phase.x >= .65)
        dirty = old.united(self.bounds())
        return dirty.adjusted(-14, -14, 14, 14) if not dirty.isEmpty() else dirty

    def paint(self, painter, island):
        for part in self.parts:
            part.paint(painter, island)
