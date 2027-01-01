"""通知专属矢量标记，局部坐标以中心为原点，静态状态仍保留完整语义。"""
from __future__ import annotations
import math
from functools import lru_cache
from PySide6 import QtCore, QtGui
from .anim import smooth
from .aurora import pen, signal_mark
from .lyric_flow import alpha, pool
from .theme import G, icon_font, theme

Pt, R, Qt = QtCore.QPointF, QtCore.QRectF, QtCore.Qt


@lru_cache(maxsize=16)
def shape(coords):
    path=QtGui.QPainterPath(Pt(*coords[0]))
    for pair in coords[1:]:
        path.lineTo(Pt(*pair))
    return path


def line(p,*pairs):
    p.drawPath(shape(pairs))


def mark(p,kind,glyph,center,color,age,animated=True,scale=1.):
    p.save()
    p.translate(center)
    p.scale(scale,scale)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pen(color,1.6))
    u=smooth(age/.53) if animated else 1.
    t=age if animated else 0.
    def dot(x,y,r):
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(color);p.drawEllipse(Pt(x,y),r,r)
        p.setPen(pen(color,1.6));p.setBrush(Qt.BrushStyle.NoBrush)
    if kind=='privacy' and glyph=='\ue722':
        # 镜头叶片沿内圆滑开，中心保持透明。
        p.drawRoundedRect(R(-11,-8,22,17),4.,4.)
        line(p,(-6,-8),(-4,-11),(4,-11),(6,-8))
        p.translate(0,.5);p.rotate(42*u)
        p.setPen(pen(color,1.05))
        p.drawEllipse(Pt(),5.8,5.8)
        r=1.1+2.0*u+.26*math.sin(t*2.6)
        for _ in range(6):
            p.drawLine(Pt(r,0),Pt(r*.5,5.))
            p.rotate(60)
        dot(0,0,1.05)
    elif kind=='privacy' and glyph==G.LIVE:
        p.drawRoundedRect(R(-3,-10,6,13),3.,3.)
        p.drawArc(R(-6,-6,12,12),180*16,180*16)
        line(p,(0,6),(0,10));line(p,(-3,10),(3,10))
        for sign in (-1,1):
            for j in range(2):
                h=(2.5-j+.7*math.sin(t*4+j*2.1))*u
                x=sign*(9+j*3);p.drawLine(Pt(x,-2-h),Pt(x,-2+h))
    elif kind in ('capture','record','privacy'):
        for _ in range(4):
            d=12-2*u
            p.drawPolyline([Pt(d-5,d),Pt(d,d),Pt(d,d-5)]);p.rotate(90)
        if kind=='capture':
            line(p,(-6,3),(-2,-1),(2,3),(4,1),(6,3));dot(3,-3,1.3)
        else:
            dot(0,0,3.2+.5*math.sin(t*3))
    elif kind=='agents':
        if glyph==G.CHECK and u>.52:
            signal_mark(p,'done',Pt(),smooth((u-.52)/.48),color)
        else:
            p.rotate(125*u+20*t)
            for _ in range(2):
                p.drawArc(R(-10,-10,20,20),0,119*16);dot(10,0,1.9);p.rotate(180)
            dot(0,0,2.25)
    elif kind in ('mail','download','device'):
        signal_mark(p,kind,Pt(),u,color)
    elif kind in ('network','proxy','wifi'):
        for cx,cy in ((-8,5),(8,-5)):
            p.drawEllipse(Pt(cx,cy),3.,3.)
        p.drawLine(Pt(-5,3),Pt(-5+10*u,3-6*u))
        pos=(t*.56)%1 if animated else .5
        dot(-5+10*pos,3-6*pos,1.6)
    elif kind in ('transfer','filecopy'):
        p.translate(0,math.sin(t*3)*1.5);line(p,(0,-10),(0,4));line(p,(-5,-1),(0,4),(5,-1))
        line(p,(-9,4),(-9,9),(9,9),(9,4))
    elif kind in ('timer','focus','reminder'):
        p.drawEllipse(Pt(),9,9);line(p,(0,0),(4,2));p.rotate(-100+100*u);line(p,(0,0),(0,-6))
    elif kind in ('stream','translate'):
        p.setFont(icon_font(19));p.translate(0,3*(1-u));p.drawText(R(-12,-12,24,24),Qt.AlignmentFlag.AlignCenter,G.TRANSLATE)
        p.drawLine(Pt(-8,11),Pt(-8+16*u,11))
    elif kind=='message':
        p.drawRoundedRect(R(-11,-8,22,15),5.,5.);line(p,(-4,7),(-6,10),(-1,7))
        for j in range(3):
            dot(-5+j*5,-.5-2*math.sin(u*math.pi)*math.sin(6*u-j),1.25)
    elif kind in ('error','resource'):
        p.drawArc(R(-10,-10,20,20),110*16,round(320*16*u));line(p,(0,-5),(0,1));dot(0,5,1.)
    elif kind in ('power','power_mode'):
        p.drawRoundedRect(R(-11,-6.5,20,13),3.,3.);line(p,(12,-2),(12,2))
        for j in range(3):
            p.fillRect(R(-8+j*5,-3.5,3,7),alpha(color,.28+.72*smooth(u*3-j)))
    else:
        p.setFont(icon_font(19))
        if kind in ('update','hotfix'):
            p.rotate(-95*(1-u))
        p.drawText(R(-12,-12,24,24),Qt.AlignmentFlag.AlignCenter,glyph)
    p.restore()


