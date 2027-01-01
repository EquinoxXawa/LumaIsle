"""同一块玻璃上的内容交接。仅保留旧内容一帧，裁切与点击始终只使用当前内容。"""
from PySide6 import QtGui,QtCore
from .anim import smooth
from .lyric_flow import mix


class Handoff:
    def __init__(self):
        self.reset()

    def reset(self):
        self.old=None
        self.start=-10.
        self.tint=None

    def capture(self,ui,now):
        if not ui.plans or ui.sheet.height()<20 or not ui.animate:
            return
        self.start=now
        self.tint=ui.primary.color
        r=QtCore.QRectF(ui.sheet)
        # 每次交接只画一次；缓存中没有桌面或主行内容。
        scale=min(2.,QtGui.QGuiApplication.primaryScreen().devicePixelRatio())
        image=QtGui.QImage(int(r.width()*scale)+1,int(r.height()*scale)+1,QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(scale);image.fill(0)
        with QtGui.QPainter(image) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            p.translate(-r.topLeft());ui.paint_rows(p,ui.sheet,snapshot=True)
        self.old=image

    def color(self,now,target):
        return mix(self.tint,target,smooth((now-self.start)/.26)) if self.tint else target

    def paint(self,p,r,now):
        if self.old is None:
            return 1.
        f=(now-self.start)/.25
        if f>=1:
            self.reset();return 1.
        p.save();p.setOpacity(1.-smooth(f/.48))
        p.drawImage(QtCore.QPointF(r.center().x()-self.old.deviceIndependentSize().width()/2,r.top()-f*12),self.old)
        p.restore()
        return smooth((f-.26)/.74)
