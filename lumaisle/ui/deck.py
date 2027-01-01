"""收起态组件排版与绘制。编辑器预览与真实岛身使用同一份测量、命中和降级规则。"""
from __future__ import annotations

import math
import time
from PySide6 import QtCore, QtGui

from ..core.config import DEFAULTS
from .anim import clamp, smooth
from .aurora import pen, star
from .lyric_flow import alpha, mix, pool
from .theme import G, W, theme, ui_font, icon_font
from .widgets import fmt_bytes

Qt = QtCore.Qt
Rect, Pt = QtCore.QRectF, QtCore.QPointF
Path, Color = QtGui.QPainterPath, QtGui.QColor
CENTER = Qt.AlignmentFlag.AlignCenter
NONE = Qt.PenStyle.NoPen
NAMES = {'pet':'小脸', 'clock':'时钟', 'date':'日期', 'weather':'微型天气', 'jobs':'任务台',
         'cpu':'CPU 趋势', 'net':'网速', 'cover':'封面', 'lyrics':'歌词', 'bars':'频谱', 'play':'播放键'}
ORDER = {'idle': ('pet','clock','date','weather','jobs','cpu','net'),
         'music': ('cover','lyrics','bars','play','jobs','pet','clock','weather')}
PRESETS = {'idle': {'陪伴': ('pet','clock','date','weather','jobs'), '简约': ('clock','date','weather','jobs'),
                    '效率': ('clock','cpu','net','jobs'), '专注': ('pet','jobs')},
           'music': {'标准': ('cover','lyrics','bars','play','jobs'), '纯歌词': ('lyrics',),
                     '陪伴': ('pet','lyrics','play','jobs'), '律动': ('bars','lyrics','cover','play')}}
SIZES = dict(pet=53, clock=52, date=64, weather=85, cpu=77, net=73, cover=32, bars=26, play=28)
GAP = 9
TASK_WIDTH = 26  # 圆环直径 20，左右各保留 3；点击热区仍由 Symbiosis 提供 30。


def normalize(scene, values):
    out = []
    for key in values if isinstance(values, (list, tuple)) else ():
        if isinstance(key, str) and key in ORDER[scene] and key not in out:
            out.append(key)
    if scene == 'music' and 'lyrics' not in out:
        out.insert(0, 'lyrics')
    if not out or scene == 'idle' and not any(k not in ('jobs','weather') for k in out):
        return list(DEFAULTS['island'][scene+'_modules'])
    return out


def modules(c, scene):
    keys = c.music_modules if scene == 'music' else c.idle_modules
    return [key for key in keys if (key != 'jobs' or c.jobs) and (key != 'weather' or c.weather)]


def sizes(c, scene):
    return {k: (0 if k == 'lyrics' else
                (41 if scene == 'music' else 72 if len(c.jobs)>1 else 154) if k == 'jobs' else SIZES[k])
            for k in modules(c, scene)}


def width(c, scene, lyric_width=0.):
    cells = sizes(c, scene)
    # 日期夹在其它模块之间时，任务接管后由岛身原有弹簧收回多余的 38 px。
    # 位于最末端时保持外壳不变，避免短任务让时钟和岛身反复改变宽度。
    if (scene == 'idle' and 'date' in cells and next(reversed(cells)) != 'date'
            and c.inline and c.inline.route):
        cells['date'] = TASK_WIDTH
    return max(110., sum(cells.values())+GAP*(len(cells)-1)+24+lyric_width)