def action_icon(p, key, title, center, tone, k, press=0.):
    p.save();p.translate(center);p.setPen(pen(tone,1.35));p.setBrush(Qt.BrushStyle.NoBrush)
    if key=='privacy':
        p.drawEllipse(Pt(),5.6,5.6);line(p,(0,0),(2.8,1.6));p.rotate(70*k);line(p,(0,0),(0,-3.6))
    elif key=='permissions':
        p.rotate(38*k);p.drawEllipse(Pt(),4.5,4.5);p.drawEllipse(Pt(),1.4,1.4)
        for _ in range(8):
            line(p,(0,-4.5),(0,-6));p.rotate(45)
    elif key in ('folder','drive'):
        line(p,(-6,4),(-6,-5),(-2,-5),(0,-3),(5,-3),(5,-1))
        p.drawPolyline([Pt(-6,4),Pt(-5+k,-2+k),Pt(6+k,-2+k),Pt(5,4),Pt(-6,4)])
    elif key=='ocr':
        for _ in range(4):
            line(p,(-5,-2),(-5,-5),(-2,-5));p.rotate(90)
        p.setPen(pen(tone,1.7));y=-2+4*k;p.drawLine(Pt(-3,y),Pt(3,y))
    elif key in ('keep','keep_image'):
        line(p,(-6,0),(-6,5),(6,5),(6,0));p.translate(0,1.7*k)
        line(p,(0,-6),(0,1));line(p,(-3,-2),(0,1),(3,-2))
    elif key in ('note','lrc'):
        p.drawRoundedRect(R(-5,-6,10,12),2,2)
        for n in range(3):p.drawLine(Pt(-2.3,n*2.6-2.5),Pt(2.4-(n==2)*(2-k),n*2.6-2.5))
    elif key=='qr':
        for x,y in ((-5,-5),(1,-5),(-5,1)):p.drawRect(R(x,y,3.5,3.5))
        p.translate(3,3);p.rotate(90*k);line(p,(-1,-1),(1,-1),(1,1))
    elif key=='translate':
        p.translate(k,0);line(p,(-6,-3),(5,-3),(2,-6));p.translate(-2*k,0);line(p,(6,3),(-5,3),(-2,6))
    elif key in ('copy_image','copy_translation','paths'):
        p.drawRoundedRect(R(-3,-3,8,9),1.5,1.5);p.translate(-k,-k);line(p,(-6,3),(-6,-6),(2,-6))
    elif key in ('retry_lyrics','again','busy','retry'):
        p.rotate(k*170);p.drawArc(R(-5,-5,10,10),40*16,264*16);line(p,(1,-4),(4,-3),(4,-6))
    elif key=='webmail':
        p.drawRoundedRect(R(-6,-4,12,9),1.5,1.5);p.drawPolyline([Pt(-5,-3),Pt(0,1-6*k),Pt(5,-3)])
    elif key=='outputs':
        p.translate(1.5*k,0);line(p,(-6,-2),(5,-2),(2,-5));p.translate(-3*k,0);line(p,(6,2),(-5,2),(-2,5))
    elif key=='pause':
        if title=='继续':
            p.translate(k,0);line(p,(-3,-5),(-3,5),(5,0),(-3,-5))
        else:
            for sign in (-1,1):
                x=sign*(2.3-.8*k);p.drawLine(Pt(x,-4),Pt(x,4))
    elif key=='extend':
        p.rotate(k*90);line(p,(-5,0),(5,0));line(p,(0,-5),(0,5))
    elif key=='end':
        p.scale(1-.17*k,1-.17*k);p.drawRoundedRect(R(-4,-4,8,8),1,1)
    elif key in ('rest','focus'):
        p.rotate(k*22);p.drawArc(R(-5,-5,10,10),90*16,220*16);p.drawArc(R(-1,-7,10,10),130*16,152*16)
    elif key=='success':
        line(p,(-5,0),(-1,4),(6,-4))
    else:
        p.translate(2*k,0);line(p,(-5,0),(5,0),(1,-4));line(p,(5,0),(1,4))
    p.restore()
