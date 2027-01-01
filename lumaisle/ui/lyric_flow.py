# -*- coding: utf-8 -*-
"""双形态共用的歌词排版、时间轴与流光绘制。所有坐标使用 Qt 逻辑像素。"""
from __future__ import annotations

import math
import re
import time
from bisect import bisect_right
from functools import lru_cache

from PySide6 import QtCore, QtGui

from .anim import Motion, clamp, smooth
from .theme import W, readable_accent, theme, ui_font, ui_metrics

Qt = QtCore.Qt
Rect = QtCore.QRectF
Point = QtCore.QPointF
Color = QtGui.QColor


def mix(a, b, t):
    return Color.fromRgbF(*(x + (y-x)*t for x, y in zip(a.getRgbF(), b.getRgbF())))


def alpha(color, value):
    c = Color(color)
    c.setAlphaF(clamp(value, 0., 1.))
    return c


def pool(p, center, radius, color, opacity):
    g = QtGui.QRadialGradient(center, radius)
    g.setColorAt(0, alpha(color, opacity))
    g.setColorAt(1, alpha(color, 0))
    p.fillRect(Rect(center.x()-radius, center.y()-radius, radius*2, radius*2), g)


class CoverLight:
    """只在换封面时取样。淡入时可被下一次换歌接管。"""
    def __init__(self):
        self.old = self.new = None
        self.start = -1.

    def set(self, cover):
        self.old = self.color()
        self.start = time.monotonic()
        self.new = None
        if cover is None or cover.isNull():
            return
        img = cover.toImage().scaled(8, 8, Qt.AspectRatioMode.IgnoreAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
        pixels = [img.pixelColor(x, y) for x in range(8) for y in range(8)]
        # 取有色中间调的代表色，不让黑边、白字或单个高饱和像素主导。
        bins = {}
        for c in pixels:
            if c.alpha() > 160 and c.hslSaturationF() > .22 and .13 < c.lightnessF() < .9:
                bins.setdefault(int(c.hslHueF()*12), []).append(c)
        if bins:
            group = max(bins.values(), key=len)
            if len(group) >= 3:
                self.new = Color.fromRgbF(*(sum(v)/len(group) for v in zip(*(c.getRgbF() for c in group))))

    def color(self):
        t = 1. if Motion.reduced else smooth((time.monotonic()-self.start)/.6)
        return mix(self.old or theme.accent, self.new or theme.accent, t)

    def ink(self):
        return readable_accent(mix(theme.accent_text(), self.color(), .26), theme.tint())


@lru_cache(maxsize=384)
def width(text, px, weight=W.DemiBold):
    return QtGui.QFontMetricsF(ui_font(px, weight)).horizontalAdvance(text)


def line_duration(lyrics, i):
    if 0 <= i < len(lyrics.times)-1:
        return max(.05, lyrics.times[i+1] - lyrics.times[i])
    return 6.


def transition(lyrics, i):
    return clamp(line_duration(lyrics, i)*.34, .09, .26)


@lru_cache(maxsize=96)
def _timeline(text, px, words):
    # 宽度以整行 shaping 为准。Qt 的 cursorToX 使用 UTF-16 单元，不是 Python 字符下标。
    raw = ''.join(w[2] for w in words)
    if not words or raw.strip() != text or len(text) > 2048:
        return None
    layout = QtGui.QTextLayout(text, ui_font(px, W.DemiBold))
    layout.beginLayout()
    row = layout.createLine()
    layout.endLayout()
    if not row.isValid():
        return None
    utf16 = [0]
    for ch in text:
        utf16.append(utf16[-1]+1+(ord(ch) > 65535))

    def x(index):
        return row.cursorToX(utf16[max(0, min(index, len(text)))])[0]

    bounds = {}
    for match in re.finditer(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*", text):
        for j in range(*match.span()):
            bounds[j] = match.span()
    offset = len(raw.lstrip())-len(raw)
    spans = []
    for start, end, token in words:
        stop = offset + len(token)
        if end is None or (spans and start < spans[-1][0]):
            return None
        a, b = x(offset), x(stop)
        if b < a:  # 双向排版仅做整行着色，绝不拆字重排。
            return None
        spans.append((start, max(start+.02, end), a, b, offset, stop))
        offset = stop
    # 英文若按字母标时，保留每个时间戳，但抬起的是整个单词。
    groups = {}
    interrupted = set()
    for start, end, _, _, i, j in spans:
        word = bounds.get(i)
        if word and j <= word[1]:
            if word in groups and start - groups[word][1] > .15:
                interrupted.add(word)  # 显式收音后留白，不能仍在做整词抬升
            groups[word] = (groups.get(word, (start,))[0], end)
    times, geometry = [], []
    for start, end, a, b, i, j in spans:
        word = bounds.get(i)
        if word and j <= word[1] and word not in interrupted:
            lift = (*groups[word], x(word[0]), x(word[1]))
        else:
            lift = (start, end, a, b)
        times.append(start)
        geometry.append((start, end, a, b, lift))
    return times, geometry


def cursor(lyrics, idx, pos, px):
    """返回光带的横坐标与当前词的抬升范围。普通 LRC 只提供整行时间。"""
    text = lyrics.lines[idx]
    full = width(text, px)
    words = lyrics.words
    timed = _timeline(text, px, tuple(words[idx])) if words and idx < len(words) else None
    if not timed:
        k = clamp((pos-lyrics.times[idx])/line_duration(lyrics, idx), 0., 1.)
        return full*k, None
    times, geometry = timed
    n = bisect_right(times, pos)-1
    if n < 0:
        return 0., None
    t0, t1, a, b, (start, end, left, right) = geometry[n]
    k = clamp((pos-t0)/(t1-t0), 0., 1.)
    lift = math.sin(math.pi*clamp((pos-start)/(end-start), 0., 1.))
    return a+(b-a)*k, (left, right, lift) if lift > .02 else None


def follow(full, available, head, *, animate=True):
    """在中间跟随光带；起止端留驻。位置完全由播放时间决定，不循环。"""
    if full <= available:
        return (available-full)/2
    offset = clamp(head-available*.5, 0., full-available)
    if Motion.reduced or not animate:
        step = max(1., available-12)
        offset = min(full-available, int(max(0, head-4)/step)*step)
    return -offset


def draw_line(p, box, lyrics, idx, pos, px, ink, *, karaoke=True, opacity=1., reading=False, animate=True):
    text = lyrics.lines[idx]
    if not text or box.width() < 10 or opacity <= .001:
        return
    full = width(text, px)
    head, lift = cursor(lyrics, idx, pos, px)
    if reading:
        head = 0.
    x = box.left()+follow(full, box.width(), head, animate=animate)
    if not animate:
        lift = None
    fm = ui_metrics(px, W.DemiBold)
    y = box.center().y()+(fm.ascent()-fm.descent())*.5
    p.save()
    p.setOpacity(p.opacity()*clamp(opacity, 0., 1.))
    p.setClipRect(box, Qt.ClipOperation.IntersectClip)
    p.setFont(ui_font(px, W.DemiBold))
    # 只画一次整行渐变，溢出时把两端羽化也合到同一支画笔中。
    left, right = box.left(), box.right()
    center = x+head
    feather = min(18., box.width()*.12)
    front = min(22., px*.94)
    live = karaoke and not reading
    base = theme.text(.86 if live else 1.)
    shine = mix(ink, theme.text(), .68)
    if live and lift and not Motion.reduced:
        # 正在发声的词有一小片局部光，不生成全屏模糊层。
        p.save()
        p.translate(center, box.center().y())
        p.scale(1.7, 1.)
        pool(p, Point(), min(px, box.height()*.49), ink, lift[2]*.16)
        p.restore()
    stops = {left, right, left+feather, right-feather}
    if live:
        stops.update((center-front, center, center+front*.58))
    g = QtGui.QLinearGradient(left, 0, right, 0)
    for xx in sorted(stops):
        if not left <= xx <= right:
            continue
        color = ink if reading else base
        if live and head > 0:
            if head >= full-.1 or xx <= center-front:
                color = ink
            elif xx <= center:
                color = mix(ink, shine, (xx-center+front)/front)
            elif xx < center+front*.58:
                color = mix(shine, base, (xx-center)/(front*.58))
        if (xx == left and x < left-.5) or (xx == right and x+full > right+.5):
            color = alpha(color, 0.)
        # 弹簧产生的非整数宽度可使 (right-left)/width 略大于 1。
        g.setColorAt(clamp((xx-left)/box.width(), 0., 1.), color)
    p.setPen(QtGui.QPen(QtGui.QBrush(g), 1.))
    if live and lift and not Motion.reduced and lift[1]-lift[0] > 1:
        a, b, amount = lift
        a, b = x+a, x+b
        # 只移动当前词，使用同一排版的分区裁切，保留连字、字距与组合字符。
        p.save()
        clip = QtGui.QRegion(box.toAlignedRect()).subtracted(QtGui.QRegion(
            QtCore.QRect(round(a), int(box.top())-1, round(b)-round(a), int(box.height())+3)))
        p.setClipRegion(clip, Qt.ClipOperation.IntersectClip)
        p.drawText(Point(x, y), text)
        p.restore()
        p.setClipRect(Rect(round(a), box.top(), round(b)-round(a), box.height()), Qt.ClipOperation.IntersectClip)
        p.drawText(Point(x, y-min(1.65, px*.075)*amount), text)
    else:
        p.drawText(Point(x, y), text)
    p.restore()
