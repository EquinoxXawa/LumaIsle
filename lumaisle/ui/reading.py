"""舒展：通知文本、阅读时间及固定终态排版。只缓存当前可见通知，不持久化内容。"""
from __future__ import annotations

from pathlib import PureWindowsPath
import math

from PySide6 import QtCore, QtGui

from ..core.config import cfg
from ..services.session_events import result_excerpt
from .signal_layout import layout
from .theme import W, ui_font, ui_metrics

Qt, Rect = QtCore.Qt, QtCore.QRectF
READ_MODES = ('smart', 'fixed', 'manual')
GENERIC = {'本轮任务已完成', '任务已完成', '等待你的回答', '等待你的确认', '正在执行任务', '等待你的处理'}


def plain(text):
    return ' '.join(str(text or '').split())


def agent_copy(info, need=False, preview=True):
    """只用当前轮次可信字段。会话标题不是本轮问题，更不能冒充答复。"""
    provider = plain(info.get('provider')) or '本机 Agent'
    if not preview:
        return provider, ''
    project = PureWindowsPath(str(info.get('cwd') or '')).name
    project = result_excerpt(project)
    source = provider + ('  ·  '+project if project and project != provider else '')
    for key in ('result', 'summary', 'turn_summary', 'task'):
        value = result_excerpt(info.get(key))
        if value and value not in GENERIC:
            return source, value
    fallback = '请返回会话查看待确认事项。' if need else '已完成，未收到本轮结果摘要。'
    if not project and not info.get('provider'):
        source = result_excerpt(info.get('title')) or source
    return source, fallback


def duration_for(text, fixed, *, manual=True):
    mode = cfg.get('reading.mode', 'smart')
    if mode == 'manual' and manual:
        return math.inf
    if mode != 'smart':
        return max(.8, float(fixed))
    n = len(plain(text))
    return next(seconds for cap, seconds in ((15,3), (40,5), (80,7), (150,10), (math.inf,12)) if n <= cap)


class ReadingClock:
    """两种提醒共用：暂停不耗时，读完移出后留足 1.5 秒，手动关闭不超时。"""
    def __init__(self):
        self.start(0., 0.)

    def start(self, now, seconds):
        self.duration = self.left = seconds
        self._scale = 1.
        self.last = now
        self.paused = False

    def expired(self, now, reading):
        if self.paused and not reading and math.isfinite(self.left):
            self._scale = self.fraction or 0.
            self.duration = self.left = 1.5
        elif not reading:
            self.left = max(0., self.left-max(0., now-self.last))
        self.paused = reading
        self.last = now
        return not reading and self.left <= 0.

    @property
    def fraction(self):
        if not self.duration or not math.isfinite(self.duration):
            return None
        return self._scale * min(1., self.left/self.duration)


def wrap(text, width, limit, px=13, weight=W.Medium, *, filename=False):
    """按字形换行；Qt 返回的是 UTF-16 偏移。只有最后一行允许省略。"""
    if not text or limit < 1:
        return ()
    width = max(1, int(width))
    text = str(text).strip().replace('\r', '')
    if filename:
        text = PureWindowsPath(text).name or text
    text = text.replace('\n', '\u2028')
    raw = text.encode('utf-16-le', 'replace')
    layout = QtGui.QTextLayout(text, ui_font(px, weight))
    opt = QtGui.QTextOption()
    opt.setWrapMode(QtGui.QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(opt)
    layout.beginLayout()
    output = []
    try:
        while len(output) < limit:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            lo, hi = line.textStart()*2, (line.textStart()+line.textLength())*2
            value = raw[lo:hi].decode('utf-16-le').strip()
            if len(output) == limit-1 and hi < len(raw):
                rest = plain(raw[lo:].decode('utf-16-le'))
                metrics = ui_metrics(px, weight)
                if filename:
                    value = metrics.elidedText(rest, Qt.TextElideMode.ElideMiddle, width)
                else:
                    value = metrics.elidedText(rest, Qt.TextElideMode.ElideRight, width)
            output.append(value)
    finally:
        layout.endLayout()
    return tuple(output)


def preferred_width(text):
    fm = ui_metrics(13, W.Medium)
    parts = str(text).splitlines()
    lengths = [fm.horizontalAdvance(s) for s in parts]
    width = sum(lengths)
    # 混排歌名、英文字幕和文件名能完整放一行时，避免只剩一个词掉到下一行。
    if 1 <= len(lengths) <= 2 and max(lengths) <= 440:
        return max(320, max(lengths)+80)
    if width <= 318:
        return max(320, width+46)
    if width <= 790:
        return min(440, max(380, width//2+48))
    if width <= 1390:
        return min(520, max(460, width//3+54))
    return min(580, max(520, width//4+52))


def plan_for(row, width, hovered, notice):
    return layout(row,width,hovered,notice,wrap)
