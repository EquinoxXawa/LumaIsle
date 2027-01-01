"""倒计时与本机提醒共用的岛内确认层；不创建原生窗口或嵌套事件循环。"""
from PySide6 import QtCore, QtGui, QtWidgets
from .anim import Motion
from .lyric_flow import alpha, pool
from .theme import theme, ui_font, W
from .widgets import PillButton

Qt = QtCore.Qt
R, Pt = QtCore.QRectF, QtCore.QPointF


class TimeDecision(QtWidgets.QWidget):
    def __init__(self, page, title, current, proposed, accept, extra=None):
        self.page = page
        parent = page.island.page_view.viewport() if page.island else page
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        self.setAccessibleName(title)
        self.title, self.current, self.proposed = title, current, proposed
        self.buttons = []
        self.previous = QtWidgets.QApplication.focusWidget()
        self.had_focus = bool(page.island and 'focus' in page.island.locks)
        self.done = False
        self.k = 0.
        self.add('保留原计时' if extra else '保留原提醒', None)
        if extra:self.add('追加时长', extra)
        self.add('替换', accept, True)
        self.motion = QtCore.QVariantAnimation(self, duration=225, startValue=0., endValue=1.)
        self.motion.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self.motion.valueChanged.connect(self.frame)
        self.clock = QtCore.QTimer(self, interval=500, timeout=self.update)
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.frame(1. if Motion.reduced else 0.)
        self.show()
        self.raise_()
        self.page.want_focus()
        self.buttons[0].setFocus(Qt.FocusReason.ShortcutFocusReason)
        if not Motion.reduced:self.motion.start()
        self.clock.start()

    def add(self, name, callback, primary=False):
        b = PillButton(name, parent=self, height=34, primary=primary)
        b.setMinimumWidth(0)
        b.center_text=True
        b.clicked.connect(lambda:self.finish(callback))
        b.installEventFilter(self)
        self.buttons.append(b)

    def frame(self, k):
        self.k = k
        w = min(392 if len(self.buttons)==3 else 344, self.width()-12)
        h = min(228, self.height()-6)
        self.box = R((self.width()-w)/2, (self.height()-h)/2+9*(1-k), w, h)
        step = (w-24)/len(self.buttons)
        for j,b in enumerate(self.buttons):
            b.setGeometry(round(self.box.x()+15+j*step), round(self.box.bottom()-49), round(step-6), 34)
        self.update()

    def eventFilter(self, obj, event):
        if self.done:return False
        if obj is self.parentWidget() and event.type()==QtCore.QEvent.Type.Resize:
            self.setGeometry(obj.rect())
            self.frame(self.k)
        elif event.type()==QtCore.QEvent.Type.KeyPress and obj in self.buttons:
            key = event.key()
            if key==Qt.Key.Key_Escape:
                self.finish()
                return True
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Left, Qt.Key.Key_Right):
                direction = -1 if key in (Qt.Key.Key_Left,Qt.Key.Key_Backtab) or event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
                self.buttons[(self.buttons.index(obj)+direction)%len(self.buttons)].setFocus(Qt.FocusReason.TabFocusReason)
                return True
        return super().eventFilter(obj, event)

    def finish(self, callback=None, *, restore=True):
        if self.done:return
        self.done=True
        self.clock.stop()
        self.motion.stop()
        self.parentWidget().removeEventFilter(self)
        self.page.decision=None
        self.hide()
        self.deleteLater()
        if not self.had_focus and self.page.island:
            self.page.island.release_focus()
        elif restore and self.previous and self.page.isAncestorOf(self.previous):
            self.previous.setFocus()
        if callback and self.page.active:callback()

    def wheelEvent(self, event):
        event.accept()

    def paintEvent(self, event):
        label, fraction = self.current()
        with QtGui.QPainter(self) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            r = self.box
            base = QtGui.QColor(*theme.pal['tint2'][:3])
            p.setBrush(alpha(base,.84*self.k))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(R(self.rect()),18,18)
            color = theme.accent_text()
            shape = QtGui.QPainterPath()
            shape.addRoundedRect(r,21,21)
            p.fillPath(shape, QtGui.QColor(*theme.pal['tint'][:3]))
            p.setClipPath(shape)
            pool(p, r.topLeft()+Pt(40,0),r.width()*.7,color,.16*self.k)
            p.strokePath(shape,QtGui.QPen(theme.rim_top(),1.2))
            cx = r.center().x()
            cy = r.y()+min(53.,r.height()*.22)
            if r.height()>=215:
                arc = R(cx-20,cy-20,40,40)
                p.setPen(QtGui.QPen(theme.track(),3.))
                p.drawEllipse(arc)
                p.setPen(QtGui.QPen(color,3.,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
                p.drawArc(arc,90*16,-round(360*16*self.k*max(.025,min(1.,fraction))))
                p.drawPolyline([Pt(cx,cy-9),Pt(cx,cy),Pt(cx+7,cy+4)])
            p.setFont(ui_font(17,W.DemiBold))
            p.setPen(theme.text())
            p.drawText(R(r.x(),r.bottom()-135,r.width(),30),Qt.AlignmentFlag.AlignCenter,self.title)
            p.setFont(ui_font(13,W.Medium))
            p.setPen(color)
            p.drawText(R(r.x(),r.bottom()-99,r.width(),24),Qt.AlignmentFlag.AlignCenter,
                       f'{label}    →    {self.proposed}')
