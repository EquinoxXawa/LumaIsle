"""流境：同一套绘制器供共生通知、动效实验室和普通控件使用。"""
from __future__ import annotations
import math
import time
from PySide6 import QtCore,QtGui
from .anim import clamp,smooth
from .lyric_flow import alpha,mix,pool
from .aurora import pen
from .signal_icons import action_icon,mark
from .signal_layout import button_rects,close_rect
from .theme import G,W,theme,ui_font,ui_metrics,icon_font

Pt,R,Qt=QtCore.QPointF,QtCore.QRectF,QtCore.Qt
CENTER=Qt.AlignmentFlag.AlignCenter


def lens(p,center,radius,color,hot=0.):
    """带弧面反射的玻璃滑球：在明暗主题下始终有边界。"""
    p.save();pool(p,center,radius*2.25,color,.20+hot*.16)
    p.setPen(Qt.PenStyle.NoPen);p.setBrush(QtGui.QColor(0,0,0,58))
    p.drawEllipse(center+Pt(0,1.6),radius+.6,radius+.6)
    g=QtGui.QLinearGradient(center-Pt(0,radius),center+Pt(0,radius))
    g.setColorAt(0,QtGui.QColor('#ffffff'));g.setColorAt(.48,mix(color,QtGui.QColor('white'),.7));g.setColorAt(1,color)
    p.setBrush(g);p.setPen(pen(alpha(QtGui.QColor('white'),.77),.9));p.drawEllipse(center,radius,radius)
    p.setPen(Qt.PenStyle.NoPen);p.setBrush(alpha(QtGui.QColor('white'),.85))
    p.drawEllipse(center-Pt(.23*radius,.45*radius),.32*radius,.13*radius);p.restore()


def glaze(p,box,radius,hot,down,point=None):
    path=QtGui.QPainterPath();path.addRoundedRect(box,radius,radius)
    p.save();p.setClipPath(path,Qt.ClipOperation.IntersectClip)
    white=QtGui.QColor('white')
    g=QtGui.QLinearGradient(box.topLeft(),box.bottomLeft())
    g.setColorAt(0,alpha(white,.105+.08*hot));g.setColorAt(.55,alpha(white,.015))
    g.setColorAt(1,alpha(QtGui.QColor('black'),.04+.1*down));p.fillPath(path,g)
    if hot>0 and point is not None:
        pool(p,point,box.width()*.73,white,.14*hot)
    p.restore()


