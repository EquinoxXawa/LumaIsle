# -*- coding: utf-8 -*-
"""固定槽位的导航栏：选中指示器在槽位之间移动，图标与命中区保持一致。"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui, QtWidgets

from .anim import Motion, Spring, WheelSteps, clamp, lerp
from .theme import G, W, ui_font, icon_font, theme
from ..core.config import cfg
from ..core.voyage import ordered
from .lyric_flow import alpha,pool
from .signal_icons import mark
from .widgets import IconButton, painter

Qt = QtCore.Qt

ICON_W = 34.0
GAP = 16.0


class NavBar(QtWidgets.QWidget):
    changed = QtCore.Signal(str)
    reselected = QtCore.Signal(str)
    drag_requested = QtCore.Signal(QtCore.QPoint)

    def __init__(self, items: list[tuple[str, str, str]], parent=None, height: int = 36):
        super().__init__(parent)
        from .panel_feedback import PanelFeedback
        self.feedback = PanelFeedback(self)
        self.adaptive=False
        self._reorder=None
        self._row_height = height
        self.setFixedHeight(height)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMouseTracking(True)
        self._wheel = WheelSteps()
        self.badges: dict[str, int] = {}
        self.set_items(items, items[0][0])
        self._press_pos: QtCore.QPoint | None = None
        self._t = QtCore.QTimer(self, interval=Motion.FRAME_MS, timeout=self._tick)
        self._t.setTimerType(Qt.TimerType.PreciseTimer)
        self._last = time.perf_counter()
        theme.changed.connect(self.update)

        # 右侧按钮（不属于图标组）
        self.extra = QtWidgets.QHBoxLayout()
        self.right_buttons: list[IconButton] = []

    def enable_flow(self,host):
        self.host=host
        self.adaptive=True
        self.more=self.add_right_button('\ue712','更多页面 · 右键收藏，按住 Shift 拖动排序',self.menu)
        self.search=self.add_right_button(G.SEARCH,'光寻 · 搜索功能、命令和任务',lambda:host.follow('find'))

    def menu(self):
        from .pages.system import styled_menu
        menu=styled_menu(self)
        self.host.locks.add('menu')
        favorites=cfg.get('hub.favorites',[])
        recent=getattr(self.host,'recent',[])
        groups=(('收藏',favorites),('最近',recent[:4]),('全部页面',self.keys()))
        for title,keys in groups:
            keys=[k for k in keys if k in self.keys()]
            if not keys:continue
            menu.addSection(title)
            for k in keys:
                text=self.items[self.keys().index(k)][2]
                action=menu.addAction(('✓  ' if k==self.current() else '    ')+text)
                action.triggered.connect(lambda checked=False,key=k:self.host.follow(key))
        menu.aboutToHide.connect(lambda:self.host.locks.discard('menu'))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.more.mapToGlobal(QtCore.QPoint(0,self.more.height())))

    def _visible(self,width):
        if not self.adaptive:return list(range(len(self.items)))
        keys=self.keys();limit=max(2,min(9,(width-145)//49))
        order=ordered(cfg.get('hub.nav',[]),keys)
        chosen=ordered(['home',*cfg.get('hub.favorites',[]),'music','msg','sys','agents','weather','today','studio','settings'],keys)[:limit]
        visible=[keys.index(k) for k in order if k in chosen]
        if self.index not in visible and visible:visible[-1]=self.index
        return visible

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
            if b.isHidden():
                continue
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
        self.setAccessibleName("导航 · " + self.items[self.index][2])
        self._wheel.reset()
        self.indicator = Spring(self.index, *Motion.SELECT, eps=0.003)
        self.hover = [Spring(0, *Motion.HOVER, eps=0.01) for _ in items]
        self.setToolTip("")
        self._hover_i = -1
        self.update()

    def set_current(self, key: str, emit: bool = False):
        keys = self.keys()
        if key not in keys:
            return
        i = keys.index(key)
        if i == self.index:
            return
        if self.adaptive:
            old=self._visible(self.width())
            previous=old.index(self.index) if self.index in old else 0
        self.index = i
        if self.adaptive:
            self._nav_from=previous
            self._nav_start=time.monotonic()
        self.setAccessibleName("导航 · " + self.items[i][2])
        if self.isVisible():
            self.indicator.glide(i, Motion.SELECT)
            self._kick()
        else:
            self.indicator.snap(i)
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
        dt = now - self._last
        self._last = now
        rest = True
        for s in (self.indicator, *self.hover):
            s.step(dt)
            rest = rest and s.rest
        self.update()
        if rest and (not self.adaptive or Motion.reduced or time.monotonic()-getattr(self,'_nav_start',0.)>=.235):
            self._t.stop()

    def rows_for(self, width):
        # 窄屏改为两行/多行而非继续压缩点击热区。
        if self.adaptive:return 1
        count = len(self.items)
        capacity = max(1, int(width // 36))
        return max(1, (count + capacity - 1) // capacity)

    def height_for(self, width):
        return self._row_height * self.rows_for(width)

    def keyPressEvent(self, event):
        if self.feedback.opacity:
            self.feedback.yield_nav=True
            self.update()
        rows = self.rows_for(self.width())
        stride = (len(self.items) + rows - 1) // rows
        steps = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1,
                 Qt.Key.Key_Up: -stride, Qt.Key.Key_Down: stride}
        if self.adaptive and event.key() in steps:
            visible=self._visible(self.width())
            index=visible.index(self.index)
            move=-1 if steps[event.key()]<0 else 1
            self.set_current(self.items[visible[(index+move)%len(visible)]][0],emit=True)
        elif event.key() in steps:
            idx = int(clamp(self.index + steps[event.key()], 0, len(self.items) - 1))
            self.set_current(self.items[idx][0], emit=True)
        elif event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.set_current(self.items[0 if event.key() == Qt.Key.Key_Home else -1][0], emit=True)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Space, Qt.Key.Key_Enter):
            self.reselected.emit(self.current())
        else:
            super().keyPressEvent(event)

    def _rects(self, animated: bool = True) -> list[QtCore.QRectF]:
        """固定图标槽位；宽屏居中，窄屏折行。"""
        # 始终使用固定等宽槽位，动画/点击命中/选中态布局完全一致
        widths = [ICON_W] * len(self.items)
        n = len(widths)
        if n == 0:
            return []
        right = sum(b.width() + 2 for b in self.right_buttons if not b.isHidden())
        h = self.height()
        margin = 2.0
        avail = max(20.0, self.width() - 2 * margin - right)
        if self.adaptive:
            rects=[QtCore.QRectF() for _ in self.items]
            visible=self._visible(self.width())
            span=min(58.,max(0.,avail-38*len(visible))) if cfg.get('hub.labels',True) else 0.
            base=(avail-span)/max(1,len(visible));x=margin
            dt=time.monotonic()-getattr(self,'_nav_start',0.)
            k=1. if not animated or Motion.reduced else 1.-(1.-clamp(dt/.235,0,1))**3
            for slot,j in enumerate(visible):
                previous=slot==getattr(self,'_nav_from',-1)
                width=base+span*((1-k)*previous+k*(j==self.index))
                rects[j]=QtCore.QRectF(x+2,2,width-4,h-4);x+=width
            return rects
        rows = self.rows_for(self.width())
        if rows > 1:
            columns = (n + rows - 1) // rows
            step = avail / columns
            return [QtCore.QRectF(margin + (j % columns) * step + 1, (j // columns) * self._row_height + 2,
                                  step - 2, self._row_height - 4) for j in range(n)]
        # 单行时固定命中槽位，避免外部内容宽度影响图标位置。
        gap = min(GAP, max(0., (avail - n * ICON_W) / max(1, n-1)))
        slot = min(ICON_W, (avail - gap*(n-1)) / n)
        start = margin + (avail - n*slot - gap*(n-1)) / 2
        return [QtCore.QRectF(start + j*(slot+gap), 2, slot, h-4) for j in range(n)]

    def _hit(self, pos: QtCore.QPointF) -> int:
        rects = self._rects(animated=self.adaptive)
        for i, r in enumerate(rects):
            if r.contains(pos):
                return i
        # 给快速点击留 4px 水平容差，取最近的一项
        best, dist = -1, 4.0
        for i, r in enumerate(rects):
            if r.isEmpty() or not r.top() <= pos.y() <= r.bottom():
                continue
            dx = max(r.left() - pos.x(), 0.0, pos.x() - r.right())
            if dx < dist:
                best, dist = i, dx
        if best >= 0:
            return best
        return -1

    # --- 交互 ---
    def mouseMoveEvent(self, e):
        if self.feedback.opacity and not self.feedback.yield_nav:
            self.feedback.yield_nav=True
            self.update()
        i = self._hit(e.position())
        if i != self._hover_i:
            if self._hover_i >= 0:
                self.hover[self._hover_i].to(0)
            if i >= 0:
                self.hover[i].to(1)
            self._hover_i = i
            self.setToolTip(self.items[i][2] if i >= 0 else "")
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            self._kick()
        if self._press_pos is not None and (e.position().toPoint() - self._press_pos).manhattanLength() > Motion.DRAG_PX:
            # 在空白处按住并移动 -> 立即拖动灵动岛
            self._press_pos = None
            self.drag_requested.emit(QtGui.QCursor.pos())

    def enterEvent(self, e):
        super().enterEvent(e)
        if self.feedback.opacity:self.update()

    def leaveEvent(self, e):
        self.feedback.yield_nav=False
        if self.feedback.opacity:self.update()
        self._wheel.reset()
        self.setToolTip("")
        if self._hover_i >= 0:
            self.hover[self._hover_i].to(0)
            self._hover_i = -1
            self._kick()

    def mousePressEvent(self, e):
        if self.feedback.opacity and not self.feedback.yield_nav:
            self.feedback.yield_nav=True
            self.update()
            e.accept()
            return
        idx=self._hit(e.position())
        if self.adaptive and idx>=0:
            key=self.items[idx][0]
            if e.button()==Qt.MouseButton.RightButton:
                fav=list(cfg.get('hub.favorites',[]))
                if key in fav:fav.remove(key)
                else:fav.insert(0,key)
                cfg.set('hub.favorites',fav[:6]);self.update();return
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._reorder=idx;self.setCursor(Qt.CursorShape.ClosedHandCursor);return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        i = self._hit(e.position())
        if i >= 0:
            if i == self.index:
                self.reselected.emit(self.current())
            else:
                self.set_current(self.items[i][0], emit=True)
            self._press_pos = None
        else:
            self._press_pos = e.position().toPoint()

    def mouseReleaseEvent(self, e):
        if self._reorder is not None:
            a,self._reorder=self._reorder,None
            b=self._hit(e.position());self.unsetCursor()
            if b>=0 and a!=b:
                keys=ordered(cfg.get('hub.nav',[]),self.keys())
                target=keys.index(self.items[b][0]);key=self.items[a][0]
                keys.remove(key);keys.insert(target,key);cfg.set('hub.nav',keys);self.update()
        self._press_pos = None

    def hideEvent(self, event):
        self.feedback.reset()
        self._t.stop()
        self._wheel.reset()
        self.indicator.snap(self.index)
        self._press_pos = None
        self._hover_i = -1
        self.setToolTip("")
        for spring in self.hover:
            spring.snap(0)
        super().hideEvent(event)

    def wheelEvent(self, e):
        direction = self._wheel.event(e)
        if direction:
            index = int(clamp(self.index - direction, 0, len(self.items) - 1))
            self.set_current(self.items[index][0], emit=True)
        e.accept()

    def _indicator_span(self, rects):
        position = self.index if self.rows_for(self.width()) > 1 else clamp(self.indicator.x, 0, len(rects) - 1)
        index = int(position)
        start = rects[index].center().x()
        end = rects[min(index + 1, len(rects) - 1)].center().x()
        center = lerp(start, end, position - index)
        # 速度只影响光带长度，不改变布局。
        radius = 14.0 + min(7.0, abs(self.indicator.v) * 0.26)
        return center - radius, center + radius

    # --- 绘制 ---
    def paintEvent(self, e):
        p = painter(self)
        rects = self._rects()
        if self.adaptive:
            # 仅借用导航槽位；移入时立即交还命中区，右侧更多/光寻始终可见。
            if self.feedback.opacity and not self.feedback.yield_nav:
                if self.feedback.opacity < 1.:
                    p.save()
                    p.setOpacity(1-self.feedback.opacity)
                    self._flow(p,rects)
                    p.restore()
                right = sum(b.width()+2 for b in self.right_buttons if not b.isHidden())
                self.feedback.paint(p,QtCore.QRectF(2,1,self.width()-right-6,self.height()-2))
            else:
                self._flow(p,rects)
            return
        # 无胶囊导航：当前项只留克制的底部指示线，让面板玻璃真正透出来
        left, right = self._indicator_span(rects)
        line_y = rects[self.index].bottom() - 1.0
        ucol = theme.accent_text()
        ug = QtGui.QLinearGradient(left - 2, 0, right + 2, 0)
        c0 = QtGui.QColor(ucol); c0.setAlpha(0)
        c1 = QtGui.QColor(ucol)
        ug.setColorAt(0.0, c0); ug.setColorAt(0.5, c1); ug.setColorAt(1.0, c0)
        p.setPen(QtGui.QPen(QtGui.QBrush(ug), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QtCore.QPointF(left, line_y), QtCore.QPointF(right, line_y))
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
            if active and self.hasFocus():
                p.setPen(QtGui.QPen(theme.accent_text(), 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(1, 1, -1, -2), 9, 9)
            a = 1.0 if active else 0.75 + 0.25 * self.hover[i].x
            p.setFont(icon_font(16))
            p.setPen(theme.accent_text() if active else theme.text(a))
            p.save()
            sc = 1.0 if active else 1.0 + 0.06 * clamp(self.hover[i].x, 0.0, 1.0)
            gx, gy = r.center().x(), r.center().y()
            p.translate(gx, gy)
            p.scale(sc, sc)
            p.translate(-gx, -gy)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, glyph)
            p.restore()
            n = self.badges.get(key, 0)
            if n:
                p.setBrush(theme.status("error"))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QtCore.QPointF(r.center().x() + 7, r.y() + 8), 3.2, 3.2)

    def _flow(self,p,rects):
        active=rects[self.index];visible=[r for r in rects if r.width()>0]
        age=time.monotonic()-getattr(self,'_nav_start',0.)
        k=1. if Motion.reduced else 1.-(1.-clamp(age/.235,0,1))**3
        old=visible[min(getattr(self,'_nav_from',0),len(visible)-1)]
        pill=QtCore.QRectF(active);pill.moveCenter(old.center()*(1.-k)+active.center()*k)
        p.setBrush(alpha(theme.accent_text(),.13));p.setPen(QtCore.Qt.PenStyle.NoPen);p.drawRoundedRect(pill,13,13)
        for j,(key,glyph,name) in enumerate(self.items):
            r=rects[j]
            if r.isEmpty():continue
            selected=j==self.index
            hot=clamp(self.hover[j].x,0,1)
            ink=theme.accent_text() if selected else theme.text(.7+hot*.3)
            center=r.center();show=selected and cfg.get('hub.labels',True) and r.width()>=66
            if show:center.setX(r.left()+17)
            p.save();p.setClipRect(r)
            if hot:pool(p,center,24,ink,.12*hot)
            p.translate(center);p.translate(0,-1.6*hot if not Motion.reduced else 0)
            if key in ('agents','msg','mail_accounts','devices','net','studio'):
                mark(p,{'msg':'message','mail_accounts':'mail','devices':'device','net':'network'}.get(key,key),glyph,QtCore.QPointF(),ink,.55*hot,not Motion.reduced and hot>.01,.77)
            else:
                if not Motion.reduced:
                    p.rotate((40 if key=='settings' else -9 if key in ('music','lyrics','weather') else 0)*hot)
                    p.scale(1+.08*hot,1+.08*hot)
                p.setPen(ink);p.setFont(icon_font(16));p.drawText(QtCore.QRectF(-12,-12,24,24),Qt.AlignmentFlag.AlignCenter,glyph)
            p.restore()
            if show:
                p.save();p.setOpacity(k);p.setFont(ui_font(12,W.DemiBold));p.setPen(ink)
                p.drawText(r.adjusted(31,0,-4,0),Qt.AlignmentFlag.AlignVCenter,p.fontMetrics().elidedText(name,Qt.TextElideMode.ElideRight,int(r.width()-35)));p.restore()
            if selected and self.hasFocus():
                p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QtGui.QPen(ink,1.4));p.drawRoundedRect(r.adjusted(1,1,-1,-1),12,12)
            if self.badges.get(key):
                p.setPen(Qt.PenStyle.NoPen);p.setBrush(theme.status('error'));p.drawEllipse(center+QtCore.QPointF(8,-7),3.,3.)
