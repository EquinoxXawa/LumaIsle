"""设置内的隔离通知预览。只绘制虚构数据，无系统动作、提示音和状态写入。"""
import time
from PySide6 import QtCore, QtGui, QtWidgets
from ..core.config import cfg
from .anim import Motion, smooth
from .reading import plan_for
from .fluid_controls import paint_card
from .signal_layout import close_rect, button_rects
from .signal_material import veil
from .interaction_state import Interaction
from .meter import Meter
from .signal_icons import mark
from .lyric_flow import pool,alpha
import math
from .symbiosis import Row
from .theme import G, W, theme, ui_font, icon_font

SAMPLES = (
    ('Agent','agents',G.CHECK,'本机 Agent','已完成','已完成界面检查，所有示例任务均已结束。','success'),
    ('邮件','mail',G.MAIL,'光屿设计组','新邮件','周五下午的设计评审已改至三楼会议室。','info'),
    ('下载','download',G.DOWN,'下载','保存完成 · 24 MB','LumaIsle-demo.zip','success'),
    ('设备','device',G.BT,'无线设备','电量 85%','蓝牙耳机已连接','info'),
    ('摄像头','privacy','\ue722','隐私保护','使用中 · 00:03','Windows 相机正在使用摄像头','error'),
    ('网络','network',G.GLOBE,'网络连接','已恢复','Windows 报告互联网连接已恢复。','info'),
    ('音量','volume',G.VOLUME,'系统音量','65%','', 'info'),
    ('亮度','brightness',G.SUN,'显示器亮度','80%','', 'warning'),
    ('消息','message',G.MESSAGE,'项目群','3 条消息','设计评审：新的界面预览已经就绪。','info'),
    ('翻译','translate',G.TRANSLATE,'快速翻译','已完成','译文  你好，光屿。\n原文  Hello, LumaIsle.','info'),
    ('计时','timer',G.CHECK,'倒计时','已结束','已完成 25 分钟专注。','success'),
    ('麦克风','privacy',G.LIVE,'隐私保护','使用中 · 00:08','示例会议正在使用麦克风','warning'),
    ('屏幕捕获','privacy',G.MONITOR,'隐私保护','使用中','屏幕捕获已开始，敏感消息已隐藏。','error'),
    ('截图','capture',G.IMAGE,'截图','已保存','LumaIsle-sample.png · 2560 × 1440','info'),
    ('电源','power',G.BOLT,'电源','电池供电','电量剩余 32%','warning'),
    ('长回执','agents',G.CHAT,'本机 Agent','需确认','界面检查已结束。长消息会按照可用空间换行，悬停时保留当前内容。\n请检查导出设置及保存位置，随后返回原会话继续操作。','warning'),
    ('异常','error',G.PULSE,'后台服务','连接异常','未连接到服务，请检查网络。','error'),
)