def paint_buttons(p,r,plan,actions,pointer,tone,*,fx=None,age=1.,animate=True,now=None):
    now=time.monotonic() if now is None else now
    boxes=button_rects(r,plan,actions)
    for j,((box,key),(title,_)) in enumerate(zip(boxes,actions)):
        st=fx.states.get(key) if fx else None
        hover=clamp(st.hot.x,0,1) if st else 0.
        down=clamp(st.down.x,0,1) if st else 0.
        near=st.near if st else 0.
        focused=bool(fx and fx.focus==key)
        primary=key in ('privacy','folder','copy_image','copy_translation','webmail','retry_lyrics','outputs','again','focus','pause','source','drive')
        color=theme.status('error') if key=='end' else tone
        feedback=fx.result if fx and fx.result and fx.result[0]==key else None
        symbol=key
        shake=0.
        if feedback:
            _,kind,caption,stamp=feedback
            elapsed=now-stamp
            if kind in ('busy','success','error'):
                title=caption;symbol='retry' if kind=='error' else kind
                color=theme.status('error' if kind=='error' else 'success' if kind=='success' else 'info')
                if animate and kind=='error':
                    shake=math.sin(35*elapsed)*2.4*(1.-smooth(elapsed/.34))
                primary=True
        k=smooth((age-.16-.04*j)/.19) if animate else 1.
        if k<=.001:
            continue
        p.save();p.setOpacity(p.opacity()*k)
        aim=fx.light if fx and fx.light is not None else pointer
        cx=clamp((aim.x()-box.center().x())*.035,-1.4,1.4)*near if aim is not None and animate else 0.
        p.translate(box.center()+Pt(cx+shake,(1.-k)*6+(-1.25*hover+2*down if animate else 0.)))
        scale=(1.+.018*hover-.047*down-.035*(1.-k)) if animate else 1.
        p.scale(scale,scale);p.translate(-box.center())
        # 一层有色雾面和局部光斑。未悬停时不画白色凸边或底部投影。
        radius=10.
        face=box.adjusted(.6,1.,-.6,-1.)
        path=QtGui.QPainterPath();path.addRoundedRect(face,radius,radius)
        weight=.125 if primary else .050
        base=color if primary or key=='end' else theme.text()
        p.fillPath(path,alpha(base,weight+.048*hover+.04*down))
        p.save();p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        if aim is not None and near:
            pool(p,aim,box.width()*.7,color,(.12 if primary else .095)*near)
        if animate and st and 0<=now-st.ripple<.45:
            f=(now-st.ripple)/.45
            pool(p,st.origin,box.width()*f+.3,color,.18*(1-f))
            p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(pen(alpha(color,.36*(1-f)),1.5))
            p.drawEllipse(st.origin,box.width()*f,box.width()*f)
        p.restore()
        if hover>.005 or primary:
            p.strokePath(path,pen(alpha(color,.095+.32*hover),.85))
        if focused:
            p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(pen(tone,1.6));p.drawRoundedRect(box.adjusted(-2,-2,2,2),radius+2,radius+2)
        ink=mix(theme.text(),color,.8 if primary else .075)
        if key=='end':ink=color
        px=12 if box.width()>=82 else 11
        fm=ui_metrics(px,W.DemiBold)
        has_icon=box.width()>fm.horizontalAdvance(title)+31
        text=fm.elidedText(title,Qt.TextElideMode.ElideRight,max(1,int(box.width()-14-(21 if has_icon else 0))))
        if has_icon:
            x=box.center().x()-fm.horizontalAdvance(text)/2-4
            u=(now*2)%2 if symbol=='busy' and animate else hover if animate else 0.
            action_icon(p,symbol,title,Pt(x,box.center().y()),ink,u,down)
        p.setFont(ui_font(px,W.DemiBold));p.setPen(ink)
        p.drawText(box.translated(10 if has_icon else 0,0),CENTER,text)
        p.restore()


def paint_close(p,box,fx,color,fraction):
    st=fx.states.get('@close') if fx else None
    hot=clamp(st.hot.x,0.,1.) if st else 0.
    p.save();p.translate(box.center());p.scale(1+hot*.08,1+hot*.08)
    p.setBrush(theme.text(.105*hot));p.setPen(pen(theme.text(.09+.09*hot),1.))
    p.drawEllipse(Pt(),10.5,10.5)
    if fraction is not None:
        p.setPen(pen(alpha(color,.45+.34*hot),1.25));p.drawArc(R(-10.5,-10.5,21,21),90*16,-int(5760*fraction))
    if fx and fx.focus=='@close':
        p.setPen(pen(color,1.4));p.setBrush(Qt.BrushStyle.NoBrush);p.drawEllipse(Pt(),13.,13.)
    p.rotate(60*hot if fx and fx.animated else 0.)
    if st and fx.animated:
        p.scale(1.-.22*st.down.x,1.-.22*st.down.x)
    p.setPen(pen(theme.text(.64+.36*hot),1.45))
    for d in (-1,1):p.drawLine(Pt(-3.2,d*3.2),Pt(3.2,-d*3.2))
    p.restore()


