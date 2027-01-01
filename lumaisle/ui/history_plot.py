"""系统趋势图。横轴按采样点排列，不用插值替换真实读数。"""
from __future__ import annotations

import math

from PySide6 import QtCore, QtGui, QtWidgets

from .anim import clamp
from .horizon import ink
from .theme import W, theme, ui_font
from .widgets import fmt_bytes, painter

Qt = QtCore.Qt
Point, Rect = QtCore.QPointF, QtCore.QRectF


def trend_path(points):
    """等间距样本的单调 Hermite 曲线，转向处切线归零，不制造额外峰值。"""
    path = QtGui.QPainterPath()
    if not points:
        return path
    path.moveTo(points[0])
    dy = [b.y() - a.y() for a, b in zip(points, points[1:])]
    slopes = [0.0]
    for a, b in zip(dy, dy[1:]):
        slopes.append(2 * a * b / (a + b) if a * b > 0 else 0.0)
    slopes.append(0.0)
    for j, (a, b) in enumerate(zip(points, points[1:])):
        dx = (b.x() - a.x()) / 3
        path.cubicTo(a.x()+dx, a.y()+slopes[j]/3, b.x()-dx, b.y()-slopes[j+1]/3, b.x(), b.y())
    return path


class HistoryPlot(QtWidgets.QWidget):
    """只在数据、尺寸、主题或 DPR 变化时栅格化底图；悬停只叠加标尺。"""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(113)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName('历史采样，使用左右方向键查看读数')
        self.values = []
        self.limit = 60
        self.compare = []
        self._series_key = 'cpu'
        self._key = None
        self._index = None
        self._points = []
        theme.changed.connect(self.update)

    def set_series(self, metric, values, compare=()):
        other = list(compare)[-self.limit:]
        if self.compare != other:
            self.compare = other
            self._key = None
            self.update()
        samples = [max(0., float(v)) for v in values if v is not None and math.isfinite(v)][-self.limit:]
        if self._series_key == metric and self.values == samples:
            return
        if metric != self._series_key or not samples:
            self._index = None
        elif self._index is not None:
            self._index = min(self._index, len(samples)-1)
        self._series_key, self.values = metric, samples
        self._key = None
        self.update()

    def _label(self, value):
        return fmt_bytes(value, True) if self._series_key == 'net_down' else f'{value:.0f}%'

    def _area(self):
        return Rect(6, 9, max(1, self.width() - 12), self.height() - 36)

    def _draw_series(self, p):
        r = self._area()
        values = self.values
        self._points = []
        if not values:
            p.setFont(ui_font(12))
            p.setPen(theme.text2())
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, '暂无可用的趋势数据')
            return
        n = len(values)
        network = self._series_key == 'net_down'
        peak = max(values)
        ceiling = max(1024, max(peak,max(self.compare,default=0)) * 1.12) if network else 100
        color = theme.accent_text()
        p.setPen(QtGui.QPen(theme.text(.13), 1, Qt.PenStyle.DotLine))
        for j in range(3):
            y = r.top() + r.height() * j / 2
            p.drawLine(Point(r.left(), y), Point(r.right(), y))
        self._points = [Point(r.right() - (n-1-j)*r.width()/max(1, n-1),
                              r.bottom() - r.height()*min(1., value/ceiling)) for j, value in enumerate(values)]
        if len(self.compare)>1:
            data = self.compare[-n:]
            points = [Point(r.right()-(len(data)-1-j)*r.width()/max(1,n-1),
                             r.bottom()-r.height()*min(1.,v/ceiling)) for j,v in enumerate(data)]
            p.strokePath(trend_path(points),QtGui.QPen(theme.text(.48),1.35,Qt.PenStyle.DashLine))
        # 保留真实读数与标尺；长窗口按屏幕宽度对线形进行低通，浅色包络仍呈现瞬时峰值。
        line_points = self._points
        if n>r.width()/2:
            stride=max(2,math.ceil(n/(r.width()/3)))
            line_points=[]
            p.setPen(QtGui.QPen(ink(color,55),2))
            for first in range(0,n,stride):
                bucket=self._points[first:first+stride]
                x=(bucket[0].x()+bucket[-1].x())/2
                ys=[pt.y() for pt in bucket]
                p.drawLine(Point(x,min(ys)),Point(x,max(ys)))
                line_points.append(Point(x,sum(ys)/len(ys)))
            line_points[0],line_points[-1]=self._points[0],self._points[-1]
        path = trend_path(line_points)
        if n > 1:
            fill = QtGui.QPainterPath(path)
            fill.lineTo(r.bottomRight())
            fill.lineTo(r.bottomLeft())
            fill.closeSubpath()
            fade = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
            fade.setColorAt(0, ink(color, 94 if theme.dark else 74))
            fade.setColorAt(.65, ink(color, 36))
            fade.setColorAt(1, ink(color, 4))
            p.fillPath(fill, fade)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for width, tone in [(5, ink(color, 20)), (2, color)]:
                p.setPen(QtGui.QPen(tone, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                    Qt.PenJoinStyle.RoundJoin))
                p.drawPath(path)
        end = self._points[-1]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink(color, 56))
        p.drawEllipse(end, 6, 6)
        p.setBrush(color)
        p.drawEllipse(end, 3.4, 3.4)
        p.setFont(ui_font(11, W.Medium))
        p.setPen(theme.text2())
        bounds = Rect(r.left(), r.bottom()+9, r.width(), 18)
        p.drawText(bounds, Qt.AlignmentFlag.AlignVCenter, f'最近 {n} 次采样')
        peak_text = f'峰值 {self._label(peak)}'
        if self.width() >= 370:
            peak_text = f'均值 {self._label(sum(values)/n)}     /     {peak_text}'
        p.drawText(bounds, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, peak_text)

    def paintEvent(self, event):
        p = painter(self)
        key = (self.size(), self.devicePixelRatioF(), theme.pal_name, theme.accent.name())
        if self._key != key:
            self._chart = QtGui.QPixmap(self.size() * key[1])
            self._chart.setDevicePixelRatio(key[1])
            self._chart.fill(Qt.GlobalColor.transparent)
            layer = painter(self._chart)
            self._draw_series(layer)
            layer.end()
            self._key = key
        p.drawPixmap(0, 0, self._chart)
        if self._index is None or not self._points:
            return
        pos = self._points[self._index]
        r = self._area()
        p.setPen(QtGui.QPen(ink(theme.accent, 145), 1, Qt.PenStyle.DashLine))
        p.drawLine(Point(pos.x(), r.top()), Point(pos.x(), r.bottom()))
        p.setPen(QtGui.QPen(theme.accent, 2))
        p.setBrush(theme.on_fg())
        p.drawEllipse(pos, 4, 4)
        p.setFont(ui_font(11, W.DemiBold))
        offset = len(self.values)-1-self._index
        name = f'前 {offset} 次' if offset else '最新'
        label = f'{name}   {self._label(self.values[self._index])}'
        width = p.fontMetrics().horizontalAdvance(label)+20
        left = pos.x()+10 if pos.x()+width+10 < r.right() else pos.x()-width-10
        box = Rect(max(0., left), clamp(pos.y()-12, r.top(), r.bottom()-24), width, 24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.accent)
        p.drawRoundedRect(box, 9, 9)
        p.setPen(theme.on_fg())
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)

    def mouseMoveEvent(self, event):
        if self.values:
            r = self._area()
            x = clamp((event.position().x() - r.left()) / r.width(), 0., 1.)
            index = round(x * (len(self.values)-1))
            if self._index != index:
                self._index = index
                self.update()

    def keyPressEvent(self, event):
        if self.values and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End):
            end = len(self.values)-1
            current = end if self._index is None else self._index
            self._index = {Qt.Key.Key_Left: max(current-1, 0), Qt.Key.Key_Right: min(current+1, end),
                           Qt.Key.Key_Home: 0, Qt.Key.Key_End: end}[event.key()]
            self.update()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self.values:
            self._index = len(self.values)-1
            self.update()

    def focusOutEvent(self, event):
        self._index = None
        self.update()
        super().focusOutEvent(event)

    def leaveEvent(self, event):
        self._index = None
        self.update()
        super().leaveEvent(event)
