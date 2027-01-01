"""潮讯：桌面提醒的优先级、聚合、隐私与专注策略。仅保存本次运行的短队列。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import math
import time

from ..core.config import cfg
from .reading import ReadingClock, duration_for, plain

GROUPS = {'agents':'Agent 任务', 'mail':'邮件', 'message':'聊天与系统消息', 'download':'下载与传输',
          'network':'网络与代理', 'device':'无线设备与电量', 'controls':'音量、亮度与系统控制',
          'timer':'倒计时与专注', 'tools':'翻译、学习与中转', 'update':'版本与热修复',
          'error':'服务异常', 'weather':'天气变化', 'stock':'行情', 'power':'电源与电池',
          'storage':'移动存储与磁盘空间', 'display':'显示器', 'resource':'持续高负载',
          'keyboard':'锁定键', 'track':'切歌', 'reminder':'本地提醒'}
FAMILY = {'quick':'tools','stream':'tools','transfer':'download','filecopy':'download','proxy':'network', 'wifi':'network','volume':'controls','brightness':'controls','audio':'controls',
          'record':'controls','capture':'controls','mic':'controls','learn':'tools','stash':'tools',
          'translate':'tools','focus':'timer','hotfix':'update','lyrics':'error','power_mode':'power'}
SENSITIVE = {'mail','agents','message','download','translate','capture','stash','learn','reminder',
             'network','proxy','wifi','storage','track','lyrics','error','device','audio','stock','transfer','filecopy','quick','display','stream'}
BATCH = {'message','mail','download','agents','device','stash'}


def enabled(source):
    if source == 'privacy':
        return bool(cfg.get('privacy.popup',True))
    group = FAMILY.get(source, source)
    return bool(cfg.get('signals.enabled',True) and cfg.get('signals.'+group,group not in ('keyboard','track')))


meeting = False

def protected(items):
    return bool(meeting or cfg.get('public.pause',False) or cfg.get('signals.hide',False) or (cfg.get('signals.mask_screen',True)
                and any(x.get('kind')=='screen' for x in items)))


@dataclass(frozen=True)
class Badge:
    glyph: str
    label: str
    detail: str
    route: tuple
    tone: str = 'info'
    live: bool = False
    source: str = ''
    body: str = ''
    actions: tuple = ()
    value: float | None = None
    started: float | None = None
    count: int = 1
    samples: tuple = ()
    image: object = None
    payload: object = None
    masked: bool = False
    important: bool = False

    @property
    def priority(self):
        if self.source == 'privacy':
            return 0
        if self.important or self.tone=='error' or self.source=='agents' and self.tone=='warning':
            return 1
        if self.source in ('mic','audio','capture','record','timer','reminder','power_mode'):
            return 2
        if self.source in ('weather','stock','track','keyboard','learn','stash','update','hotfix'):
            return 4
        return 3

    def redact(self):
        if self.masked or self.source not in SENSITIVE:
            return self
        group = FAMILY.get(self.source,self.source)
        title = GROUPS.get(group,'光屿')
        return Badge(self.glyph, title, '内容已隐藏', ('@close',None), self.tone, source=self.source,
                     body='敏感内容已隐藏，请稍后到对应页面查看。', masked=True, important=self.important)


@dataclass
class Pending:
    badge: Badge
    seconds: float
    when: float
    remaining: float | None = None


def merged(first, last):
    if first.masked or last.masked:
        return last.redact()
    if last.source not in BATCH or last.priority < 2:
        return last
    labels = {'agents':'任务已完成','mail':'新邮件','message':'新消息','download':'下载完成',
              'device':'设备动态','stash':'中转站'}
    pages = {'agents':'agents','mail':'msg','message':'msg','download':'msg','device':'devices','stash':'clip'}
    def excerpt(b):
        value = plain(b.body or b.detail or b.label)
        if b.source=='mail' and b.route[0]=='@notice':
            sender = b.route[1][2][0].get('from')
            if sender:
                value = f'{sender} · {value}'
        return value[:110]
    recent = (*first.samples, excerpt(last)) if first.samples else (excerpt(first),excerpt(last))
    count = first.count+last.count
    target = (pages[last.source], {'download':'downloads','mail':'mail','stash':'files'}.get(last.source))
    return replace(last, count=count, samples=recent[-3:], label=f'{count} 条 · {labels[last.source]}',
                   detail=labels[last.source], body='\n'.join('· '+s for s in recent[-3:]),
                   route=target, actions=(),payload=None,image=None,value=None)


class SignalFeed:
    def __init__(self):
        self.queue = []
        self.current = None
        self.clock = ReadingClock()
        self.last_post = 0.
        self.silent = Counter()
        self._last_cue = {}

    def dismiss(self):
        self.current = None

    def clear_feed(self):
        self.queue.clear()
        self.current = None

    def discard(self, source):
        self.queue[:] = [q for q in self.queue if q.badge.source != source]
        if self.current and self.current.source == source:
            self.dismiss()

    def redact(self):
        if self.current:
            self.current = self.current.redact()
        for q in self.queue:
            q.badge = q.badge.redact()

    def cue(self, island, name):
        if not name or island._fs_hidden or (name != 'privacy' and (island._notice_key == 'privacy_notice' or self.current and self.current.source=='privacy')):
            return
        now = time.monotonic()
        if now-self._last_cue.get(name,-10) > .7:
            self._last_cue[name] = now
            island.cues.play(name,quiet=island.quiet)

    def submit(self, badge, seconds, now=None):
        now = time.monotonic() if now is None else now
        current = self.current
        source = badge.source
        merge = (cfg.get('signals.merge',True) and cfg.get('reading.mode')!='manual' and source in BATCH and badge.priority>=2 and not (source=='stash' and badge.actions))
        if current and current.source==source and source in ('privacy','proxy','wifi','keyboard','power_mode','track','transfer','filecopy','stream') and (source in ('privacy','filecopy','stream') or not self.clock.paused):
            self.current = badge
            self.last_post = now
            self.clock.start(now,duration_for(badge.body or badge.detail,seconds))
            return
        if merge and current and not (source=='stash' and current.actions) and current.source==source and now-self.last_post<4 and not self.clock.paused and math.isfinite(self.clock.left) and current.priority>=2:
            self.current = merged(current,badge)
            self.clock.start(now,duration_for(self.current.body,seconds))
            self.last_post = now
            return
        if merge or source in ('privacy','proxy','keyboard','track','wifi','transfer','filecopy','stream'):
            for entry in reversed(self.queue):
                if source=='stash' and entry.badge.actions:continue
                if entry.remaining is None and entry.badge.source==source and entry.badge.priority==badge.priority and now-entry.when<4:
                    entry.badge = merged(entry.badge,badge)
                    entry.when = now
                    return
        if current and badge.priority < current.priority and (badge.priority==0 or
                (badge.priority==1 and not self.clock.paused and math.isfinite(self.clock.left))):
            self.queue.insert(0,Pending(current,seconds,now,self.clock.left))
            self.current = None
        self.queue.append(Pending(badge,seconds,now))
        self.queue.sort(key=lambda e:e.badge.priority)
        del self.queue[16:]

    def advance(self, now, reading, manual, text):
        if self.current and not enabled(self.current.source):
            self.dismiss()
        if self.current:
            if not manual and math.isinf(self.clock.left):
                self.clock.start(now,5.)
            if self.clock.expired(now,reading):
                self.dismiss()
        while not self.current and self.queue:
            entry = self.queue.pop(0)
            if not enabled(entry.badge.source):
                continue
            if now-entry.when>90 and entry.badge.priority>1 and entry.remaining is None and cfg.get('reading.mode')!='manual':
                continue
            self.current = entry.badge
            self.last_post = entry.when
            duration = (max(1.5,entry.remaining) if entry.remaining is not None else
                        duration_for(text(entry.badge), entry.seconds, manual=manual))
            self.clock.start(now,duration)
