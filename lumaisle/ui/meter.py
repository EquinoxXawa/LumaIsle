"""声场 / 日冕。单一实时刻度，波形只表达调节反馈，不采集音频。"""
from __future__ import annotations

import math
import time
from functools import lru_cache
from PySide6 import QtCore, QtGui
from .anim import Motion, Spring, clamp, smooth
from .aurora import pen
from .lyric_flow import alpha,mix,pool
from .theme import W, theme, ui_font
from .fluid_controls import lens
from .animated_numbers import Digits

R, Pt, Qt = QtCore.QRectF, QtCore.QPointF, QtCore.Qt


@lru_cache(maxsize=96)
def teeth(count):
    # 缓存频带的轮廓，不让每一帧都重新生成噪声，也不让数值变化改变柱间距。
    return tuple((j/(count-1),.35+.65*(.5+.5*math.sin(j*.83)*math.cos(j*.21))) for j in range(count))


def speaker(p,center,tone,v,muted,age,energy):
    p.save();p.translate(center)
    p.setPen(pen(tone,1.55));p.setBrush(alpha(tone,.12))
    path=QtGui.QPainterPath(Pt(-11,-3));path.lineTo(-7,-3);path.lineTo(-2,-7.5)
    path.lineTo(-2,7.5);path.lineTo(-7,3);path.lineTo(-11,3);path.closeSubpath();p.drawPath(path)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if muted:
        for sign in (-1.,1.):p.drawLine(Pt(2,3.4*sign),Pt(9,-3.4*sign))
    else:
        for j in range(3):
            r=5+j*3.85+energy*.9*math.sin(age*12-j)
            a=.15+.85*smooth((v-j*.31)/.24)
            p.setPen(pen(alpha(tone,a),1.6));p.drawArc(R(-4-r,-r,2*r,2*r),-41*16,82*16)
    p.restore()


def sun(p,center,tone,v,energy):
    p.save();p.translate(center);p.rotate(v*46+energy*12)
    pool(p,Pt(),15,tone,.14+.23*v)
    p.setPen(pen(tone,1.45));p.setBrush(alpha(tone,.10+.7*v))
    p.drawEllipse(Pt(),3+v*1.6,3+v*1.6)
    for j in range(10):
        p.rotate(36);p.drawLine(Pt(0,6.5),Pt(0,7.7+v*3.3+energy*.95))
    p.restore()