class SignalPreview(QtWidgets.QWidget):
    """与实岛共用绘制器、动画和命中计算，绝不连接系统动作。"""
    def __init__(self):
        super().__init__()
        self.timer=QtCore.QTimer(self,interval=16,timeout=self.update)
        self.setFixedHeight(218)
        self.setMouseTracking(True)
        self.index=0
        self.layout_index=1
        self.speed=1.
        self.intensity=1
        self.pointer=None
        self.hitboxes=[]
        self.lab_action='enter'
        self.replay()

    def replay(self,index=None,action='enter'):
        if index is not None:
            self.index=index
        self.lab_action=action
        self.since=self.last=time.monotonic()
        self.fx=Interaction()
        self.meter=Meter()
        self.hitboxes=[]
        self.pointer=None
        self.setAccessibleName('模拟通知：'+SAMPLES[self.index][0])
        if self.isVisible():
            self.timer.start()
        self.update()

    def showEvent(self,event):
        self.replay()

    def hideEvent(self,event):
        self.timer.stop()

    def mouseMoveEvent(self,event):
        self.pointer=event.position()
        self.timer.start()

    def leaveEvent(self,event):
        self.pointer=None
        self.timer.start()

    def mousePressEvent(self,event):
        for box,key in self.hitboxes:
            if box.contains(event.position()):
                self.fx.press(key,event.position());self.timer.start();return

    def mouseReleaseEvent(self,event):
        key=self.fx.held;self.fx.release()
        if key and any(k==key and rect.contains(event.position()) for rect,k in self.hitboxes):
            if key=='@close':
                self.replay(action='exit')
            else:
                self.fx.feedback(key,'success','已演示');self.timer.start()

    def paintEvent(self,event):
        now=time.monotonic();elapsed=(now-self.since)*self.speed
        dt=min(.05,max(0.,now-self.last));self.last=now
        animate=bool(not Motion.reduced and cfg.get('signals.motion',1)!=2 and cfg.get('effects.enabled',True)
                     and cfg.get('effects.alerts',True) and cfg.get('effects.level',2)!=0)
        action=self.lab_action
        looping=action=='series'
        age=elapsed%1.7 if looping else elapsed
        index=(self.index+int(elapsed/1.7))%len(SAMPLES) if looping else self.index
        label,kind,glyph,title,status,body,tone=SAMPLES[index]
        actions={'timer':(('休息 5 分钟','rest'),('再来一次','again')),'privacy':(('访问记录','privacy'),('系统权限','permissions')),
                 'download':(('打开目录','folder'),('下载记录','details')),'mail':(('打开邮箱','webmail'),),
                 'translate':(('复制译文','copy_translation'),),'capture':(('复制图片','copy_image'),('打开目录','folder')),
                 'error':(('重试','retry_lyrics'),)}.get(kind,())
        control=kind in ('volume','brightness')
        if action in ('press','hover','success','failure') and not actions and not control:
            actions=(('查看详情','details'),)
        value=.85 if kind=='device' else .32 if kind=='power' else None
        row=Row(kind,glyph,title,status,('',None),tone,body,actions,value)
        w=(324,438,704)[self.layout_index]
        plan=plan_for(row,w,False,True)
        h=(65 if kind=='brightness' or action in ('success','failure') else 50) if control else plan.height
        R=QtCore.QRectF;Pt=QtCore.QPointF;A=QtCore.Qt.AlignmentFlag
        factor=min(1.,(self.width()-36)/w,(self.height()-28)/(h+48))
        if factor<=0:return
        k=smooth(age/.30) if animate and action=='enter' else 1.
        v=smooth((age-.055)/.32) if animate and action=='enter' else 1.
        if action=='exit':
            k=1-smooth((age-.19)/.31) if animate else 0.
            v=1-smooth((age-.03)/.28) if animate else 0.
        if looping and animate:
            v=.84+.16*smooth(age/.22)
        width=w*(.66+.34*k)
        ox=(self.width()-w*factor)/2;oy=(self.height()-(48+h)*factor)/2
        left=(w-width)/2
        header=R(left,0,width,48);rect=R(left,48,width,h)
        close=close_rect(rect,plan)
        boxes=button_rects(rect,plan,actions)
        pointer=(self.pointer-Pt(ox,oy))/factor if self.pointer is not None else None
        if boxes and self.pointer is None and action in ('press','hover','success','failure') and (age>.15 or not animate):
            key=boxes[0][1];pointer=boxes[0][0].center()
            if action=='press' and .25<age<.48 and not self.fx.held:self.fx.press(key,pointer)
            if age>=.48:self.fx.release()
            if action in ('failure','success') and (age>.34 or not animate) and not self.fx.result:
                self.fx.error='模拟失败 · 这不会执行实际操作'
                self.fx.feedback(key,'success' if action=='success' else 'error','已完成' if action=='success' else '重试')
        self.fx.step(boxes+[(close,'@close')],pointer,dt*self.speed,animate,now)
        self.fx.gauge.snap((value or 0.)*v)
        self.hitboxes=[(R(ox+b.x()*factor,oy+b.y()*factor,b.width()*factor,b.height()*factor),key)
                       for b,key in boxes+[(close,'@close')]] if v>.85 and not control else []
        if not animate or not self.fx.busy and age>.85 and not looping and not control and action=='enter' and not self.fx.result:
            self.timer.stop()
        if not self.isVisible() or elapsed> (6.76 if looping else 3.8 if control else 2.5) and not self.fx.busy:
            self.timer.stop()
        with QtGui.QPainter(self) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            stage=R(self.rect()).adjusted(1,1,-1,-1)
            path=QtGui.QPainterPath();path.addRoundedRect(stage,17,17);p.setClipPath(path)
            bg=QtGui.QLinearGradient(stage.topLeft(),stage.bottomRight())
            bg.setColorAt(0,QtGui.QColor('#102a37' if theme.dark else '#d0e4ed'))
            bg.setColorAt(1,QtGui.QColor('#27233f' if theme.dark else '#ded7f1'));p.fillPath(path,bg)
            strength=(.45,1.,1.65)[self.intensity]
            drift=math.sin(age*2.2)*19*strength if animate else 0.
            pool(p,Pt(86+drift,self.height()),192,row.color,.15*strength)
            pool(p,Pt(self.width()-70-drift,4),198,theme.accent,.15*strength)
            p.translate(ox,oy);p.scale(factor,factor)
            if animate and self.intensity==2:
                for j in range(7):
                    a=j*1.9+age*.7
                    pool(p,Pt(w*(.5+.6*math.cos(a)),42+36*math.sin(a)),7,row.color,.075)
            path=QtGui.QPainterPath();path.addRoundedRect(R(left,0,width,48+h*v),21,21)
            p.strokePath(path.translated(0,3),QtGui.QPen(QtGui.QColor(0,0,0,22),7))
            p.fillPath(path,theme.tint_brush(path.boundingRect()))
            p.fillPath(path,theme.ambient_brush(path.boundingRect()))
            p.strokePath(path,QtGui.QPen(theme.stroke(),1.));p.setClipPath(path)
            veil(p,path,header,R(left,48,width,h*v),False,row.color)
            p.setFont(ui_font(13,W.DemiBold));p.setPen(theme.text());p.drawText(R(left+46,0,width-90,48),A.AlignVCenter,'光屿  /  动效实验室')
            p.setPen(QtCore.Qt.PenStyle.NoPen);p.setBrush(theme.text(.94))
            for x in (left+19,left+29):
                lift=math.sin(age*5)*1.4 if animate else 0
                p.drawRoundedRect(R(x,19+lift,5,10),2.5,2.5)
            mark(p,kind,glyph,Pt(left+width-27,24),row.color,age,animate,.78)
            p.fillRect(R(left+18,47,width-36,1),alpha(row.color,.27))
            if control:
                level=(.65 if kind=='volume' else .80)
                if animate:
                    level=.12+(level-.12)*smooth(age/.77)+(.22*math.sin((age-.77)*4) if age>.77 else 0.)
                if pointer and rect.contains(pointer):level=max(0.,min(1.,(pointer.x()-left-59)/max(1.,width-118)))
                bar=self.meter;bar.post(dict(type=kind,value=level,name='内置显示器' if kind=='brightness' else ''))
                bar.step(now,dt,pointer,animate);bar.height.snap(h);bar.attach(header,False,R(0,0,w,320))
                if action in ('press','hover') and animate:
                    bar.hover.snap(1.)
                    if action=='press':bar.level.snap(.5+.35*math.sin(age*4))
                if action=='failure':
                    bar.name='模拟 · 设备不可用'
                    bar.muted=True
                elif action=='success':
                    bar.name='模拟 · 已调整'
                bar.now=age
                bar.at=0.
                bar.paint(p)
            elif v>0:
                paint_card(p,rect,row,plan,close,pointer,v,age if action!='exit' else 1.,animate,.75,fx=self.fx)