def layout(c, scene, r):
    cells = sizes(c, scene)
    limit = max(1., r.width()-24-c._badges_w()+12)
    def used():
        return sum(cells.values())+max(0, len(cells)-1)*GAP
    occupied = scene == 'idle' and 'date' in cells and c.inline and c.inline.primary
    if scene == 'idle' and 'date' in cells:
        # 宽度弹簧与图标交接有不同节奏。收放期间只借用可用空间，不能把任务或天气挤掉一帧。
        full = SIZES['date']
        room = limit - used() + full
        phase = smooth(c.inline.morph.x) if occupied else 0.
        if room >= TASK_WIDTH - .5:
            cells['date'] = min(room, full - (full-TASK_WIDTH)*phase)
    reserve = min(132., limit*.57) if 'lyrics' in cells else 0.
    if used()+reserve > limit and 'jobs' in cells:
        cells['jobs'] = 41
    # 窄屏先让位给正文、播放和任务按钮，不缩小命中区或把组件堆在一起。
    priority = ('date','net','cpu','weather','clock','bars','pet','cover','jobs','play')
    if occupied:
        # 任务接管日期后，窄屏优先保留它及其命中区。
        cells['date'] = max(TASK_WIDTH, min(cells['date'], room))
        priority = ('net','cpu','weather','pet','jobs','clock','date')
    for key in priority:
        if used()+reserve <= limit or len(cells)<=1:
            break
        if key in cells and (key != 'clock' or scene == 'music' or 'pet' in cells):
            del cells[key]
    if 'lyrics' in cells:
        cells['lyrics'] = max(0., limit-used())
    slack = max(0., limit-used())
    gap = GAP
    if scene == 'idle' and c.reading and len(cells) > 1:
        # 空闲横排也向两侧舒展，只改变项目间隙，不拉伸小脸、数字和天气图标。
        extra = slack/(len(cells)-1)
        if occupied:
            extra = min(5., extra)
        gap += extra
        slack -= extra*(len(cells)-1)
    x = r.x()+12+slack/2
    result = {}
    for key, w in cells.items():
        result[key] = Rect(x,r.y(),w,r.height())
        x += w+gap
    return result


def text(p, rect, value, px, color, weight=W.Medium):
    p.setFont(ui_font(px,weight,num=True))
    p.setPen(color)
    p.drawText(rect, CENTER, p.fontMetrics().elidedText(value,Qt.TextElideMode.ElideRight,int(rect.width())))


def moon_phase(epoch):
    # 2000-01-06 18:14 UTC 朔月；平均朔望月，供小图标近似显示。
    return ((epoch-947182440.)/(29.530588853*86400)) % 1.


def _moon(p, center, radius, wall):
    phase = moon_phase(wall)
    p.setPen(NONE)
    p.setBrush(Color(175,193,243,72))
    p.drawEllipse(center, radius, radius)
    lit = Path()
    for side in (1, -1):
        for j in range(17):
            dy = (j/8-1)*side
            dx = math.sqrt(max(0., 1-dy*dy)) * (1. if side>0 else math.cos(math.tau*phase))
            pt = center+Pt(dx*radius*(1 if phase<.5 else -1),dy*radius)
            if j==0 and side==1:
                lit.moveTo(pt)
            else:
                lit.lineTo(pt)
    p.fillPath(lit, Color('#f9f4d8'))


