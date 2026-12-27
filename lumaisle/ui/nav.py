# -*- coding: utf-8 -*-
"""顶部导航：透明顶栏 + 图标组。

- 标签没有背景色和分割线，图标/文字直接落在玻璃上；
- 当前项展开显示文字，并加半透明白色圆角底；其余只留图标；
- 切换时每项宽度都由弹簧驱动（欠阻尼 -> 弹性缓动），底块跟着宽度一起流动；
- 长按空白处 -> drag_requested，用来拖动整个灵动岛。
"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui, QtWidgets

from .anim import Spring, clamp
from .theme import W, icon_font, theme, ui_font
from .widgets import IconButton, painter

Qt = QtCore.Qt

ICON_W = 34.0
GAP = 16.0
LONG_PRESS_MS = 380


class NavBar(QtWidgets.QWidget):
    changed = QtCore.Signal(str)
    drag_requested = QtCore.Signal(QtCore.QPoint)

    def __init__(self, items: list[tuple[str, str, str]], parent=None, height: int = 36):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setMouseTracking(True)
        self.font_ = ui_font(12.5, W.DemiBold)
        self.anchor_fn = None          # 返回第一个标签（主页）中心应对齐的 x（导航栏坐标），None = 整组居中
        self.badges: dict[str, int] = {}
        self.set_items(items, items[0][0])
        self._press_pos: QtCore.QPoint | None = None
        self._lp = QtCore.QTimer(self, singleShot=True, interval=LONG_PRESS_MS, timeout=self._long_press)
        self._t = QtCore.QTimer(self, interval=16, timeout=self._tick)
        self._t.setTimerType(Qt.TimerType.PreciseTimer)
        self._last = time.perf_counter()
        theme.changed.connect(self.update)

        # 右侧按钮（不属于图标组）
        self.extra = QtWidgets.QHBoxLayout()
        self.right_buttons: list[IconButton] = []

    def add_right_button(self, glyph: str, tip: str, cb) -> IconButton:
        b = IconButton(glyph, 30, 13, tip, self)
        b.clicked.connect(cb)
        self.right_buttons.append(b)
        self._place_right()
        return b

    def resizeEvent(self, e):
        self._place_right()

    def _place_right(self):
        x = self.width()
        for b in reversed(self.right_buttons):
            x -= b.width()
            b.move(x, (self.height() - b.height()) // 2)
            x -= 2

    # --- 状态 ---
    def keys(self) -> list[str]:
        return [k for k, _, _ in self.items]

    def set_items(self, items, current):
        self.items = items
        keys = self.keys()
        self.index = keys.index(current) if current in keys else 0
        fm = QtGui.QFontMetrics(self.font_)
        self.full_w = [ICON_W + fm.horizontalAdvance(label) + 46 for _, _, label in items]
        self.w = [Spring(ICON_W, 560, 0.98, 0.05) for _ in items]
        self.hover = [Spring(0, 560, 1.0, 0.01) for _ in items]
        # 所有图标固定等宽槽位：切页时不再“长变短/短变长”，间距始终一致
        for s in self.w:
            s.snap(ICON_W)
        self._hover_i = -1
        self.update()

    def set_current(self, key: str, emit: bool = False):
        keys = self.keys()
        if key not in keys:
            return
        i = keys.index(key)
        if i == self.index:
            return
        self.index = i
        # 只切换选中下划线与颜色，不改任何项的宽度/位置，避免图标挤压与跳跃
        self.update()
        if emit:
            self.changed.emit(key)

    def current(self) -> str:
        return self.items[self.index][0]

    def set_badge(self, key: str, n: int):
        if self.badges.get(key, 0) != n:
            self.badges[key] = n
            self.update()

    def _kick(self):
        if not self._t.isActive():
            self._last = time.perf_counter()
            self._t.start()

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, now - self._last)
        self._last = now
        rest = True
        for s in self.w + self.hover:
            s.step(dt)
            rest = rest and s.rest
        self.update()
        if rest:
            self._t.stop()

    def _rects(self, animated: bool = True) -> list[QtCore.QRectF]:
        """自适应顶栏布局：优先让当前项在播放器封面上方对齐；若空间不足
        （页面全开 / 标签较长 / 窗口较窄），自动改用居中压缩布局，保证
        每一项都留在导航栏内且互不重叠。"""
        # 始终使用固定等宽槽位，动画/点击命中/选中态布局完全一致
        widths = [ICON_W for _ in self.w]
        n = len(widths)
        if n == 0:
            return []
        right = sum(b.width() + 2 for b in self.right_buttons)
        h = self.height()
        margin = 2.0
        avail = max(20.0, self.width() - 2 * margin - right)
        ax = None
        if self.anchor_fn is not None:
            try:
                ax = self.anchor_fn()
            except Exception:  # noqa: BLE001
                ax = None
        left = None
        gap = GAP
        if ax is not None and n > 1:
            left = ax - widths[0] / 2
            end = self.width() - ax + widths[-1] / 2          # 与主页标签对称
            end = min(end, self.width() - right - margin)
            gap = (end - left - sum(widths)) / (n - 1)
            # 锚点只负责把第一项放在封面正上方；当最小间距仍放不下时，
            # 放弃锚点，整组居中压缩，避免旧实现里 floor gap 把尾巴顶出栏外。
            if gap < 4.0 or left < margin or (left + sum(widths) + gap * (n - 1)) > self.width() - right - margin:
                left = None
        if left is None:
            gap = min(GAP, max(4.0, (avail - sum(widths)) / (n - 1)) if n > 1 else 0.0)
            total = sum(widths) + gap * (n - 1)
            if total > avail:
                min_w = max(16.0, ICON_W * 0.55)
                # 先压缩宽度，再压间距；极端情况下也保证所有项完整可见
                target = max(sum(min_w for _ in widths), avail - gap * (n - 1))
                scale = target / max(1.0, sum(widths))
                widths = [max(min_w, w * scale) for w in widths]
                gap = max(2.0, min(GAP, (avail - sum(widths)) / (n - 1) if n > 1 else 0.0))
                total = sum(widths) + gap * (n - 1)
                if total > avail:
                    gap = 0.0
                    total = sum(widths)
                    if total > avail:
                        scale2 = avail / max(1.0, total)
                        widths = [w * scale2 for w in widths]
                        total = sum(widths)
            left = margin + right / 2.0 + (avail - total) / 2.0
            # With right buttons the group should use the free area ending before them.
            left = margin + (avail - total) / 2.0
        x = max(margin, left)
        out = []
        for w in widths:
            out.append(QtCore.QRectF(x, 2, w, h - 4))
            x += w + gap
        # Final safety clamp: if anything still spills, scale the whole group to fit.
        limit = self.width() - margin - right
        if out and out[-1].right() > limit + 0.01:
            total = out[-1].right() - out[0].left()
            scale = max(0.2, (limit - margin) / max(1.0, total))
            base = margin
            x = base
            out = []
            for w in widths:
                w2 = max(8.0, w * scale)
                out.append(QtCore.QRectF(x, 2, w2, h - 4))
                x += w2 + gap * scale
        return out

    def _hit(self, pos: QtCore.QPointF) -> int:
        rects = self._rects(animated=False)
        for i, r in enumerate(rects):
            if r.contains(pos):
                return i
        # 给快速点击留 4px 水平容差，取最近的一项
        best, dist = -1, 4.0
        for i, r in enumerate(rects):
            dx = max(r.left() - pos.x(), 0.0, pos.x() - r.right())
            if dx < dist:
                best, dist = i, dx
        if best >= 0:
            return best
        return -1

    # --- 交互 ---
    def mouseMoveEvent(self, e):
        i = self._hit(e.position())
        if i != self._hover_i:
            if self._hover_i >= 0:
                self.hover[self._hover_i].to(0, 560, 1.0)
            if i >= 0:
                self.hover[i].to(1, 560, 1.0)
            self._hover_i = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            self._kick()
        if self._press_pos is not None and (e.position().toPoint() - self._press_pos).manhattanLength() > 4:
            # 在空白处按住并移动 -> 立即拖动灵动岛
            self._press_pos = None
            self.drag_requested.emit(QtGui.QCursor.pos())

    def leaveEvent(self, e):
        if self._hover_i >= 0:
            self.hover[self._hover_i].to(0, 560, 1.0)
            self._hover_i = -1
            self._kick()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        i = self._hit(e.position())
        if i >= 0:
            self.set_current(self.items[i][0], emit=True)
            self._press_pos = None
        else:
            self._press_pos = e.position().toPoint()

    def mouseReleaseEvent(self, e):
        self._lp.stop()
        self._press_pos = None

    def _long_press(self):
        if self._press_pos is not None:
            self._press_pos = None
            self.drag_requested.emit(QtGui.QCursor.pos())

    def wheelEvent(self, e):
        d = -1 if e.angleDelta().y() > 0 else 1
        self.set_current(self.items[int(clamp(self.index + d, 0, len(self.items) - 1))][0], emit=True)

    # --- 绘制 ---
    def paintEvent(self, e):
        p = painter(self)
        rects = self._rects()
        # 无胶囊导航：当前项只留克制的底部指示线，让面板玻璃真正透出来
        ar = rects[self.index]
        line_y = ar.bottom() - 1.0
        ucol = QtGui.QColor(theme.accent)
        ug = QtGui.QLinearGradient(ar.center().x() - 16, 0, ar.center().x() + 16, 0)
        c0 = QtGui.QColor(ucol); c0.setAlpha(0)
        c1 = QtGui.QColor(ucol)
        ug.setColorAt(0.0, c0); ug.setColorAt(0.5, c1); ug.setColorAt(1.0, c0)
        p.setPen(QtGui.QPen(QtGui.QBrush(ug), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QtCore.QPointF(ar.center().x() - 14, line_y), QtCore.QPointF(ar.center().x() + 14, line_y))
        for i, (key, glyph, label) in enumerate(self.items):
            r = rects[i]
            active = i == self.index
            # 悬停指示：不再画违和的实心圆，只画一条随弹簧渐显、渐长的
            # 主题色细短线（与当前项的整条下划线形成主次关系）。
            hv = clamp(self.hover[i].x, 0.0, 1.0)
            if not active and hv > 0.005:
                e = 1.0 - (1.0 - hv) * (1.0 - hv)
                half = 3.0 + 8.0 * e
                hc = QtGui.QColor(theme.accent)
                hc.setAlpha(int(120 * e))
                p.setPen(QtGui.QPen(hc, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QtCore.QPointF(r.center().x() - half, r.bottom() - 1.0),
                           QtCore.QPointF(r.center().x() + half, r.bottom() - 1.0))
            a = 1.0 if active else 0.55 + 0.4 * self.hover[i].x
            p.setFont(icon_font(15))
            p.setPen(theme.accent.lighter(125) if active else theme.text(a))
            p.save()
            sc = 1.0 if active else 1.0 + 0.06 * clamp(self.hover[i].x, 0.0, 1.0)
            gx, gy = r.x() + ICON_W / 2.0, r.center().y()
            p.translate(gx, gy)
            p.scale(sc, sc)
            p.translate(-gx, -gy)
            p.drawText(QtCore.QRectF(r.x(), r.y(), ICON_W, r.height()), Qt.AlignmentFlag.AlignCenter, glyph)
            p.restore()
            # 文字：随宽度展开渐显，裁剪在本项矩形内
            extra = self.full_w[i] - ICON_W
            prog = clamp((r.width() - ICON_W) / extra, 0, 1) if extra > 0 else 0
            if prog > 0.02:
                p.save()
                p.setClipRect(r.adjusted(0, 0, -4, 0))
                p.setFont(self.font_)
                p.setPen(QtGui.QColor(theme.accent.red(), theme.accent.green(), theme.accent.blue(), int(255 * prog)))
                p.drawText(QtCore.QRectF(r.x() + ICON_W - 4, r.y(), extra + 8, r.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
                p.restore()
            n = self.badges.get(key, 0)
            if n:
                p.setBrush(QtGui.QColor("#ff453a"))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QtCore.QPointF(r.x() + ICON_W / 2 + 7, r.y() + 8), 3.2, 3.2)