def field(p,a,b,y,value,audio,muted,phase,energy,hover,trail=None,detail=True):
    """横向以真实值为游标。音量：呼吸频带；亮度：太阳沿晨昏弧线运行。"""
    if b-a<12:
        return
    p.save();p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    v=clamp(value,0.,1.)
    w=b-a;end=a+w*v
    if audio:
        start=QtGui.QColor('#59c4ff' if theme.dark else '#1552a3')
        tone=QtGui.QColor('#75f4d2' if theme.dark else '#007863')
    else:
        start=QtGui.QColor('#ff996d' if theme.dark else '#b54619')
        tone=QtGui.QColor('#ffe091' if theme.dark else '#936000')
    if muted:
        tone=start=theme.text2()
    color=mix(start,tone,v)
    ramp=QtGui.QLinearGradient(a,y,b,y);ramp.setColorAt(0,start);ramp.setColorAt(1,tone)
    if audio:
        p.setPen(pen(theme.text(.10),1.));p.drawLine(Pt(a,y),Pt(b,y))
        # 从零到当前值绘制两条相位错开的波线；有值的区间由球形游标精确截断。
        n=max(24,min(148,round(w/(3.2 if detail else 4.4))))
        p.setPen(pen(theme.text(.24),1.4))
        rest=QtGui.QPainterPath()
        for j in range(1,int(w/5)):
            x=a+5*j
            if x>end+7 or muted:
                h=2.6 if j%5==0 else 1.1
                rest.moveTo(x,y-h);rest.lineTo(x,y+h)
        p.drawPath(rest)
        if not muted and v>.001:
            p.save();p.setClipRect(R(a-1,y-19,w*v+2,38),Qt.ClipOperation.IntersectClip)
            upper,lower=QtGui.QPainterPath(Pt(a,y)),QtGui.QPainterPath(Pt(a,y))
            for f,_ in teeth(n):
                x=a+w*f
                if x>end+4:break
                taper=min(1.,(x-a)/16.,max(0.,end-x)/18.)
                wave=math.sin((x-a)*.107-phase*5.)
                swell=.52+.48*math.sin((x-a)*.038+phase*2.8)
                gain=taper*(4+5*v+4*energy+1.4*hover)
                upper.lineTo(x,y-gain*wave*(.42+.58*swell))
                lower.lineTo(x,y+gain*.65*math.sin((x-a)*.086-phase*4.1)*(.96-.6*swell))
            upper.lineTo(end,y);lower.lineTo(end,y)
            ribbon=QtGui.QPainterPath(upper);ribbon.connectPath(lower.toReversed());ribbon.closeSubpath()
            p.fillPath(ribbon,alpha(color,.18+.12*energy))
            p.strokePath(upper,QtGui.QPen(QtGui.QBrush(ramp),1.8))
            p.strokePath(lower,pen(alpha(tone,.58),1.15))
            p.restore()
        if trail is not None and abs(trail-v)>.005:
            p.setPen(pen(alpha(color,.22),6.));p.drawLine(Pt(a+w*trail,y),Pt(end,y))
        if not muted:
            lens(p,Pt(end,y),5.2+hover*1.55+.7*energy,color,hover)
    else:
        # 太阳的横坐标始终与亮度对应；下方渐变形成一条柔和的曙光带。
        def pos(f):return Pt(a+w*f,y+5-10*math.sin(math.pi*f))
        path=QtGui.QPainterPath(pos(0.))
        for j in range(1,41):path.lineTo(pos(j/40.))
        p.strokePath(path,pen(theme.text(.2),2.2))
        p.save();p.setClipRect(R(a-2,y-18,max(.01,w*v+2),36),Qt.ClipOperation.IntersectClip)
        p.strokePath(path,QtGui.QPen(QtGui.QBrush(ramp),2.6))
        band=QtGui.QPainterPath(path);band.lineTo(b,y+12);band.lineTo(a,y+12);band.closeSubpath()
        shade=QtGui.QLinearGradient(a,y-5,a,y+11);shade.setColorAt(0,alpha(tone,.19));shade.setColorAt(1,alpha(start,0));p.fillPath(band,shade)
        p.restore()
        for j in range(21):
            f=j/20.;pt=pos(f)
            tick=4. if j%5==0 else 1.35
            p.setPen(pen(alpha(color,.65) if f<=v else theme.text(.24),1.2 if j%5==0 else .95))
            p.drawLine(pt-Pt(0,5),pt-Pt(0,5+tick))
        pt=pos(v)
        if detail:
            p.save();p.translate(pt);p.scale(2.6,1.)
            pool(p,Pt(),20.+energy*6,tone,.17+.16*energy);p.restore()
        pool(p,pt,12.+energy*6,tone,.30+.18*energy)
        lens(p,pt,5.+hover*1.5+.6*energy,color,hover)
    p.restore()


