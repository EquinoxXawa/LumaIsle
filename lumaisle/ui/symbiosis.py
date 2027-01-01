"""共生：固定主行上借用频谱位，同一玻璃轮廓向空闲一侧揭开任务签。"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass

from PySide6 import QtCore, QtGui

from ..core.config import cfg
from .anim import Motion, Spring, clamp, lerp, smooth
from .aurora import pen
from .lyric_flow import alpha, mix, pool
from .reading import agent_copy, plain, plan_for, preferred_width
from .signal_layout import button_rects, close_rect
from .fluid_controls import paint_card, paint_buttons
from .interaction_state import Interaction
from .signal_motion import Handoff
from .theme import G, W, icon_font, theme, ui_font, ui_metrics

Pt, Rect, Qt = QtCore.QPointF, QtCore.QRectF, QtCore.Qt
ROW = 39.
COLORS = {'download': ('#82e2fa', '#006887'), 'agents': ('#c6aeff', '#6741ac'),
          'mail': ('#ffd397', '#854600'), 'timer': ('#9befda', '#006359'),
          'device': ('#8dbbff','#1e5096'), 'network': ('#82e2fa','#006887'),
          'proxy': ('#76dbe0','#126473'), 'translate': ('#bbbcff','#4a479c'),
          'wifi': ('#6bdeed','#00668f'), 'focus': ('#9befda','#006359')}


@dataclass(frozen=True)
class Row:
    kind: str
    glyph: str
    title: str
    label: str
    route: tuple
    tone: str = 'info'
    summary: str = ''
    actions: tuple = ()
    value: float | None = None
    started: float | None = None
    image: object = None

    @property
    def color(self):
        if self.kind=='privacy':
            accent = ('#ff928d','#aa2535') if self.glyph=='\ue722' else ('#b7a5ff','#64369e') if self.glyph==G.MONITOR else ('#ffc26f','#844000')
            return QtGui.QColor(accent[0 if theme.dark else 1])
        if self.tone == 'info' and theme.pal_name=='atelier':return theme.detail('notify',theme.accent_text())
        if self.tone == 'info' and self.kind in COLORS:
            return QtGui.QColor(COLORS[self.kind][0 if theme.dark else 1])
        return theme.status(self.tone)


def task_row(job, preview):
    kind = {'msg': 'download', 'agents': 'agents', 'home': 'timer', 'trans': 'translate'}[job.page]
    title = job.title if preview or job.page != 'agents' else job.status.split('  ·  ')[0]
    if kind == 'timer':
        title = '已暂停' if job.glyph == G.PAUSE else '倒计时'
    label = job.chip
    if kind == 'download' and label.endswith(('K/s', 'M/s', 'G/s', 'T/s')):
        label = label[:-3]+' '+label[-3]+'B/s'
    actions = ()
    if kind=='timer':
        actions = (('继续' if job.glyph==G.PAUSE else '暂停','pause'),('+5 分钟','extend'),('结束','end'))
    return Row(kind, job.glyph, title, label, job.route, job.tone or 'info', actions=actions)


def notice_row(badge, preview):
    kind, status = badge.source, badge.label
    source = {'download':'下载', 'mail':'邮件', 'translate':'翻译', 'timer':'倒计时',
              'device':'无线设备', 'message':'消息', 'update':'版本更新', 'error':'操作提示'}.get(kind, '光屿')
    body = str(badge.body or badge.detail or status)[:1200]
    from .signal_flow import GROUPS, FAMILY
    source = GROUPS.get(FAMILY.get(kind,kind),source) if kind not in ('download','timer','device','translate','error','update') else source
    if kind=='capture':
        source='取景'
    elif kind=='stash':
        source='中转站'
    elif kind=='privacy':
        source='隐私保护'
    elif kind=='proxy':
        source='网络代理'
    elif kind=='transfer':
        source='下载'
    elif kind=='filecopy':
        source='正在复制'
    elif kind=='stream':
        source='实时翻译'
    elif kind=='hotfix':
        source='热修复'
    if badge.masked:
        return Row(kind,badge.glyph,badge.label,'已保护',badge.route,badge.tone,body)
    if kind=='agents' and not preview and badge.samples:
        return Row(kind,badge.glyph,'Agent',status,badge.route,badge.tone)
    if badge.count>1 and badge.samples:
        return Row(kind,badge.glyph,badge.detail,badge.label.split(' · ')[0],badge.route,badge.tone,body)
    if badge.route[0] == '@notice':
        _, _, args = badge.route[1]
        if kind == 'agents':
            info = args[1]
            source, body = agent_copy(info, args[0]=='need', preview)
            duration = info.get('duration_ms')
            if isinstance(duration, (int,float)) and duration >= 1000 and args[0] != 'need':
                minutes, seconds = divmod(int(duration/1000),60)
                status = (f'{minutes} 分 {seconds} 秒' if minutes else f'{seconds} 秒')+' · '+status
        elif kind == 'mail':
            sender = plain(args[0].get('from')) or '未知发件人'
            source = sender if ui_metrics(11, W.DemiBold).horizontalAdvance(sender) <= 148 else '邮件'
            subject = plain(args[0].get('subject')) or '无主题'
            body = subject if source == sender else sender+'\n'+subject
    elif kind in ('message', 'mail'):
        source = badge.label or source
        status = '新邮件' if kind == 'mail' else '新消息'
    elif kind == 'stock':
        source = '行情提醒'
    elif kind == 'translate':
        status = '翻译完成'
    elif kind == 'timer':
        status = '已结束'
    return Row(kind, badge.glyph, source, status, badge.route, badge.tone, body,
               badge.actions,badge.value,badge.started,badge.image)


class Symbiosis:
    def __init__(self):
        self.reveal = Spring(0, 620, 1., .02)
        self.morph = Spring(0, 520, .94, .002)
        self.reset()

    def reset(self):
        self.reveal.snap(0)
        self.morph.snap(0)
        self.rows = ()
        self.primary = None
        self.route = None
        self.slot, self.sheet, self.origin = Rect(), Rect(), Rect()
        self.buttons = []
        self.lines = []
        self.hover = self.above = False
        self.entered = None
        self.leave_at = self.since = 0.
        self.pointer = None
        self.animate = self.glow = self.rail = False
        self.fraction = None
        self.count = 0
        self.extra = 0.
        self.width = 0.
        self.plans = self.display_rows = ()
        self.close_rect = Rect()
        self.plan_key = self.fraction_left = self.cached_notice = None
        self.card_since = self.opened_at = 0.
        self.fx=Interaction()
        self.handoff=Handoff()
        self.pending=0
        self._dt=0.
        self._now=0.

    @property
    def moving(self):
        return (not self.reveal.rest or not self.morph.rest or self.fx.busy or self.handoff.old is not None
                or self.animate and self.reveal.target>0 and self._now-self.card_since<.65)

    def hit(self, point):
        if not self.route:
            return None
        if self.cached_notice and self.fx.next_box.contains(point) and self.sheet.contains(point):
            return ('@next',None)
        if self.cached_notice and self.close_rect.contains(point) and self.sheet.contains(point):
            return ('@close', None)
        if self.slot.contains(point):
            return self.route
        if self.reveal.target and self.sheet.contains(point):
            for rect, action in self.buttons:
                if rect.contains(point):
                    return ('@action',action)
            for rect, row in self.lines:
                if rect.contains(point):
                    return row.route
        return None

    def holds(self, point):
        # 允许从图标垂直移向下拉签；跨过一两帧的接缝不能误开主页。
        if not self.primary:
            return False
        if self.slot.contains(point) or self.origin.contains(point):
            return True
        if self.sheet.isEmpty():
            return False
        seam = self.sheet.top() if not self.above else self.sheet.bottom()
        bridge = self.slot.united(self.origin).united(Rect(self.slot.left(), seam, self.slot.width(), 1))
        return self.sheet.contains(point) or bridge.contains(point)

    def step(self, island, jobs, notice, pointer, dt, opts):
        c, now = island.compact, time.monotonic()
        self._now,self._dt=now,dt
        self.pending=len(island.orbit.queue) if notice and notice.source!='privacy' else 0
        self.pointer = pointer
        if (island.quiet and not (notice and notice.source=='privacy')) or (not jobs and not notice and not self.primary):
            if self.primary:
                self.reset()
            c.pet.task = ''
            return
        self.animate = bool(c.fx.on('alerts') and opts.get('motion', True) and not Motion.reduced and cfg.get('signals.motion',1)!=2)
        self.glow = bool(c.fx.enabled and opts.get('glow', True))
        self.rail = bool(c.fx.enabled and opts.get('rail', True))
        self.hover = bool(self.fx.focus or pointer is not None and opts.get('hover', True) and self.holds(pointer))
        if self.hover:
            if self.entered is None:
                self.entered = now
            if now - self.entered >= .14 or self.reveal.target:
                self.leave_at = now+.20
        else:
            self.entered = None
        preview = cfg.get('agents.preview', True)
        if notice:
            if not self.cached_notice or self.cached_notice[0] is not notice or self.cached_notice[1] != preview:
                if not preview or notice.masked:
                    self.handoff.reset()
                # 进度/合并只更新内部文字，不重放整张卡片的入场动画。
                old=self.cached_notice[0] if self.cached_notice else None
                if old is not notice:
                    self.fx.result=None
                    self.fx.held=None
                    self.fx.focus=None
                if old is None or old.source != notice.source or (old is not notice and not notice.samples and notice.source not in ('stream','filecopy','privacy')):
                    if old and preview and not notice.masked and not old.masked and old.source!='privacy' and notice.source!='privacy':
                        self.handoff.capture(self,now)
                    else:
                        self.handoff.reset()
                    self.card_since = now
                self.cached_notice = (notice, preview, notice_row(notice, preview))
            rows = [self.cached_notice[2]]
        else:
            self.cached_notice = None
            rows = [task_row(j, preview) for j in jobs[:3]]
            if len(jobs) > 3:
                rows[2] = Row('more', G.APPS, '查看全部任务', f'{len(jobs)} 项', ('home', 'tasks'))
        if rows:
            self.count = 1 if notice else len(jobs)
            first = rows[0]
            if not self.primary or (self.primary.kind, self.primary.tone, self.primary.route) != (first.kind, first.tone, first.route):
                self.since = now
            self.primary = first
            self.rows = tuple(rows)
            self.route = ('home', 'tasks') if self.count > 1 else first.route
            self.fraction = island.work.timer_fraction() if first.kind == 'timer' and not notice else None
        else:
            self.route = None
            self.leave_at = 0.
        opened = bool(rows and (notice or self.leave_at > now))
        size = 0.
        if opened:
            detailed = bool(self.hover and self.entered is not None and now-self.entered >= .14)
            if notice and self.hover and self.plans and self.plans[0].hovered:
                detailed = True
            cap = int(min(872, island._avail().width()-38))
            natural = min(cap, round(c.natural_width))
            key = (self.rows, cap, natural, detailed, bool(notice))
            if self.plan_key != key:
                if self.plan_key is None:
                    self.opened_at = now
                    self.origin = Rect(self.slot) if not notice else Rect()
                # 一次计算终态换行，宽度动画只裁切，不在中间帧重新断行。
                desired = max(preferred_width(r.summary or r.title) for r in rows)
                if c.mode() == 'media' and not c.playing():
                    desired = max(desired, math.ceil(c.natural_width)+76)
                # 过渡中锁定目标排版，而不是按正文最小宽度把控件挤在岛中央。
                self.width = max(1,min(cap,max(natural, min(desired,580))))
                self.display_rows = self.rows
                self.plans = tuple(plan_for(r, self.width, detailed, bool(notice)) for r in rows)
                self.plan_key = key
            size = sum(plan.height for plan in self.plans)
            self.fraction_left = island.orbit.clock.fraction if cfg.get('reading.progress',True) else None
            if self.animate and now-self.opened_at < .07:
                size = 0.
        else:
            # 先让文字退场，外框与播放器再同速收拢。保留终态排版直到裁切完全闭合。
            self.origin = Rect()
            if not self.animate or self.reveal.x <= .72*sum(plan.height for plan in self.plans):
                self.width = 0.
            if not self.animate or self.reveal.x < .15:
                self.plans = self.display_rows = ()
                self.plan_key = None
                self.close_rect = Rect()
        for spring, target in ((self.morph, float(bool(rows))), (self.reveal, size if opened else 0.)):
            if self.animate:
                if spring.target != target:
                    spring.glide(target, (770,1.) if cfg.get('signals.motion',1)==0 else Motion.RESIZE)
                spring.step(dt)
            else:
                spring.snap(target)
        if not rows and self.morph.rest and self.reveal.rest:
            self.reset()
        task = ''
        if rows and opts.get('pet', True) and c.fx.on('pet') and first.tone != 'success':
            task = 'need' if first.tone == 'warning' else first.kind
        if c.pet.task != task:
            c.pet.task, c.pet.task_since = task, now
        # 播放中借用原本的四根频谱柱。没有频谱的布局只留一个小图标的位置。
        mode = c.mode()
        borrow = (mode == 'media' and c.playing() and 'bars' in c.music_modules
                  or mode == 'idle' and 'date' in c.idle_modules or mode == 'pet')
        self.extra = 0. if borrow else 30.*clamp(self.morph.x, 0., 1.)

    def outline(self, header, edge, available):
        """仅扩展背景；歌词、播放键与封面始终依据原主行坐标绘制。"""
        self.lines = []
        self.buttons = []
        self.sheet = Rect()
        self.close_rect = Rect()
        self.fx.next_box = Rect()
        self.above = edge == 'bottom' or (edge in ('left', 'right') and available.bottom()-header.bottom() < 240)
        if self.reveal.x < .1:
            self.fx.step([],None,self._dt,self.animate,self._now)
            self.handoff.reset()
            return header
        room = header.top()-available.top() if self.above else available.bottom()-header.bottom()
        height = min(max(0., room), self.reveal.x)
        y = header.top()-height if self.above else header.bottom()
        self.sheet = Rect(header.x(), y, header.width(), height)
        if self.above:
            y = header.top()-sum(plan.height for plan in self.plans)
        for row, plan in zip(self.display_rows, self.plans):
            line = Rect(header.x(), y, header.width(), plan.height)
            self.lines.append((line, row))
            if plan.notice:
                self.close_rect = close_rect(line,plan)
                self.fx.next_box = (Rect(self.close_rect.left()-44,self.close_rect.top()+4,40,22)
                                    if self.pending and not plan.wide and line.width()>285 else Rect())
                if self.pending and plan.wide:
                    self.fx.next_box = Rect(line.right()-plan.lane-108,line.top()+8,40,21)
                if plan.small:
                    self.fx.next_box=Rect()
            else:
                self.fx.next_box = Rect()
            if row.actions:
                self.buttons.extend(button_rects(line,plan,row.actions))
            y += line.height()
        zones=self.controls()
        self.fx.step(zones,self.pointer,self._dt,self.animate,self._now)
        if self.primary and self.primary.value is not None:
            goal=clamp(self.primary.value,0.,1.)
            if self.animate:
                self.fx.gauge.to(goal);self.fx.gauge.step(self._dt)
            else:
                self.fx.gauge.snap(goal)
        return header.united(self.sheet)

    def controls(self):
        result=list(self.buttons)
        if not self.close_rect.isEmpty():
            if not self.fx.next_box.isEmpty():
                result.append((self.fx.next_box,'@next'))
            result.append((self.close_rect,'@close'))
        return result

    def paint_rows(self, p, body, snapshot=False):
        if self.sheet.isEmpty() or not self.rows:
            return
        p.save()
        p.setClipRect(self.sheet, Qt.ClipOperation.IntersectClip)
        y = body.top() if self.above else body.bottom()
        blend=1. if snapshot else self.handoff.paint(p,self.sheet,self._now)
        if not self.rail:
            p.setPen(pen(theme.stroke(), 1.))
            p.drawLine(Pt(body.left()+15, y), Pt(body.right()-15, y))
        for (r, row), plan in zip(self.lines, self.plans):
            visible = self.sheet.intersected(r).height()
            if visible < 1:
                continue
            p.save()
            phase = smooth(visible / r.height())
            if plan.notice:
                # 继续阅读时不让已经显示的前四行闪暗；退出按剩余高度先淡出。
                opacity = smooth(visible/40.) if self.reveal.target else phase
                paint_card(p,r,row,plan,self.close_rect,self.pointer,opacity*blend,self._now-self.card_since,
                           self.animate,self.fraction_left,fx=self.fx,queue=self.pending)
                p.restore()
                continue
            p.setOpacity(phase)
            p.translate(0., (1.-phase)*(6 if self.above else -6))
            focus = self.pointer is not None and r.contains(self.pointer)
            if focus:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(alpha(row.color, .085))
                p.drawRoundedRect(r.adjusted(8, 3, -8, -3), 10, 10)
            if row.actions:
                paint_buttons(p,r,plan,row.actions,self.pointer,row.color,fx=self.fx,age=self._now-self.opened_at,
                              animate=self.animate,now=self._now)
            center = r.center().y()-(21 if row.actions else 0)
            p.setPen(row.color)
            p.setFont(icon_font(15))
            symbol = {'download': '\ue8a5', 'agents': G.CHAT}.get(row.kind, row.glyph)
            p.drawText(Rect(r.left()+12, center-12, 23, 24), Qt.AlignmentFlag.AlignCenter, symbol)
            right = r.right()-16
            if r.width() >= 208:
                p.setFont(icon_font(10))
                p.setPen(theme.text(.8 if focus else .44))
                p.drawText(Rect(right-10, center-10, 12, 20), Qt.AlignmentFlag.AlignCenter, '\ue76c')
                right -= 18
            def text(x, cy, w, value, sz, col, weight=W.Medium):
                if w > 8:
                    p.setPen(col)
                    p.setFont(ui_font(sz, weight))
                    label = p.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, int(w))
                    p.drawText(Rect(x, cy-10, w, 20), Qt.AlignmentFlag.AlignVCenter, label)
            label_w = min(r.width()*.39, ui_metrics(11, W.DemiBold).horizontalAdvance(row.label)+2) if row.label else 0
            if label_w:
                if any(ch.isdigit() for ch in row.label):
                    self.fx.digits.draw(p,('job',row.kind,round(r.y())),Rect(right-label_w-9,center-10,label_w+9,20),
                                        row.label,11,row.color,self.animate,self._now)
                else:
                    text(right-label_w, center, label_w, row.label, 11, row.color, W.DemiBold)
            left, w = r.left()+40, right-label_w-10-(r.left()+40)
            for j, value in enumerate(plan.lines):
                text(left,center+(j-(len(plan.lines)-1)/2)*18,w,value,12,theme.text(),W.DemiBold)
            p.restore()
        p.restore()

    def paint_rail(self, p, body):
        if not self.primary or not self.rail:
            return
        p.save()
        p.setOpacity(clamp(self.morph.x,0.,1.)*(1.-.48*smooth(self.sheet.height()/40.)))
        x, w = body.left()+21, body.width()-42
        inset = 2.5*(1.-smooth(self.sheet.height()/ROW))
        y = body.top()+inset if self.above else body.bottom()-inset
        color = self.handoff.color(self._now,self.primary.color)
        t = time.monotonic()-self.since if self.animate else 0.
        p.setPen(pen(alpha(color, .14), 1.))
        p.drawLine(Pt(x,y), Pt(x+w,y))
        if self.fraction is not None:
            p.setPen(pen(alpha(color, .85), 1.3))
            p.drawLine(Pt(x,y), Pt(x+w*self.fraction,y))
        elif self.primary.tone in ('success','warning'):
            intensity = .56+.16*math.cos(3*t) if self.primary.tone == 'warning' else .84-.52*smooth(t/1.8)
            p.setPen(pen(alpha(color, intensity), 1.2))
            p.drawLine(Pt(x,y), Pt(x+w,y))
        else:
            # 不确定总大小时只画一束软光，绝不模拟完成比例。
            head = (t/3.8+.16)%1 if self.animate else .5
            span = min(72., w*.32)
            p.setClipRect(Rect(x,y-3,w,6), Qt.ClipOperation.IntersectClip)
            for offset in (-1,0,1):
                u = x+w*(head+offset)
                if u+span < x or u-span > x+w:
                    continue
                g = QtGui.QLinearGradient(u-span,y,u+span*.4,y)
                for stop, opacity in ((0.,0.),(.62,.53),(.76,.96),(1.,0.)):
                    g.setColorAt(stop, alpha(color,opacity))
                p.fillRect(Rect(u-span,y-.65,span*1.4,1.3),g)
        p.restore()

    def paint_slot(self, p, rect, opacity, bars=None, ink=None):
        """下载箭头的四条笔画与频谱一一对应，其他类型在原位置交接。"""
        if not self.primary:
            return
        self.slot = Rect(0,0,30,min(32.,rect.height()))
        self.slot.moveCenter(rect.center())
        row = self.primary
        k = clamp(self.morph.x,0.,1.)
        t = time.monotonic()-self.since if self.animate else 0.
        p.save()
        p.translate(rect.center())
        if self.glow:
            pool(p, Pt(), 18., row.color, k*(.24 if self.hover else .1)*opacity)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if row.kind in ('download','transfer') and row.glyph == G.DOWN and self.count == 1:
            p.setOpacity(opacity if bars else opacity*k)
            shift = math.sin(t*3.5)*.85 if self.animate else 0.
            targets = [(-5.,-1.,0.,4.),(0.,-8.,0.,4.),(5.,-1.,0.,4.),(-6.,8.,6.,8.)]
            for j, coords in enumerate(targets):
                x = (j-1.5)*7
                h = .4+7*bars[j] if bars else 0.
                a = k if bars else 1.
                p.setPen(pen(mix(ink or row.color,row.color,a),lerp(3.6,1.8,a)))
                x1,y1,x2,y2 = (lerp(start,end,a) for start,end in zip((x,-h,x,h),coords))
                dy = shift*a if j != 3 else 0.
                p.drawLine(Pt(x1,y1+dy),Pt(x2,y2+dy))
        else:
            if bars and k < 1:
                p.setOpacity(opacity*(1-k))
                p.setPen(pen(ink,3.6))
                for j, value in enumerate(bars):
                    x, h = (j-1.5)*7, (.4+7*value)*(1-k)
                    p.drawLine(Pt(x,-h), Pt(x,h))
            p.setOpacity(opacity*k)
            p.scale(.7+.3*k,.7+.3*k)
            p.setPen(pen(row.color,1.7))
            if self.count > 1:
                p.setFont(ui_font(11,W.DemiBold))
                p.drawText(Rect(-12,-10,24,20), Qt.AlignmentFlag.AlignCenter, str(min(self.count,99)))
                p.drawArc(Rect(-10,-10,20,20),int(-t*900),235*16)
            elif row.glyph == G.CHECK:
                f = smooth(t/.26) if self.animate else 1.
                p.drawLine(Pt(-7,0), Pt(-7+5*min(1.,3*f),5*min(1.,3*f)))
                if f > 1/3:
                    p.drawLine(Pt(-2,5),Pt(-2+9*(1.5*f-.5),5-10*(1.5*f-.5)))
            elif row.kind == 'agents' and row.tone == 'info':
                angle = int(t*1080)%5760
                for phase in (0,2880):
                    p.drawArc(Rect(-8,-8,16,16),phase-angle,1880)
                p.setBrush(row.color)
                p.drawEllipse(Pt(),1.,1.)
            elif self.fraction is not None:
                p.setPen(pen(alpha(row.color, .24), 1.6))
                p.drawEllipse(Pt(), 9., 9.)
                p.setPen(pen(row.color, 1.8))
                p.drawArc(Rect(-9,-9,18,18),90*16,-round(self.fraction*5760))
                if row.glyph == G.PAUSE:
                    for x in (-2,2):
                        p.drawLine(Pt(x,-3),Pt(x,3))
                else:
                    p.drawPolyline([Pt(0,-4),Pt(),Pt(3,1.5)])
            elif row.kind == 'mail':
                p.drawRoundedRect(Rect(-8,-5,16,11),2,2)
                flap = 2.-6.*math.sin(math.pi*smooth(t/.65))
                p.drawPolyline([Pt(-7,-4), Pt(0,flap), Pt(7,-4)])
            else:
                p.setFont(icon_font(16))
                p.drawText(Rect(-12,-12,24,24),Qt.AlignmentFlag.AlignCenter,row.glyph)
        p.restore()