def paint_card(p,r,row,plan,close,pointer,opacity,age,animate,fraction,*,fx=None,queue=0):
    p.save();now=time.monotonic();tone=row.color
    left=r.left();top=r.top();w=r.width();cx=left+plan.inset*.5+2
    def show(delay):
        k=smooth((age-delay)/.16) if animate else 1.
        p.setOpacity(opacity*k)
        return (1.-k)*4
    def text(box,s,px,ink,weight=W.Medium):
        p.setFont(ui_font(px,weight));p.setPen(ink)
        p.drawText(box,Qt.AlignmentFlag.AlignVCenter,ui_metrics(px,weight).elidedText(s,Qt.TextElideMode.ElideRight,max(1,int(box.width()))))
    dy=show(.015)
    if plan.small:
        mark(p,row.kind,row.glyph,Pt(left+24,top+21+dy),tone,age,animate,.72)
        text(R(left+46,top+dy,w-95,42),plan.lines[0],12,theme.text())
        paint_close(p,close,fx,tone,fraction);p.restore();return
    tight=bool(plan.buttons and not plan.wide)
    cy=top+(r.height()/2 if plan.wide and not plan.gauge else 28 if tight else 34)
    center=Pt(cx,cy+dy)
    if fx and fx.light is not None and animate:
        center+=Pt(clamp((fx.light.x()-cx)*.015,-1.,1.),clamp((fx.light.y()-cy)*.026,-1.,1.))
    rad=19 if plan.inset>=60 else 16 if plan.inset>=52 else 14
    pool(p,center,rad*1.95,tone,.10+(.045*math.sin(age*2.8) if animate else 0.))
    mark(p,row.kind,row.glyph,center,tone,age,animate,(rad+2)/18.)
    dy=show(.045)
    x=left+plan.inset
    end=r.right()-(plan.lane+66 if plan.wide else 46)-(46 if queue else 0)
    heading_y=top+(7 if tight else 12)+dy
    status=row.label
    if row.started:
        sec=max(0,int(time.time()-row.started))
        status+=f' · {sec//60:02}:{sec%60:02}'
    status_w=min((end-x)*.62,ui_metrics(11,W.DemiBold,True).horizontalAdvance(status)+8)
    title_w=max(0.,end-x-status_w-12)
    header=ui_metrics(11,W.DemiBold).elidedText(row.title,Qt.TextElideMode.ElideRight,int(title_w))
    text(R(x,heading_y,title_w,18),header,11,theme.text2(),W.DemiBold)
    sx=x+ui_metrics(11,W.DemiBold).horizontalAdvance(header)+14
    if status:
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(tone);p.drawEllipse(Pt(sx-5,heading_y+9),1.7,1.7)
        box=R(sx,heading_y,min(status_w,end-sx),18)
        if fx and any(c.isdigit() for c in status):
            display=ui_metrics(11,W.DemiBold,True).elidedText(status,Qt.TextElideMode.ElideRight,max(1,int(box.width()-4)))
            fx.digits.draw(p,'status',box,display,11,tone,animate,now)
        else:
            text(box,status,11,tone,W.DemiBold)
    if queue and fx and not fx.next_box.isEmpty():
        nb=fx.next_box
        nxt=fx.states.get('@next')
        hot=nxt.hot.x if nxt else 0.
        p.setPen(pen(tone if fx.focus=='@next' else theme.stroke(),1.));p.setBrush(alpha(tone,.07+.12*hot));p.drawRoundedRect(nb,10,10)
        p.setFont(ui_font(10,W.DemiBold));p.setPen(tone);p.drawText(nb,CENTER,f'+{queue}  ›')
    paint_close(p,close,fx,tone,fraction)
    if fx and fx.result and fx.result[1]=='error':
        explanation=fx.error or '操作未完成，请重试'
    else:
        explanation=''
    for j,value in enumerate(plan.lines):
        dy=show(.072+.026*j)
        box=R(x,top+(26 if tight else 31)+21*j+dy,w-plan.inset-(plan.lane+61 if plan.wide else 16),21)
        if explanation and j==0:
            text(box,explanation,plan.font_size,theme.status('error'))
        else:
            p.setFont(ui_font(plan.font_size,W.Medium));p.setPen(theme.text());p.drawText(box,Qt.AlignmentFlag.AlignVCenter,value)
    if plan.gauge:
        y=top+(29 if tight else 35)+len(plan.lines)*21
        v=fx.gauge.x if fx else row.value
        p.setPen(pen(theme.stroke(True),3.));p.drawLine(Pt(x,y),Pt(end,y))
        p.setPen(pen(tone,3.));p.drawLine(Pt(x,y),Pt(x+(end-x)*clamp(v,0.,1.),y))
    if plan.picture:
        p.drawPixmap(int(x),int(top+34+21*len(plan.lines)),row.image)
    if row.actions:
        p.setOpacity(opacity)
        paint_buttons(p,r,plan,row.actions,pointer,tone,fx=fx,age=age,animate=animate,now=now)
    elif plan.hovered and row.route[0]!='@close':
        show(.12)
        label={'agents':'查看任务详情','mail':'查看邮件提醒','download':'查看下载记录','translate':'查看翻译',
               'update':'查看版本说明','error':'查看处理选项','proxy':'查看网络状态'}.get(row.kind,'查看详情')
        p.setFont(ui_font(11,W.DemiBold));p.setPen(tone)
        p.drawText(r.adjusted(14,r.height()-32,-21,-10),Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,label+'   ›')
    p.restore()
