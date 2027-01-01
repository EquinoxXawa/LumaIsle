"""跨页面的临时任务摘要。不持久化路径、会话或翻译内容。"""
from __future__ import annotations

from dataclasses import dataclass
import math
import time
from PySide6 import QtCore

from .theme import G
from .widgets import fmt_bytes


def task_key(item):
    return (item.get('provider'), item.get('sid') or item.get('session_id') or item.get('id')
            or (item.get('title'), item.get('cwd')))


@dataclass(frozen=True)
class Job:
    page: str
    key: object
    glyph: str
    title: str
    status: str
    chip: str
    tone: str = ''

    @property
    def route(self):
        return self.page, self.key


class WorkFeed(QtCore.QObject):
    changed = QtCore.Signal()
    elapsed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._parts = {}
        self._enabled = {'agents', 'msg', 'trans'}
        self.jobs = ()
        self.deadline = self.duration = 0.
        self.paused = 0.
        self.serial = 0
        self.timer = QtCore.QTimer(self, interval=1000)
        self.timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._count)

    def timer_fraction(self):
        if not self.deadline or not self.duration:
            return None
        left = self.paused or self.deadline-time.monotonic()
        return max(0., min(1., left/self.duration))

    def countdown(self, seconds):
        self.serial += 1
        self.duration = seconds
        self.paused = 0.
        self.deadline = time.monotonic()+seconds if seconds > 0 else 0.
        if self.deadline:
            self.timer.start()
        else:
            self.timer.stop()
        self._count()

    def extend(self, seconds):
        if not self.deadline or seconds<=0:
            return
        self.duration += seconds
        if self.paused:
            self.paused += seconds
        else:
            self.deadline += seconds
        self._count()

    def pause(self):
        if self.paused:
            self.deadline = time.monotonic()+self.paused
            self.paused = 0.
            self.timer.start()
            self._count()
        elif self.deadline:
            self.paused = max(0., self.deadline-time.monotonic())
            self.timer.stop()
            self._count()

    def _count(self):
        left = math.ceil(self.paused or self.deadline-time.monotonic())
        if left <= 0:
            elapsed = bool(self.deadline)
            self.deadline = 0.
            self.timer.stop()
            self._parts.pop('timer', None)
            self._publish()
            if elapsed:
                self.elapsed.emit()
            return
        text = '%02d:%02d' % divmod(left, 60)
        self._parts['timer'] = [Job('home', 'tasks', G.PAUSE if self.paused else '\uE916',
                                    '倒计时', ('暂停  ' if self.paused else '剩余  ')+text, text, 'info')]
        self._publish()

    def set_pages(self, keys):
        self._enabled = set(keys)
        self._publish()

    def _publish(self):
        jobs = tuple(job for group in ('need', 'trans', 'download', 'timer', 'working')
                     for job in self._parts.get(group, ()) if job.page in self._enabled)
        if jobs != self.jobs:
            self.jobs = jobs
            self.changed.emit()

    def agents(self, items):
        self._parts['need'] = []
        self._parts['working'] = []
        for d in items:
            state = d.get('status')
            if state not in ('need', 'working'):
                continue
            provider = str(d.get('provider') or '本机')
            need = state == 'need'
            label = '需确认' if need else '进行中'
            self._parts[state].append(Job('agents', task_key(d), G.CHAT, d.get('title') or provider,
                                          f'{provider}  ·  {label}', label, 'warning' if need else 'info'))
        self._publish()

    def downloads(self, active, recent):
        jobs = []
        for d in active:
            name = d.get('name') or '下载文件'
            size, rate = fmt_bytes(d.get('size', 0)), fmt_bytes(d.get('speed', 0), True)
            settling = d.get('settling')
            jobs.append(Job('msg', ('download', d.get('path') or name), G.DOWN, name,
                            f'正在保存   /   {size}' if settling else f'已下载 {size}   /   {rate}',
                            '保存中' if settling else rate, 'info'))
        self._parts['download'] = jobs
        self._publish()

    def translation(self, request, length):
        # -1 表示完成、失败或取消。过期请求无权移除新任务。
        if length < 0:
            current = self._parts.get('trans')
            if not current or current[0].key != request:
                return
            self._parts['trans'] = []
        else:
            status = f'已译 {length} 字' if length else '正在等待译文'
            self._parts['trans'] = [Job('trans', request, G.TRANSLATE, '文本翻译', status,
                                        f'{length} 字' if length else '翻译中')]
        self._publish()
