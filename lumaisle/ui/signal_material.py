"""局部遮蔽：沿用宿主透明画布，渐变只覆盖下拉区域，避免重复采样桌面。"""
from PySide6 import QtCore, QtGui
from .theme import theme
from .lyric_flow import alpha,mix,pool
from .anim import clamp


def veil(p, path, body, sheet, above, color, gaze=None, reading=False):
    if sheet.isEmpty():
        return
    p.save();p.setClipPath(path,QtCore.Qt.ClipOperation.IntersectClip)
    sign=-1 if above else 1
    y=body.top() if above else body.bottom()
    shade=mix(theme.tint(),QtGui.QColor('#0b101b' if theme.dark else '#f5f8fe'),.7)
    g=QtGui.QLinearGradient(0,y-18*sign,0,y+max(sheet.height(),36)*sign)
    cut=18/(max(sheet.height(),36)+18)
    g.setColorAt(0,alpha(shade,0));g.setColorAt(cut,alpha(shade,.85));g.setColorAt(1,alpha(shade,.97 if reading else .94))
    area=sheet.adjusted(-2,-18 if not above else 0,2,18 if above else 0)
    p.fillRect(area,g)
    p.setClipRect(area,QtCore.Qt.ClipOperation.IntersectClip)
    dx=clamp(gaze.x()*.054,-10,10) if gaze is not None else 0
    dy=clamp(gaze.y()*.07,-4,4) if gaze is not None else 0
    pool(p,QtCore.QPointF(sheet.x()+32+dx,y+sign*36+dy),min(48.,sheet.height()*.69),color,.075 if not reading else .052)
    p.restore()