def weather(p, box, c, now):
    code = c.weather_code or '03d'
    wall = time.time()
    rise, sets = c.sunrise, c.sunset
    night = code.endswith('n')
    solar = bool(rise and sets and rise < sets and rise-12*3600 <= wall <= sets+12*3600)
    if solar:
        night = not rise <= wall < sets
    dusk = max(0., 1.-min(abs(wall-rise),abs(wall-sets))/3000.) if solar else 0.
    motion = c.fx.on('weather')
    t = now if motion else 0.
    p.save()
    p.translate(box.center())
    sky = Rect(-41,-15,82,30)
    mask = Path();mask.addRoundedRect(sky, 13, 13)
    p.setClipPath(mask, Qt.ClipOperation.IntersectClip)
    top = Color('#273468' if night else '#3774a5')
    bottom = mix(Color('#5261a0' if night else '#6ab2c3'),Color('#f8a256'),dusk)
    g = QtGui.QLinearGradient(0,-15,0,15)
    g.setColorAt(0,top);g.setColorAt(1,bottom)
    p.fillPath(mask,g)
    p.setPen(NONE)
    if night:
        for j in range(5):
            star(p,-34+j*7,-11+(j*7)%10,1.35+.38*math.sin(t*1.5+j),Color(246,248,255,195))
        _moon(p,Pt(-23,-3),6.8,wall)
    else:
        phase = clamp((wall-rise)/(sets-rise),0.,1.) if solar else .5
        sun = Pt(-29+12*phase, 2.-7*math.sin(math.pi*phase))
        pool(p,sun,15.,Color('#ffd891'),.66+.09*math.sin(t*1.35))
        p.setBrush(Color('#fff0b4'));p.drawEllipse(sun,5.3,5.3)
    if code[:2] != '01':
        for j in range(2):
            cx = -23+math.sin(t*(.46+.14*j)+j*2)*5
            y = -4+j*3
            p.setBrush(Color(236,244,255,145+85*j))
            p.drawRoundedRect(Rect(cx-11,y,22,5),2.5,2.5)
            p.drawEllipse(Pt(cx-2,y),5,3.8);p.drawEllipse(Pt(cx+4,y+1),3,2.8)
    water = Path(Pt(-41,10));water.cubicTo(-21,4,12,15,41,9);water.lineTo(41,17);water.lineTo(-41,17)
    p.fillPath(water,Color(12,42,79,85))
    if code[:2] in ('09','10','11','13'):
        snow = code.startswith('13')
        for j in range(7):
            f = (t*((.50 if snow else 1.25)+.11*(j%3))+.379*j)%1
            x = -33+j*4.3+(math.sin(t+j)*1.7 if snow else -2*f)
            y = 2+f*10
            col = Color(243,249,255,150+42*(j%3))
            if snow:
                p.setPen(NONE);p.setBrush(col);p.drawEllipse(Pt(x,y),.56+.32*(j%3),.56+.32*(j%3))
            elif f < .76:
                p.setPen(pen(col,1.05));p.drawLine(Pt(x,y),Pt(x-.6,y+2.1))
            else:
                p.setPen(pen(alpha(col,(1-f)*3.4),.7));p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(Pt(x,11),2+9*(f-.76),.8)
        if code.startswith('11'):
            p.setPen(pen(Color('#ffec99'),1.3));p.drawPolyline([Pt(-18,3),Pt(-21,7),Pt(-17,7),Pt(-20,11)])
    elif code.startswith('50'):
        p.setPen(pen(Color(241,250,255,165)))
        for j in range(2):
            cx=-21+3*math.sin(t+j);p.drawLine(Pt(cx-11,6+j*3),Pt(cx+11,6+j*3))
    shade = QtGui.QLinearGradient(-15,0,26,0)
    shade.setColorAt(0,Color(13,29,54,0));shade.setColorAt(1,Color(13,29,54,144))
    p.fillPath(mask,shade)
    text(p,Rect(-5,-14,42,28),str(c.weather[1]),13,Color('white'),W.DemiBold)
    p.restore()


