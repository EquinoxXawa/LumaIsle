"""流境交互。由所属岛体的帧时钟推进，不创建按钮定时器。"""
import time
from PySide6.QtCore import QPointF, QRectF
from .anim import Motion, Spring, clamp
from .animated_numbers import Digits


class Touch:
    def __init__(self):
        self.hot=Spring(0.,820.,.92,.005)
        self.down=Spring(0.,1550.,.84,.005)
        self.origin=QPointF()
        self.ripple=-100.
        self.near=0.


class Interaction:
    def __init__(self):
        self.states={}
        self.digits=Digits()
        self.focus=self.held=None
        self.light=None
        self.result=None
        self.gauge=Spring(0.,355.,.98,.002)
        self.busy=False
        self.animated=True
        self.next_box=QRectF()
        self.error=''

    def press(self,key,point):
        self.held=key
        state=self.states.setdefault(key,Touch())
        state.origin=QPointF(point)
        state.ripple=time.monotonic()
        state.down.to(1.)

    def release(self):
        state=self.states.get(self.held)
        if state:
            if state.down.x<.18:
                state.down.v=35.
            state.down.to(0.)
        self.held=None

    def feedback(self,key,kind,text):
        self.result=(key,kind,text,time.monotonic())

    def step(self,boxes,pointer,dt,animate,now):
        self.busy=False
        self.animated=animate
        active=set()
        for box,key in boxes:
            active.add(key)
            if key not in self.states:
                self.states[key]=Touch()
            st=self.states[key]
            over=pointer is not None and box.contains(pointer)
            if pointer is not None:
                d=max(0.,abs(pointer.x()-box.center().x())-box.width()/2,abs(pointer.y()-box.center().y())-box.height()/2)
                st.near=clamp(1-d/32,0.,1.)
            else:
                st.near=0.
            st.hot.to(1. if over or self.focus==key else 0.)
            st.down.to(float(over and self.held==key))
            for spring in (st.hot,st.down):
                if animate:
                    spring.step(dt)
                else:
                    spring.snap(spring.target)
                self.busy |= not spring.rest
            self.busy |= animate and now-st.ripple<.46
        for key in self.states.keys()-active:
            del self.states[key]
        if self.focus not in active:
            self.focus=None
        if pointer is not None:
            if self.light is None or not animate:
                self.light=QPointF(pointer)
            else:
                self.light+=(pointer-self.light)*min(1.,dt*19)
        if self.result:
            _,kind,_,stamp=self.result
            self.busy |= animate and (kind=='busy' or now-stamp<.42)
            if kind=='success' and now-stamp>2.4:
                self.result=None


class FrameHandle:
    """普通按钮、滑块及页签共用一个按需时钟。QWidget 销毁后不留强引用。"""
    _clock=None
    _running=None

    def __init__(self,widget):
        import weakref
        self.owner=weakref.ref(widget)
        if FrameHandle._running is None:
            FrameHandle._running=weakref.WeakSet()

    @classmethod
    def _pulse(cls):
        from shiboken6 import isValid
        for handle in tuple(cls._running):
            widget=handle.owner()
            if widget is None or not isValid(widget) or not widget.isVisible():
                handle.stop()
            else:
                widget._tick()
        if not cls._running:
            cls._clock.stop()

    def start(self):
        from PySide6 import QtCore
        from shiboken6 import isValid
        cls=FrameHandle
        if cls._clock is None or not isValid(cls._clock):
            cls._clock=QtCore.QTimer(QtCore.QCoreApplication.instance(), interval=16)
            cls._clock.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
            cls._clock.timeout.connect(cls._pulse)
        cls._running.add(self)
        interval = max(8, Motion.FRAME_MS)
        if cls._clock.interval() != interval:
            cls._clock.setInterval(interval)
        if not cls._clock.isActive():
            cls._clock.start()

    def stop(self):
        self._running.discard(self)

    def isActive(self):
        return self in self._running
