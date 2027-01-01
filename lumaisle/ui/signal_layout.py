"""按实际岛宽规划文字与操作区。绘制和点击始终使用相同的未变形矩形。"""
from __future__ import annotations
from dataclasses import dataclass
from functools import lru_cache
from PySide6.QtCore import QRectF as Rect
from .theme import W, ui_metrics


@lru_cache(maxsize=64)
def widths(actions):
    fm = ui_metrics(12,W.DemiBold)
    return tuple(max(80, fm.horizontalAdvance(label)+46) for label,_ in actions)


@dataclass(frozen=True)
class Plan:
    width: int
    lines: tuple
    hovered: bool
    notice: bool
    small: bool = False
    buttons: bool = False
    gauge: bool = False
    picture: bool = False
    wide: bool = False
    lane: int = 0
    inset: int = 0
    font_size: int = 13
    stacked: bool = False

    @property
    def height(self):
        if self.small:
            return 42
        actions = 0 if self.wide or not self.buttons else (77 if self.stacked else 39)
        if not self.notice:
            return 42 + 18*(len(self.lines)-1)+actions
        return ((39 if self.buttons and not self.wide else 51) + 21*len(self.lines)+actions+(21 if self.hovered and not self.buttons else 0)
                +(10 if self.gauge else 0)+(62 if self.picture else 0))


def layout(row, width, hovered, notice, wrap):
    width = int(width)
    actions = row.actions
    lane = sum(widths(actions))+8*(len(actions)-1) if actions else 0
    inset = 64 if width>=520 else 55 if width>=360 else 48
    wide = bool(notice and width>=520 and width-inset-lane>=248 and row.image is None)
    font = 14 if width>=520 else 13
    if notice:
        body = row.summary or ('已隐藏结果预览，可点击查看。' if row.kind=='agents' else row.title)
        room = width-inset-(lane+61 if wide else 19)
        lines = wrap(body,room,8 if hovered else 4,font,W.Medium,filename=row.kind=='download' and '\n' not in body)
        # 有操作按钮的长消息优先给予正文整行宽度。
        if wide and actions and len(lines)>2:
            wide=False
            lines = wrap(body,width-inset-19,8 if hovered else 4,font,W.Medium,filename=row.kind=='download')
    else:
        label = min(width*.39, ui_metrics(11,W.DemiBold).horizontalAdvance(row.label)+2) if row.label else 0
        lines = wrap(row.title,width-66-label-(18 if width>=208 else 0),3 if hovered else 2,12,W.DemiBold,filename=row.kind=='download')
    short = notice and row.kind in ('keyboard','mic','quick','record') and not actions and len(lines)==1 and ui_metrics(12,W.Medium).horizontalAdvance(lines[0])<width-88
    return Plan(width,lines or ('',),hovered,notice,short,bool(actions),row.value is not None,row.image is not None,
                wide,lane,inset,font,len(actions)>=3 and width<285)


def close_rect(r,plan):
    y=r.center().y()-15 if plan.wide or plan.small else r.top()+(2 if plan.buttons else 6)
    return Rect(r.right()-43,y,30,30)


def button_rects(r,plan,actions):
    if not actions:
        return []
    # 横向模式右对齐；双层模式两端对齐。图标、文字宽度决定按钮配比。
    if plan.stacked:
        return [(Rect(r.left()+14+j*(r.width()-34)/2,r.bottom()-82,(r.width()-34)/2,32),key)
                if j<2 else (Rect(r.left()+14,r.bottom()-44,r.width()-28,32),key)
                for j,(_,key) in enumerate(actions)]
    if plan.wide:
        left = r.right()-51-plan.lane
        y = r.center().y()-17
        sizes = widths(actions)
    else:
        w = min(r.width()-30,max(plan.lane, 390 if len(actions)>1 else 175))
        left = r.right()-15-w
        y = r.bottom()-43
        factor = (w-8*(len(actions)-1))/sum(widths(actions))
        sizes = [v*factor for v in widths(actions)]
    result=[]
    for (_,key),w in zip(actions,sizes):
        result.append((Rect(left,y,w,34),key))
        left += w+8
    return result