class Meter:
    def __init__(self):
        self.height=Spring(0.,760.,.97,.04)
        self.level=Spring(0.,970.,1.,.001)
        self.hover=Spring(0.,610.,.85,.003)
        self.trail=Spring(0.,230.,1.,.001)
        self.digits=Digits()
        self.reset()

    def reset(self):
        self.until=self.value=0.
        self.drag=self.muted=False
        self.kind=self.name=''
        self.device=None
        self.rect,self.track=R(),R()
        self.at=self.now=0.
        self.animate=False
        self.height.snap(0.);self.hover.snap(0.);self.level.snap(0.);self.trail.snap(0.)
        self.digits.last.clear()

    @property
    def moving(self):
        return bool(self.kind and self.animate and (self.now-self.at<.85 or not self.hover.rest or not self.trail.rest))

    def post(self,act):
        kind=act['type']
        if self.drag and kind!=self.kind:
            return
        value=clamp(float(act.get('value',0.)),0.,1.)
        if not self.height.x or kind!=self.kind:
            self.level.snap(value);self.trail.snap(value);self.digits.last.clear()
        self.kind=kind;self.name=act.get('name') or '';self.device=act.get('device')
        self.muted=bool(act.get('muted'))
        if not self.drag:self.value=value
        self.at=self.now=time.monotonic();self.until=self.at+1.8

    def step(self,now,dt,pointer,animate):
        if not self.kind:return
        self.now=now
        self.animate=animate and not Motion.reduced
        over=self.drag or (pointer is not None and self.rect.contains(pointer))
        if over:self.until=max(self.until,now+.65)
        target=(65. if self.name else 50.) if self.until>now else 0.
        v=0. if self.muted else self.value
        for spring,value in ((self.height,target),(self.level,v),(self.trail,v),(self.hover,float(over))):
            if self.animate and not (spring is self.level and self.drag):
                spring.to(value);spring.step(dt)
            else:spring.snap(value)
        if not target and self.height.rest:self.reset()

    def attach(self,frame,above,available):
        if self.height.x<.1:
            self.rect,self.track=R(),R();return frame
        room=frame.top()-available.top() if above else available.bottom()-frame.bottom()
        h=max(0.,min(room,self.height.x))
        self.rect=R(frame.x(),frame.top()-h if above else frame.bottom(),frame.width(),h)
        self.track=self.rect.adjusted(59,0,-59,0)
        return frame.united(self.rect)

    def adjust(self,pos,emit,steps=None):
        if not self.kind or self.track.width()<1 or self.device=='@readonly':return
        v=self.value+steps*.02 if steps is not None else (pos.x()-self.track.left())/self.track.width()
        self.muted=False;self.value=clamp(v,0.,1.)
        self.at=time.monotonic();self.until=self.at+1.8
        emit(self.kind,self.value,self.device)

    def paint(self,p,*,inline=False):
        r=self.rect
        if r.isEmpty():return
        p.save();p.setClipRect(r,Qt.ClipOperation.IntersectClip)
        if not inline:p.setOpacity(smooth(r.height()/43.))
        audio=self.kind=='volume'
        x,y=r.left()+25,r.center().y()+(8 if self.name and not inline else 0)
        v=clamp(self.level.x,0.,1.);age=max(0.,self.now-self.at)
        tone=theme.text2() if self.muted else QtGui.QColor('#77eddc' if theme.dark else '#007968') if audio else theme.status('warning')
        energy=(1.-smooth(age/1.05)) if self.animate else 0.
        if self.name and not inline:
            p.setFont(ui_font(10,W.Medium));p.setPen(theme.text2())
            p.drawText(r.adjusted(17,2,-17,0),Qt.AlignmentFlag.AlignTop|Qt.AlignmentFlag.AlignHCenter,
                       p.fontMetrics().elidedText(self.name,Qt.TextElideMode.ElideRight,int(r.width()-34)))
        if audio:speaker(p,Pt(x,y),tone,v,self.muted,age,energy)
        else:sun(p,Pt(x,y),tone,v,energy)
        field(p,self.track.left(),self.track.right(),y,v,audio,self.muted,self.now if self.animate else 0.,energy,self.hover.x,self.trail.x)
        text='静音' if self.muted else f'{self.value:.0%}'
        self.digits.draw(p,'level',R(r.right()-55,y-11,40,22),text,13,tone,self.animate,self.now)
        p.restore()
