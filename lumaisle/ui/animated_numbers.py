"""有界数字滚筒。只有变化的列移位，计时器、百分比与吞吐量共用。"""
import time
from PySide6 import QtCore
from .anim import smooth
from .theme import W, ui_font, ui_metrics


class Digits:
    def __init__(self):
        self.last = {}

    def moving(self):
        now=time.monotonic()
        return any(a!=b and now-start<.2 for a,b,start in self.last.values())

    def draw(self,p,key,rect,value,px,color,animate=True,now=None):
        now = time.monotonic() if now is None else now
        value = str(value)
        old,cur,stamp = self.last.get(key,(value,value,now))
        if value != cur:
            # 连续拖动不能每帧从零透明度开始，快速输入只保留最新目标。
            running = old!=cur and now-stamp<.11
            old,cur,stamp = (value if running else cur),value,now
        if len(self.last)>16:
            self.last.clear()
        self.last[key]=(old,cur,stamp)
        k=smooth((now-stamp)/.18) if animate and old!=cur else 1.
        p.save()
        p.setClipRect(rect.adjusted(-1,0,1,0),QtCore.Qt.ClipOperation.IntersectClip)
        p.setFont(ui_font(px,W.DemiBold,True));p.setPen(color)
        fm=ui_metrics(px,W.DemiBold,True)
        x=rect.right();a=p.opacity()
        direction=1 if (len(cur),cur)>=(len(old),old) else -1
        for j,char in enumerate(reversed(cur)):
            w = fm.horizontalAdvance('0' if char.isdigit() else char)
            x-=w
            box=QtCore.QRectF(x,rect.y(),w+1,rect.height())
            prev=old[-1-j] if j<len(old) else ' '
            if k<1 and prev!=char and char.isdigit() and prev.isdigit():
                p.setOpacity(a*(1-k))
                p.drawText(box.translated(0,-direction*k*px*1.18),QtCore.Qt.AlignmentFlag.AlignCenter,prev)
                p.setOpacity(a*k)
                box.translate(0,direction*(1-k)*px*1.18)
            p.drawText(box,QtCore.Qt.AlignmentFlag.AlignCenter,char)
            p.setOpacity(a)
        p.restore()