def job_chip(p, box, c, now):
    job = c.jobs[0]
    count = len(c.jobs)
    tone = theme.status(job.tone) if job.tone else theme.accent_text()
    h = 31 if box.width()>100 else 24
    r = Rect(box.x(),box.center().y()-h/2,box.width(),h)
    c.work_rect = r
    key = (job.page, job.key, job.tone)
    if c._job_key != key:
        c._job_key,c._job_since = key,now
    t = now-c._job_since if c.fx.on('alerts') else 0.
    p.save();p.setClipRect(r.adjusted(-1,-1,1,1),Qt.ClipOperation.IntersectClip)
    p.setPen(NONE);p.setBrush(alpha(tone,.20 if c.work_hover else .105));p.drawRoundedRect(r,11,11)
    if job.tone=='warning':
        pool(p,Pt(r.x()+14,r.center().y()),22,tone,.09+.20*math.sin(min(t,1.6)*math.pi/.8)**2)
    elif c.fx.on('alerts'):
        x = r.x()-12+(t*.48%1)*(r.width()+24)
        light=QtGui.QLinearGradient(x-12,0,x+12,0)
        for loc, opacity in ((0,0),(.62,.8),(1,0)):
            light.setColorAt(loc,alpha(tone,opacity))
        p.fillRect(Rect(r.x()+9,r.bottom()-1.5,r.width()-18,1.15),light)
    p.setFont(icon_font(13));p.setPen(tone)
    p.drawText(Rect(r.x()+4,r.y(),20,h),CENTER,job.glyph)
    if r.width()>100 and count==1:
        caption=job.status if job.page in ('msg','agents') else job.chip
        for label,y,px,col in ((job.title,-7,11,theme.text()),(caption,6,10,tone)):
            p.setFont(ui_font(px,W.Medium));p.setPen(col)
            p.drawText(Rect(r.x()+27,r.center().y()+y-7,r.width()-31,14),Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(label,Qt.TextElideMode.ElideRight,int(r.width()-33)))
    else:
        label = str(count) if r.width()<56 else f'{count} 项'
        if count==1:
            label = ('!' if job.tone=='warning' else '1') if r.width()<56 else job.chip
        text(p,r.adjusted(21,0,-3,0),label,11,tone,W.DemiBold)
    p.restore()


def widget(p, key, box, c, now, a):
    p.save()
    p.setOpacity(a)
    if key == 'pet':
        center = box.center()
        target = c.look + c._deck_center-center
        if c.fx.on('pet') and not c.near and c.weather_rect and (now%19)<1.25:
            target = c.weather_rect.center()-center
        if c.fx.on('pet') and not c.near and c.work_rect and c.jobs and c.jobs[0].tone=='warning':
            target = c.work_rect.center()-center
        c.pet.spread=c.pet.tilt=0.
        # 陪伴小脸仍由同一个 PetFace 绘制。跟随天气和提示时暂时放宽远距离限制。
        if not c.near and abs(target.y()) < 2:
            target.setX(clamp(target.x(),-110.,110.))
        c.pet.paint(p,center.x(),center.y()-.5,1.,1.,target,c.near)
    elif key=='clock':
        c.fx.clock(p,box.translated(-13,0),1.)
    elif key=='date':
        wall=time.localtime()
        # 日期恢复时整行淡入，不在过渡中闪出省略号。
        full = SIZES['date']
        label = Rect(box)
        label.setWidth(full)
        label.moveCenter(box.center())
        p.setOpacity(a*smooth((box.width()-TASK_WIDTH)/(full-TASK_WIDTH)))
        text(p,label,f'{wall.tm_mon}/{wall.tm_mday} 周{"一二三四五六日"[wall.tm_wday]}',11,theme.text(.75))
    elif key=='weather':
        weather(p,box,c,now)
    elif key=='jobs':
        job_chip(p,box,c,now)
    elif key=='cpu':
        from .history_plot import trend_path
        value=c.monitor.get('cpu')
        text(p,box.adjusted(0,0,-35,0),f'{value:.0f}%' if value is not None else 'CPU',12,theme.text())
        data=c.monitor.get('history',{}).get('cpu',[])[-10:]
        if len(data)>1 and None not in data:
            p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(pen(theme.accent_text(),1.55))
            p.drawPath(trend_path([Pt(box.right()-33+j*32/(len(data)-1),box.center().y()+9-v*.18) for j,v in enumerate(data)]))
    elif key=='net':
        for j,name in enumerate(('net_up','net_down')):
            v=c.monitor.get(name)
            label=('↑ ' if j==0 else '↓ ')+(fmt_bytes(v,True) if v is not None else '—')
            text(p,Rect(box.x(),box.center().y()-14+j*14,box.width(),14),label,10,theme.text2() if not j else theme.accent_text())
    p.restore()
