# -*- coding: utf-8 -*-
"""收起状态的内容（直接画在灵动岛上，不用子控件）。

三种内容，优先级：临时活动 > 正在播放 > 常态（时间 + 天气 + 未读小圆点）。
"""
from __future__ import annotations

import math
import time

from PySide6 import QtCore, QtGui

from ..core.config import cfg
from . import aurora, deck
from . import lyric_flow as flow
from .anim import Motion, clamp, ease_out, lerp, smooth
from .theme import KIND_COLORS, G, W, icon_font, theme, ui_font, ui_metrics
from .widgets import rounded_pixmap

Qt = QtCore.Qt
H_IDLE = 34
H_MEDIA = 36
H_ACT = 40
H_SUB = 60          # 实时字幕：上日语、下中文两行
SUB_HOLD_S = 7.0    # 最后一句字幕之后保留多久再回到原来的视图
W_TEXT = 640        # 显示歌词 / 实时字幕时的胶囊宽度（约为普通收起态的 3 倍）
LYRIC_SIZE_DEFAULT = 13
LYRIC_SIZE_MIN = 10
LYRIC_SIZE_MAX = 28
LYRIC_MAX_W = 800.0
# 胶囊画在 900px 宽的灵动岛窗口里；给徽标等右侧元素留出余量，避免放大歌词后被窗口裁切。
LYRIC_CAPSULE_MAX_W = 872.0

class PetFace:
    """原创小形象（极简「发光双眼」风格）。

    常态：默认（东张西望）· 好奇（看向哪边那只眼变高）· 困倦（一分钟没人理）· 眨眼 · 惊讶（新消息）。
    鼠标靠近时随机换一种表情（不与上次重复）：
      开心 · 眨眼 · 爱心 · 星星眼 · 害羞 · 嘟嘴 · 眯眼
    s 为缩放（灵动岛上 1.0，主页上更大）。"""

    MOODS = ["happy", "wink", "love", "star", "shy", "pout", "squint"]

    def __init__(self):
        from .anim import Spring
        self.ex = Spring(0, 140, 0.8, 0.01)        # 视线
        self.ey = Spring(0, 140, 0.8, 0.01)
        self.lh = Spring(0, 160, 0.75, 0.003)      # 左眼下眼睑（开心月牙）
        self.rh = Spring(0, 160, 0.75, 0.003)      # 右眼下眼睑
        self.tired = Spring(0, 60, 1.0, 0.003)     # 上眼睑（困倦）
        self.wide = Spring(0, 220, 0.45, 0.003)    # 放大（惊讶 / 星星眼）
        self.morph = Spring(0, 200, 0.7, 0.003)    # 特殊形状（爱心 / 眯眼 / 嘟嘴）出现的程度
        self.blush = Spring(0, 120, 0.9, 0.003)
        self.mood = "default"
        self._last_mood = ""
        self.fx = None
        self.task = ''
        self.task_since = 0.
        self._last_tap = self._shy_until = self._leave_at = self._approach = -10.
        self._hold = (0., 0.)
        self._near = False
        self.blink_at = time.monotonic() + 2.5
        self.last_attention = time.monotonic()
        self.surprise_until = 0.0
        self._smile_until = self._mail_until = self._confused_until = 0.
        self._raise_until = 0.0
        self._reaction = None
        self._t = time.monotonic()
        self.spread = 0.0          # 被按压时两眼额外分开的距离（s=1 时的像素）
        self.tilt = 0.0            # 被按压时每只眼向外倾斜的角度

    # ---------- 事件 ----------
    def tap(self):
        now = time.monotonic()
        if now-self._last_tap < .55:
            self._shy_until = now+1.3
        self._last_tap = now

    def react(self, kind: str = "surprise"):
        self.last_attention = time.monotonic()
        if Motion.reduced:
            return
        if kind in ("done", "need", "mail", "failed"):
            # 提醒卡会挡住小脸；在下一次可见绘制时再开始，不在后台空耗动画。
            self._reaction = (kind, self.last_attention + 12.)
        elif kind == "surprise":
            self.surprise_until = time.monotonic() + 1.4
            self.wide.v += 9.0

    def cancel_reaction(self):
        self._reaction = None
        self._smile_until = self._mail_until = self._confused_until = 0.
        self._raise_until = self.surprise_until = 0.

    def _pick(self):
        import random
        choices = [m for m in self.MOODS if m != self._last_mood]
        self.mood = random.choice(choices)
        self._last_mood = self.mood

    # ---------- 状态推进 ----------
    def _step(self, look: QtCore.QPointF, near: bool, s: float):
        now = time.monotonic()
        dt = max(0.0, now - self._t)
        self._t = now
        if Motion.reduced or self.fx and not self.fx.on("pet"):
            self._m = "default"
            self._reaction = None
            for sp in (self.ex, self.ey, self.lh, self.rh, self.tired, self.wide, self.morph, self.blush):
                sp.snap(0)
            return 0.0
        if self._reaction:
            kind, expires = self._reaction
            self._reaction = None
            if now < expires:
                if kind == "done":
                    self.blink_at = now
                    self._smile_until = now+.88
                elif kind == 'mail':
                    self._mail_until = now+1.3
                elif kind == 'failed':
                    self._confused_until = now+1.25
                else:
                    self._raise_until = now + .85
        if near and not self._near:
            self._approach = now
            self._pick()                       # 鼠标刚靠近：随机换表情
        elif not near and self._near:
            self._hold, self._leave_at = (self.ex.x, self.ey.x), now
            self.mood = "default"
        self._near = near
        if near:
            self.last_attention = now
        m = self.mood if near else "default"
        if near and now-self._approach < .19:
            m = 'default'
        if .0 < self._smile_until-now < .68:
            m = "happy"
        if now < self._shy_until:
            m = 'shy'
        age = now-self.fx.story_at if self.fx and self.fx.on('stories') and not near else 100.
        if age < 3.6 and self.fx.story == 3:
            m = 'happy' if age > .8 else 'star'
        if now < self.surprise_until:
            m = "surprise"
        self._m = m
        # 视线
        tx = clamp(look.x() / (90.0 * s), -1, 1)
        ty = clamp(look.y() / (60.0 * s), -1, 1)
        if not near and now-self._leave_at < .21:
            tx, ty = self._hold
        elif not near and (abs(look.x()) > 420*s or abs(look.y()) > 240*s):
            # 光标远离时也保留原版可见的左右扫视，不让眼睛停在亚像素范围内。
            tx = math.sin(now*.55)*.8 + math.sin(now*1.7)*.15
            ty = math.sin(now*.37)*.35
        if age < 3.6:
            tx = (1.-2*smooth(age/2.8)) if self.fx.story == 0 else math.sin(age*1.8)*1.35
            ty = -.72+smooth(age/2.6)
        # 只改变目光，不改变原版发光双眼的几何；真人靠近时优先跟随鼠标。
        if not near and self.task and age >= 3.6:
            beat = (now-self.task_since) % 6.8
            glance = smooth(beat/.38)*smooth((1.65-beat)/.55)
            if self.task == 'download':
                tx, ty = lerp(tx, .48, glance), lerp(ty, .95, glance)
            elif self.task == 'agents':
                tx, ty = .37+.18*math.sin(now*1.3), .12
            elif self.task == 'need':
                tx = lerp(tx, clamp(look.x()/110., -1., 1.), glance)
                ty = lerp(ty, clamp(look.y()/90., -1., 1.), glance)
        if m == "shy":
            tx, ty = tx * 0.3 + 0.5, 0.75          # 害羞：看向斜下方
        if now < self._mail_until:
            tx, ty = 1., -.45
        if now < self._raise_until:
            ty = -1.0
        if now < self._confused_until:
            tx, ty = .85*math.sin((self._confused_until-now)*6.), -.32
        persona = getattr(self,'persona','natural')
        energy = {'quiet':.62,'focus':.45,'sleepy':.75,'lively':1.23}.get(persona,1.)
        if not near:
            tx *= energy
            ty = ty*energy + getattr(self,'beat',0.)*.26
        self.ex.to(tx)
        self.ey.to(ty)
        self.lh.to({"happy": 1, "laugh": 1, "shy": 0.55, "wink": 1}.get(m, 0) if m != "wink" else 0)
        self.rh.to(.42 if now < self._confused_until else {"happy": 1, "laugh": 1, "shy": 0.55, "wink": 1}.get(m, 0))
        idle = min(now-self.last_attention,getattr(self,'idle_seconds',float('inf')))
        rest = {'sleepy':20,'quiet':45,'lively':100,'focus':120}.get(persona,60)
        self.tired.to(.84*smooth((idle-rest)/18) if not self.task and m=='default' else 0.)
        self.wide.to(.18 if near and now-self._approach < .2 else {"star": .3, "surprise": .35}.get(m, 0.))
        self.morph.to(1.0 if m in ("love", "squint", "pout") else 0.0)
        self.blush.to({"shy": 1.0, "love": 0.8, "happy": 0.5, "laugh": 0.6, "wink": 0.5}.get(m, 0.0))
        for sp in (self.ex, self.ey, self.lh, self.rh, self.tired, self.wide, self.morph, self.blush):
            sp.step(dt)
        # 眨眼（特殊表情时不眨）
        dur = 0.16 + 0.18 * self.tired.x
        if now >= self.blink_at + dur:
            gap = 2.4 + (math.sin(now * 12.9898) * 0.5 + 0.5) * 3.2
            self.blink_at = now + gap / energy * (1.6 if self.tired.x > 0.3 or time.localtime().tm_hour < 6 else 1.0)
        b = 0.0
        if self.blink_at <= now < self.blink_at + dur and m in ("default", "pout", "shy", "star"):
            b = math.sin((now - self.blink_at) / dur * math.pi)
        return b

    # ---------- 绘制 ----------
    @staticmethod
    def _heart(cx, cy, size) -> QtGui.QPainterPath:
        p = QtGui.QPainterPath()
        w = size
        p.moveTo(cx, cy + w * 0.42)
        p.cubicTo(cx - w * 0.9, cy - w * 0.05, cx - w * 0.45, cy - w * 0.75, cx, cy - w * 0.28)
        p.cubicTo(cx + w * 0.45, cy - w * 0.75, cx + w * 0.9, cy - w * 0.05, cx, cy + w * 0.42)
        p.closeSubpath()
        return p

    @staticmethod
    def _sparkle(cx, cy, r) -> QtGui.QPainterPath:
        p = QtGui.QPainterPath()
        p.moveTo(cx, cy - r)
        p.quadTo(cx, cy, cx + r, cy)
        p.quadTo(cx, cy, cx, cy + r)
        p.quadTo(cx, cy, cx - r, cy)
        p.quadTo(cx, cy, cx, cy - r)
        return p

    def paint(self, p: QtGui.QPainter, cx: float, cy: float, s: float, a: float,
              look: QtCore.QPointF, near: bool):
        b = self._step(look, near, s)
        m = getattr(self, "_m", "default")
        now = time.monotonic()
        tired = clamp(self.tired.x, 0, 1)
        wide = clamp(self.wide.x, -0.3, 1.0)
        morph = clamp(self.morph.x, 0, 1)
        lx, ly = self.ex.x, self.ey.x
        bounce = math.sin(now * 16) * 1.6 * s if m == "laugh" else 0.0
        base_w, base_h, gap = 11.0 * s, 15.0 * s, 15.0 * s
        eye_col = theme.detail('pet',theme.text(0.95 * a))
        glow_col = QtGui.QColor(theme.on_color()) if theme.dark else QtGui.QColor(0, 0, 0, 0)
        pink = QtGui.QColor(255, 92, 138)
        if self.fx and self.fx.on('pet'):
            flow.pool(p, QtCore.QPointF(cx+lx*5*s, cy+ly*3*s), 36*s, theme.accent, .145*a*(1-b*.85))
        centers = []
        for side in (-1, 1):
            p.save()
            try:
                # 被按压时两只眼睛各自向外倾斜（按在中间时最明显）
                _ex0 = cx + side * (gap / 2 + base_w / 2 + self.spread * s / 2) + self.ex.x * 5.0 * s
                _ey0 = cy + self.ey.x * 3.0 * s
                if abs(self.tilt) > 0.05:
                    p.translate(_ex0, _ey0)
                    p.rotate(side * self.tilt)
                    p.translate(-_ex0, -_ey0)
                hap = clamp(self.lh.x if side < 0 else self.rh.x, 0, 1)
                curious = 1.0 + 0.22 * max(0.0, lx * side)
                w = base_w * (1 + 0.12 * wide) * (1 + 0.25 * b)
                h = base_h * curious * (1 + 0.18 * wide) * (1 - 0.88 * b)
                ex = cx + side * (gap / 2 + base_w / 2 + self.spread * s / 2) + lx * 5.0 * s
                ey = cy + ly * 3.0 * s + bounce
                centers.append((ex, ey))
                r = QtCore.QRectF(ex - w / 2, ey - h / 2, w, max(1.6 * s, h))
                # 光晕
                if glow_col.alpha() and a > 0.05:
                    g = QtGui.QRadialGradient(r.center(), max(r.width(), r.height()) * 0.85)
                    c1 = QtGui.QColor(pink if m == "love" else glow_col)
                    c1.setAlpha(round(85 * a))
                    c2 = QtGui.QColor(c1)
                    c2.setAlpha(0)
                    g.setColorAt(0.0, c1)
                    g.setColorAt(1.0, c2)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(g)
                    p.drawEllipse(r.center(), r.width() * 0.95, r.height() * 0.75 + 3 * s)
                # 特殊形状：爱心 / 眯眼 ><
                if m == "love" and morph > 0.05:
                    pulse = 1.0 + 0.08 * math.sin(now * 7)
                    p.setPen(Qt.PenStyle.NoPen)
                    hc = QtGui.QColor(pink)
                    hc.setAlphaF(a * morph)
                    p.setBrush(hc)
                    p.drawPath(self._heart(ex, ey, 15 * s * pulse * (0.6 + 0.4 * morph)))
                    continue
                if m == "squint" and morph > 0.05:
                    pen = QtGui.QPen(eye_col, 2.6 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                    p.setPen(pen)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    d = -side                               # 左眼 ">"、右眼 "<"
                    k = 5.5 * s * morph
                    path = QtGui.QPainterPath()
                    path.moveTo(ex - d * k, ey - k)
                    path.lineTo(ex + d * k, ey)
                    path.lineTo(ex - d * k, ey + k)
                    p.drawPath(path)
                    continue
                rad = min(w, r.height()) * 0.42
                eye = QtGui.QPainterPath()
                eye.addRoundedRect(r, rad, rad)
                if tired > 0.01:
                    lid = QtGui.QPainterPath()
                    lid.addRect(QtCore.QRectF(r.left() - 2, r.top() - 2, r.width() + 4, 2 + r.height() * 0.5 * tired))
                    eye = eye.subtracted(lid)
                if m == "pout" and morph > 0.05:
                    # 嘟嘴：内侧上眼角斜切出"小眉头"
                    lid = QtGui.QPainterPath()
                    lid.addRect(QtCore.QRectF(-r.width(), -r.height(), r.width() * 2.2, r.height() * 1.0))
                    tr = QtGui.QTransform()
                    tr.translate(r.center().x() - side * r.width() * 0.1, r.top() + r.height() * 0.32 * morph)
                    tr.rotate(side * -24 * morph)
                    eye = eye.subtracted(tr.map(lid))
                if hap > 0.01:
                    cut_r = r.width() * 0.9
                    cc = QtCore.QPointF(r.center().x(), r.bottom() + cut_r - r.height() * 0.62 * hap)
                    lid = QtGui.QPainterPath()
                    lid.addEllipse(cc, cut_r, cut_r)
                    eye = eye.subtracted(lid)
                if not eye.isEmpty():
                    p.setPen(Qt.PenStyle.NoPen)
                    if self.fx and self.fx.on('pet'):
                        lens = QtGui.QLinearGradient(ex+lx*s, r.top(), ex-lx*s, r.bottom())
                        lens.setColorAt(0., theme.text(a))
                        lens.setColorAt(.58, eye_col)
                        lens.setColorAt(1., flow.mix(eye_col, flow.alpha(theme.accent_text(), a), .26))
                        p.setBrush(lens)
                    else:
                        p.setBrush(eye_col)
                    p.drawPath(eye)
                if m == "star" and r.height() > 6 * s:
                    sc = QtGui.QColor(20, 20, 26, round(220 * a)) if not theme.dark else QtGui.QColor(30, 30, 40, round(200 * a))
                    p.setBrush(sc)
                    p.drawPath(self._sparkle(ex + 1.4 * s, ey - 2.2 * s, 3.4 * s))
                    p.drawPath(self._sparkle(ex - 2.2 * s, ey + 3.0 * s, 1.6 * s))

            finally:
                p.restore()
        # 腮红
        bl = clamp(self.blush.x, 0, 1)
        if bl > 0.02:
            for (ex, ey), side in zip(centers, (-1, 1)):
                c = QtGui.QColor(255, 124, 162, round(150 * bl * a))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawEllipse(QtCore.QPointF(ex + side * 7.5 * s, ey + base_h * 0.55), 4.4 * s, 2.4 * s)
        # 嘴
        mx = cx + lx * 5.0 * s
        my = cy + base_h * 0.66 + ly * 3.0 * s + bounce
        mc = theme.text(0.9 * a)
        p.setBrush(Qt.BrushStyle.NoBrush)
        pen = QtGui.QPen(mc, 1.8 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        if m in ("happy", "wink", "love", "shy"):
            path = QtGui.QPainterPath()
            mw = 7.0 * s
            path.moveTo(mx - mw / 2, my)
            path.quadTo(mx, my + 4.2 * s, mx + mw / 2, my)
            p.setPen(pen)
            p.drawPath(path)
        elif m == "laugh":
            path = QtGui.QPainterPath()
            mw = 9.0 * s
            path.moveTo(mx - mw / 2, my - 0.5 * s)
            path.quadTo(mx, my + 8.5 * s, mx + mw / 2, my - 0.5 * s)
            path.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(mc)
            p.drawPath(path)
        elif m in ("star", "surprise"):
            p.setPen(pen)
            p.drawEllipse(QtCore.QPointF(mx, my + 1.5 * s), 2.4 * s, 2.8 * s)
        elif m == "pout":
            p.setPen(pen)
            p.drawLine(QtCore.QPointF(mx - 3 * s, my + 1.5 * s), QtCore.QPointF(mx + 3 * s, my + 1.5 * s))
        elif m == "squint":
            path = QtGui.QPainterPath()
            mw = 6.0 * s
            path.moveTo(mx - mw / 2, my)
            path.quadTo(mx, my + 3.5 * s, mx + mw / 2, my)
            p.setPen(pen)
            p.drawPath(path)


class CompactView:
    def __init__(self):
        self.media: dict = {}
        self.cover_rect = None
        self.work_rect = None
        self.jobs = ()
        self.inline = None
        self.reading = False
        self.reading_span = 76.
        self.natural_width = 0.
        self.work_hover = False
        self.cover: QtGui.QPixmap | None = None
        self.activity: dict | None = None
        self._act_val: float = 0.0
        self._act_frame_t: float = 0.0
        self._act_change_t: float = 0.0
        self.badges: dict[str, int] = {}
        self.weather: tuple | None = None   # (glyph, "18°", font_family)
        self.ticker: list[tuple[str, float, float]] = []  # (name, price, pct)
        self._mode_t = 0.0
        # 兼容旧视图键：clock 是自定义空闲布局，music 是自定义音乐布局。
        self.views = ["clock", "pet", "music", "monitor"]
        self.view = "clock"
        self.auto_scene = True
        self.idle_scene = "both"
        self.auto_cycle_s = 30.0
        self.manual_hold_s = 30.0
        self.pause_hold_s = 8.0
        self._manual_until = 0.0
        self._music_hold_until = 0.0
        self._idle_cur = "clock"
        self._idle_last_t = time.monotonic()
        self.monitor: dict = {}
        self._view_t = -10.0
        self.look = QtCore.QPointF(0, 0)      # 光标相对胶囊中心的位置（形象的眼睛会看过去）
        self.near = False                      # 光标在附近（形象开心）
        self.fx = aurora.Aurora()
        self.sunrise = self.sunset = 0.
        self.weather_rect = self.lyric_rect = self.pet_rect = None
        self._deck_center = QtCore.QPointF()
        self.load_modules()
        self.pet = PetFace()
        self.pet.fx = self.fx
        self._last_scene = None
        self._transport_shift = False
        self._last_act = self._outgoing = None
        self._direction = 1
        self._old_cover = None
        self._cover_at = -10.
        self.weather_code = ''
        self.spectrum = None
        self._job_since = 0.
        self._job_key = None
        self._bars = [0.0] * 4
        self._peak = 0.0
        # 歌词（由 app 设置：services.lyrics.Lyrics 或 None）
        self.lyrics = None
        self._lyr_state = "idle"      # idle / loading / error / none / ready
        self.lyric_px = LYRIC_SIZE_DEFAULT
        self.light = flow.CoverLight()
        self._preview = None
        self._lyr_idx = -2
        self._lyr_prev = None
        self._lyr_t = 0.
        self._lyr_w = 320.
        self._shrink_at = 0.
        self._has_translation = False
        self._energy_at = time.monotonic()
        self.lyric_offset_ms = 0
        self.lyric_translation = True
        self.lyric_karaoke = True
        # 隐私设备占用（麦克风 / 摄像头）指示点
        self.orbit_privacy = False
        self.privacy: list[dict] = []
        # 实时字幕（收起态两行：日语 / 中文）
        self.sub_on = False
        self.sub_jp = ""
        self.sub_zh = ""
        self.sub_t = -100.0
        # 收起态音乐视图右侧的播放 / 暂停键（灵动岛坐标，绘制时更新）
        self.play_rect: QtCore.QRectF | None = None
        self.play_hover = 0.0

    # --- 数据 ---
    def load_modules(self):
        from ..core.config import cfg
        self.idle_modules = deck.normalize('idle', cfg.get('island.idle_modules'))
        self.music_modules = deck.normalize('music', cfg.get('island.music_modules'))

    def visible_modules(self):
        m = self.mode()
        if m == 'idle':
            return self.idle_modules
        if m == 'media' and self.playing():
            return self.music_modules
        return ()

    def set_media(self, m: dict):
        self.media = m or {}

    def lyric_font(self) -> QtGui.QFont:
        return ui_font(self.lyric_px, W.DemiBold)

    @property
    def translation_px(self):
        return cfg.get('hub.translation_px',0) or max(9, round(self.lyric_px * .70))

    def _sync_lyric_width(self):
        self._has_translation = bool(self.lyrics and self.lyric_translation and any(self.lyrics.trans))
        self._shrink_at = 0.

    def _line_width(self, idx):
        w = flow.width(self.lyrics.lines[idx], self.lyric_px)
        if self._has_translation:
            w = max(w, flow.width(self.lyrics.trans[idx], self.translation_px, W.Normal))
        return clamp(math.ceil((w+152)/16)*16, 336., LYRIC_MAX_W)

    def _phrase_width(self, pos, now):
        # 这里只决定尺寸目标，位移由岛身现有的阻尼弹簧负责，不叠加另一条弹性曲线。
        if not self.lyrics or not self.playing():
            self._shrink_at = 0.
            return 336.
        lyr = self.lyrics
        i, line, _ = lyr.at(pos)
        want = self._line_width(i) if line else 336.
        near = want
        for j in range(i+1, min(len(lyr.times), i+3)):
            dt = lyr.times[j]-pos
            upcoming = self._line_width(j)
            if dt < (.62 if line else 1.4):
                want = max(want, upcoming)
            if dt < 5.5:
                near = max(near, upcoming)
        if want > self._lyr_w or Motion.reduced:
            self._lyr_w = want
            self._shrink_at = 0.
        elif self._lyr_w-near > 56:
            if not self._shrink_at:
                self._shrink_at = now+.85
            elif now >= self._shrink_at:
                self._lyr_w = near
                self._shrink_at = 0.
        else:
            self._shrink_at = 0.
        return self._lyr_w

    def set_lyric_size(self, px) -> int:
        """调整歌词字号；返回实际生效的整数值。"""
        try:
            px = int(round(float(px)))
        except (TypeError, ValueError):
            px = LYRIC_SIZE_DEFAULT
        px = int(clamp(px, LYRIC_SIZE_MIN, LYRIC_SIZE_MAX))
        if px != self.lyric_px:
            self.lyric_px = px
            self._sync_lyric_width()
        return self.lyric_px

    def set_lyric_options(self, offset_ms=None, translation=None, karaoke=None):
        if offset_ms is not None:
            try:
                self.lyric_offset_ms = int(clamp(float(offset_ms), -10000.0, 10000.0))
            except (TypeError, ValueError):
                pass
        if translation is not None:
            self.lyric_translation = bool(translation)
        if karaoke is not None:
            self.lyric_karaoke = bool(karaoke)
        self._sync_lyric_width()

    def set_privacy(self, items):
        self.privacy = list(items or [])

    def set_monitor(self, st):
        self.fx.before = self.monitor
        self.fx.sample_at = time.monotonic()
        self.monitor = dict(st or {})
        battery = self.monitor.get('battery')
        self.fx.battery = bool(battery and not getattr(battery, 'power_plugged', True))

    def set_lyrics(self, lyr):
        self.lyrics = lyr
        self._lyr_state = "ready" if lyr else "idle"
        self._lyr_idx, self._lyr_prev, self._preview = -2, None, None
        self._lyr_w = 336.
        self._sync_lyric_width()

    def set_lyrics_state(self, state: str):
        if state != self._lyr_state:
            if state != "ready":
                self.set_lyrics(None)
            self._lyr_state = state

    def media_pos(self) -> float:
        m = self.media
        pos = float(m.get("position") or 0)
        if m.get("playing"):
            pos += (time.monotonic() - float(m.get("stamp") or time.monotonic())) * m.get("rate", 1.)
        dur = float(m.get("duration") or 0)
        return min(pos, dur) if dur > 0 else pos

    def lyric_now(self) -> tuple[int, str, str]:
        """-> (行号, 歌词, 翻译)；没有歌词 / 没在播放时行号为 -1。"""
        if not self.playing() or not self.lyrics or not self.media.get("title"):
            return -1, "", ""
        return self.lyrics.at(self.media_pos() + self.lyric_offset_ms / 1000.0)

    # --- 实时字幕 ---
    def set_sub_running(self, on: bool):
        self.sub_on = bool(on)
        if not on:
            self.sub_jp = self.sub_zh = ""
            self.sub_t = -100.0

    def set_sub(self, jp: str | None = None, zh: str | None = None):
        if jp is not None:
            self.sub_jp = jp
        if zh is not None:
            self.sub_zh = zh
        self.sub_t = time.monotonic()

    def sub_active(self) -> bool:
        return self.sub_on and bool(self.sub_jp or self.sub_zh) and time.monotonic() - self.sub_t < SUB_HOLD_S

    def set_cover(self, img):
        self._old_cover = self.cover
        self._cover_at = time.monotonic()
        self.cover = rounded_pixmap(img, 36, 9) if img is not None else None
        self.light.set(self.cover)

    def show_activity(self, act: dict, duration: float = 2.4):
        now = time.monotonic()
        a = dict(act)
        a["until"] = now + duration
        a["start"] = now
        if a.get("type") in ("volume", "brightness"):
            self._act_val = clamp(float(a.get("value", 0.0)), 0.0, 1.0)
            self._act_frame_t = now
        self._act_change_t = 0.0
        self.activity = a
        self.fx.pulse(.18)

    def update_activity(self, **kw):
        """原地更新（例如连续调音量时不重新入场）。"""
        if self.activity:
            old = self.activity.get("value")
            self.activity.update(kw)
            if "value" in kw and old != kw["value"]:
                self._act_change_t = time.monotonic()

    def set_view(self, v: str):
        if v in self.views:
            self.view = v

    def set_scene_options(self, auto_scene=None, idle_scene=None, auto_cycle_s=None,
                          manual_hold_s=None, pause_hold_s=None):
        """更新自动场景设置；空闲内容支持 both / clock / pet。"""
        if auto_scene is not None:
            self.auto_scene = bool(auto_scene)
            if not self.auto_scene:
                self._manual_until = 0.0
        if idle_scene in ("both", "clock", "pet"):
            self.idle_scene = idle_scene
            if idle_scene in ("clock", "pet"):
                self._idle_cur = idle_scene
                self._idle_last_t = time.monotonic()
        if auto_cycle_s is not None:
            try:
                self.auto_cycle_s = max(0.0, float(auto_cycle_s))
            except (TypeError, ValueError):
                pass
        if manual_hold_s is not None:
            try:
                self.manual_hold_s = max(0.0, float(manual_hold_s))
            except (TypeError, ValueError):
                pass
        if pause_hold_s is not None:
            try:
                self.pause_hold_s = max(0.0, float(pause_hold_s))
            except (TypeError, ValueError):
                pass

    def cycle_view(self, d: int, manual: bool = True):
        i = self.views.index(self.view) if self.view in self.views else 0
        self._direction = 1 if d < 0 else -1
        self.view = self.views[(i + (1 if d < 0 else -1)) % len(self.views)]
        self._view_t = time.monotonic()
        if manual:
            self._manual_until = time.monotonic() + self.manual_hold_s
        if self.view in ("clock", "pet") and self.idle_scene == "both":
            self._idle_cur = self.view
            self._idle_last_t = time.monotonic()
        return self.view

    def _idle_target(self, now: float) -> str:
        if self.idle_scene in ("clock", "pet"):
            self._idle_cur = self.idle_scene
            self._idle_last_t = now
            return self._idle_cur
        # both：每 auto_cycle_s 秒在时间/小脸之间轮换，并记住上一次空闲内容
        if self.auto_cycle_s > 0 and now - self._idle_last_t >= self.auto_cycle_s:
            self._idle_cur = "pet" if self._idle_cur == "clock" else "clock"
            self._idle_last_t = now
        return self._idle_cur

    def auto_scene_tick(self, now: float | None = None) -> bool:
        """按优先级更新收起态场景：隐私由灵动岛弹窗覆盖；临时通知由 activity 覆盖；此处管理音乐与空闲。

        返回 True 表示 view 发生变化，调用方应刷新灵动岛尺寸/位置。
        """
        now = time.monotonic() if now is None else float(now)
        if not self.auto_scene:
            return False
        if now < self._manual_until:
            return False
        old = self.view
        if self.playing():
            self._music_hold_until = now + self.pause_hold_s
            target = "music"
        elif now < self._music_hold_until:
            target = "music"
        else:
            target = self._idle_target(now)
        if target != self.view:
            self.view = target
            self._view_t = now
        return self.view != old

    def playing(self) -> bool:
        return bool(self.media.get("has_session") and self.media.get("playing") and self.media.get("title"))

    def mode(self) -> str:
        now = time.monotonic()
        if self.activity and now < self.activity["until"]:
            m = "activity"
        elif self.sub_active():
            m = "subtitle"            # 有人在说话时字幕优先；安静几秒后回到原视图（音乐 / 时间 / 小形象）
            self.activity = None
        else:
            self.activity = None
            m = {"music": "media", "pet": "pet", "monitor": "monitor"}.get(self.view, "idle")
        return m

    def busy(self) -> bool:
        """是否需要持续动画帧。"""
        now = time.monotonic()
        m = self.mode()
        pet_active = (m == 'pet' or self.pet_rect is not None) and self.fx.on('pet') and (
            -.06 <= now-self.pet.blink_at < .36 or now-self.fx.story_at < 3.6
            or now < self.pet.surprise_until or now < self.pet._raise_until)
        return (m in ("activity", "subtitle") or m == "media" and self.playing()
                or pet_active or self.near or now-self._mode_t < .4 or now-self.fx.flipped < .4
                or m == 'monitor' and now-self.fx.sample_at < .3 or now-self.fx.ripple < .8)

    # --- 尺寸 ---
    def size_hint(self) -> tuple[float, float]:
        m = self.mode()
        width, height = self._base_size(m)
        self.natural_width = width
        if self.inline and self.inline.extra and self.inline.route:
            width = min(LYRIC_CAPSULE_MAX_W, width+self.inline.extra)
        if self._extra_work(m):
            width = min(LYRIC_CAPSULE_MAX_W, width + self._work_width(m))
        return width, height

    def _work_width(self, mode):
        return 164 if mode == 'pet' and len(self.jobs)==1 else 82

    def _extra_work(self, mode):
        return self.jobs and (mode in ('pet', 'monitor') and 'jobs' in self.idle_modules or
                              mode == 'media' and not self.playing() and 'jobs' in self.music_modules)

    def _base_size(self, m):
        nb = sum(1 for v in self.badges.values() if v)
        if m == "activity":
            a = self.activity
            t = a.get("type")
            if t in ("volume", "brightness"):
                return 280, H_ACT
            fm = ui_metrics(13, W.DemiBold)
            w = 70 + fm.horizontalAdvance(a.get("title", "")) + ui_metrics(12).horizontalAdvance(a.get("sub", ""))
            return clamp(w + 24, 220, 460), H_ACT
        if m == "subtitle":
            return W_TEXT + nb * 12, H_SUB                        # 固定宽度：说话时不会一直伸缩
        if m == "media":
            if not self.playing() and not self.media.get("title"):
                return 190 + nb * 12, H_MEDIA
            if not self.playing():
                title = flow.width(self.media.get('title', ''), 13)
                artist = flow.width(self.media.get('artist') or '', 10, W.Normal)
                return clamp(max(title, artist)+112, 218., 330.)+14*nb, 46.
            h = ui_metrics(self.lyric_px, W.DemiBold).height()+14 if self.lyrics else H_MEDIA
            if self._has_translation:
                h += ui_metrics(self.translation_px).height()+1
            pos = self.media_pos()+self.lyric_offset_ms/1000.
            w = deck.width(self, 'music', self._phrase_width(pos, time.monotonic())-120.)
            return min(LYRIC_CAPSULE_MAX_W, w+nb*12), max(H_MEDIA, h)
        if m == "monitor":
            return (374 + nb*14, 42) if self.fx.on("instruments") else (348 + nb*12, H_MEDIA)
        if m == "pet":
            if self._extra_work(m):
                return 88 + nb*14, 42
            # 任务与小脸同排时按内容收紧，两端留白相近；纯小脸仍保留原来的活动空间。
            return (112 if self.inline and self.inline.route else 150) + nb*14, H_IDLE
        tall = {'weather','jobs','net'}.intersection(deck.modules(self,'idle'))
        return deck.width(self, 'idle')+nb*12, 42 if tall else 38

    # --- 绘制 ---
    def paint(self, p: QtGui.QPainter, r: QtCore.QRectF, alpha: float, peak: float):
        if alpha <= 0.01 or r.width() < 40:
            return
        m = self.mode()
        self.pet.beat = max(0.,min(1.,peak)) if self.playing() else 0.
        if self.weather_code and cfg.get('hub.environment',True) and self.fx.on('weather') and not self.fx.saving():
            from .atmosphere import weather_layer
            p.save();p.setOpacity(alpha);weather_layer(p,r,self.weather_code,time.monotonic(),compact=True);p.restore()
        outer = r
        inline = self.inline if self.inline and self.inline.primary else None
        reserve = inline.extra if inline else 0.
        if self.reading and m == 'media' and not self.playing():
            # 只用实际展开的空间容纳状态图标。回缩时同步释放留白，避免播放键先向右跳一下。
            spread = max(0., outer.width()-self.natural_width)
            reserve = 30.*min(1., spread/self.reading_span)
            if inline and inline.route and not inline.cached_notice:
                reserve = max(reserve, inline.extra)
        if inline:
            inline.slot = QtCore.QRectF()
        if reserve:
            r = r.adjusted(0, 0, -reserve, 0)
        self.work_rect = self.weather_rect = self.pet_rect = self.lyric_rect = None
        if self._extra_work(m) and r.width() >= 180:
            room = min(self._work_width(m), max(55., r.width()-(88 if m=='pet' else 140)))
            p.save();p.setOpacity(alpha)
            deck.job_chip(p, QtCore.QRectF(r.right()-room,r.top(),room-10,r.height()),self,time.monotonic())
            p.restore()
            r = r.adjusted(0, 0, -room, 0)
        now = time.monotonic()
        scene = (m, self.playing() if m == 'media' else None)
        if scene != self._last_scene:
            if m == 'pet' and self._last_scene and self._last_scene[0] == 'media' and self.fx.on('transition'):
                self.pet.blink_at = now+.07
            self._outgoing = None
            self._mode_t = now
            self._close_eyes = bool(self._last_scene and self._last_scene[0] == "pet")
            self._transport_shift = bool(self._last_scene and self._last_scene[0] == m == 'media')
            if (self._last_scene and self.fx.on('transition') and
                    'subtitle' not in (m, self._last_scene[0])):
                self._outgoing = self._snapshot(p, r, self._last_scene)
            self._last_scene = scene
            self._slide = self._direction if now-self._view_t < .25 else 1
            self._direction = 1
        self._last_act = self.activity
        k = smooth((now-self._mode_t)/.24) if self._outgoing is not None and self.fx.on('transition') else 1.
        self._peak = self._peak*.6+float(peak or 0.)*.4
        p.save()
        p.setClipRect(r.adjusted(6, 0, -6, 0), Qt.ClipOperation.IntersectClip)
        if k < 1. and self._transport_shift:
            # 暂停与恢复共用封面、按钮。只让中央文字交棒，旧句完全退场后再呈现新标题。
            self._scene(p, r, m, alpha, content=smooth((k-.43)/.57))
            if k < .43:
                p.setClipRect(r.adjusted(44, 1, -42, -4), Qt.ClipOperation.IntersectClip)
                p.setOpacity(alpha*(1-smooth(k/.43)))
                p.drawPixmap(r.topLeft()-QtCore.QPointF(0, 13*k), self._outgoing)
        else:
            if k < 1.:
                # 相邻前景使用同一个裁切分界，不在过渡中叠出两行文字。
                dy = self._slide*r.height()
                seam = r.bottom()-k*r.height() if self._slide > 0 else r.top()+k*r.height()
                above = QtCore.QRectF(r.left(), r.top(), r.width(), seam-r.top())
                below = QtCore.QRectF(r.left(), seam, r.width(), r.bottom()-seam)
                p.save()
                p.setClipRect(above if self._slide > 0 else below, Qt.ClipOperation.IntersectClip)
                p.setOpacity(alpha*(1-.45*k))
                if m == 'media' and self._close_eyes:
                    p.translate(0, r.center().y()-dy*k)
                    p.scale(1., max(.12, 1.-k*1.65))
                    p.translate(0, -r.center().y()+dy*k)
                p.drawPixmap(r.center()-QtCore.QPointF(self._outgoing.deviceIndependentSize().width()/2,
                             self._outgoing.deviceIndependentSize().height()/2+dy*k), self._outgoing)
                p.restore()
                flow.pool(p, r.center(), r.height()*1.3, theme.accent, .12*math.sin(k*math.pi))
                p.setClipRect(below if self._slide > 0 else above, Qt.ClipOperation.IntersectClip)
                p.translate(0., (1.-k)*dy)
            else:
                self._outgoing = None
            self._scene(p, r, m, alpha*(.55+.45*k))
        p.restore()
        if inline:
            if inline.slot.isEmpty() and (inline.extra or m == 'pet'):
                # 非播放器布局没有频谱位；借用末端的独立小图标，不分裂第二个窗口。
                # 小脸模式没有额外任务槽。先扣除右侧未读点的实际步长，再放可点击的任务环。
                inset = self._pet_badge_span() if m == 'pet' else 0.
                slot = QtCore.QRectF(outer.right()-38-inset, outer.y(), 26, outer.height())
                visibility = smooth((reserve-17.)/11.) if self.reading and m == 'media' and not self.playing() else 1.
                if visibility > .01:
                    inline.paint_slot(p, slot, alpha*visibility)
            inline.paint_rail(p, outer)
        self._paint_privacy(p, outer, alpha)

    def _snapshot(self, painter, r, scene):
        # 只在模式变化时缓存一帧旧前景，不含桌面、字幕和隐私指示。快速滚动不排队。
        old, playing = scene
        if old == 'activity' and not self._last_act:
            return None
        scale = painter.device().devicePixelRatioF()
        image = QtGui.QPixmap(max(1, round(r.width()*scale)), max(1, round(r.height()*scale)))
        image.setDevicePixelRatio(scale)
        image.fill(Qt.GlobalColor.transparent)
        saved = self.media, self.activity, self.play_rect, self.cover_rect, self.inline
        self.inline = None
        hits = self.work_rect, self.weather_rect, self.pet_rect, self.lyric_rect
        try:
            if old == 'media':
                self.media = dict(self.media, playing=playing)
            if old == 'activity':
                self.activity = self._last_act
            with QtGui.QPainter(image) as qp:
                qp.setRenderHints(painter.renderHints())
                qp.translate(-r.topLeft())
                self._scene(qp, r, old, 1.)
        finally:
            self.media, self.activity, self.play_rect, self.cover_rect, self.inline = saved
            self.work_rect, self.weather_rect, self.pet_rect, self.lyric_rect = hits
        return image

    def _scene(self, p, r, m, a, content=1.):
        self.cover_rect = self.play_rect = None
        if m == "activity":
            self._paint_activity(p, r, a)
        elif m == "subtitle":
            self._paint_subtitle(p, r, a)
        elif m == "media":
            if not self.media.get("title"):
                self._paint_no_media(p, r, a)
            else:
                self._paint_media(p, r, a, content)
        elif m == "monitor":
            self._paint_monitor(p, r, a)
        elif m == "pet":
            self._paint_pet(p, r, a)
        else:
            self._paint_idle(p, r, a)

    def _paint_privacy(self, p, r, alpha):
        """隐私指示灯：麦克风 / 摄像头 / 屏幕共享占用时在胶囊右上角显示脉动徽标。"""
        from ..core.config import cfg
        if self.orbit_privacy or not cfg.get("privacy.indicator", True):
            return
        if not self.privacy:
            return
        style=cfg.get('privacy.style','halo')
        # 任务签展开时，图标和状态文字已经直接说明占用；收起后必须恢复常驻标志。
        if self.inline and self.inline.primary and self.inline.primary.kind=='privacy' and self.inline.sheet.height()>36 and style!='strong':
            return
        kinds = {str(x.get("kind") or "") for x in self.privacy}
        if "cam" in kinds or "webcam" in kinds:
            col = (255, 59, 48)
        elif "screen" in kinds:
            col = (174, 124, 255)
        else:
            col = (255, 159, 10)
        now = time.monotonic()
        pulse = .5 if not self.fx.on('alerts') or not cfg.get('privacy.flash',True) else .5+.5*math.sin(now*2.8)
        cx, cy = r.right() - 10.0, r.y() + 9.0
        p.save()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        if style=='edge':
            p.setPen(aurora.pen(QtGui.QColor(*col,int((150+85*pulse)*alpha)),2.))
            p.drawLine(QtCore.QPointF(r.right()-48,r.bottom()-3),QtCore.QPointF(r.right()-22,r.bottom()-3))
        glow = QtGui.QRadialGradient(cx, cy, 13.0)
        glow.setColorAt(0.0, QtGui.QColor(*col, int((190 + 50 * pulse) * alpha)))
        glow.setColorAt(0.45, QtGui.QColor(*col, int(95 * alpha)))
        glow.setColorAt(1.0, QtGui.QColor(*col, 0))
        p.setBrush(QtGui.QBrush(glow))
        p.drawEllipse(QtCore.QPointF(cx, cy), 13.0, 13.0)
        # 向外扩散的警示环
        ring_r = 5.4 + 1.4 * pulse
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.setPen(QtGui.QPen(QtGui.QColor(*col, int((135 + 90 * pulse) * alpha)), 1.5))
        if style in ('ring','strong'):
            p.drawEllipse(QtCore.QPointF(cx, cy), ring_r, ring_r)
        # 实心徽标
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(*col, int(245 * alpha)))
        p.drawEllipse(QtCore.QPointF(cx, cy), 3.8, 3.8)
        p.setBrush(QtGui.QColor(255, 255, 255, int(190 * alpha)))
        p.drawEllipse(QtCore.QPointF(cx - 1.1, cy - 1.2), 1.15, 1.15)
        p.restore()

    def _paint_subtitle(self, p, r, a):
        """两行字幕：上面日语（小字，较淡），下面中文（大字）；太长时保留结尾（最新的话）。"""
        x = r.x() + 18
        w = r.width() - 36 - (self._badges_w() if any(self.badges.values()) else 0)
        if any(self.badges.values()):
            self._badges(p, r.right() - 14, r.y() + 16, a)
        cy = r.center().y()
        fj, fz = ui_font(12), ui_font(15, W.DemiBold)
        fmj, fmz = ui_metrics(12), ui_metrics(15, W.DemiBold)

        def tail(fm, text):
            text = " ".join((text or "").split())
            if fm.horizontalAdvance(text) <= w:
                return text
            return fm.elidedText(text, Qt.TextElideMode.ElideLeft, int(w))
        jp = tail(fmj, self.sub_jp)
        zh = tail(fmz, self.sub_zh) or "…"
        top = QtCore.QRectF(x, cy - 22, w, 18)
        bot = QtCore.QRectF(x, cy - 3, w, 24)
        p.setFont(fj)
        p.setPen(theme.text(0.62 * a))
        p.drawText(top, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter, jp)
        p.setFont(fz)
        p.setPen(theme.text(a))
        p.drawText(bot, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter, zh)

    def _badges_w(self) -> float:
        return 12 + 12 * sum(1 for v in self.badges.values() if v)

    def _paint_no_media(self, p, r, a):
        cy = r.center().y()
        p.setFont(icon_font(14))
        p.setPen(theme.text(0.75 * a))
        p.drawText(QtCore.QRectF(r.x() + 16, r.y(), 22, r.height()), Qt.AlignmentFlag.AlignCenter, G.MUSIC)
        p.setFont(ui_font(13, W.Medium))
        p.setPen(theme.text2(a))
        p.drawText(QtCore.QRectF(r.x() + 46, r.y(), r.width() - 60, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "未在播放")
        _ = cy

    def _paint_monitor(self, p, r, a):
        from .widgets import fmt_bytes
        data = self.monitor or {}
        if self.fx.on('instruments'):
            self.fx.instruments(p, r.adjusted(15, 0, -10-self._badges_w(), 0), data, a)
            self._badges(p, r.right()-14, r.center().y(), a)
            return
        readings = [("CPU", "cpu"), ("GPU", "gpu"), ("内存", "mem_pct"), ("↓", "net_down")]
        capacity = max(1, int((r.width() - 14 - self._badges_w()) / 79))
        if capacity < 4:
            readings.pop(1)
            readings = readings[:capacity]
        x = r.left() + 14
        p.save()
        p.setOpacity(p.opacity() * a)
        for name, key in readings:
            val = data.get(key)
            value = "—" if val is None else fmt_bytes(val, True) if key == "net_down" else f"{val:.0f}%"
            p.setFont(ui_font(10, W.Medium))
            p.setPen(theme.text2())
            p.drawText(QtCore.QRectF(x, r.y(), 30, r.height()), Qt.AlignmentFlag.AlignVCenter, name)
            p.setFont(ui_font(12, W.DemiBold, num=True))
            p.setPen(theme.accent_text() if key == "net_down" else theme.text())
            p.drawText(QtCore.QRectF(x + (14 if key == "net_down" else 28), r.y(), 64, r.height()),
                       Qt.AlignmentFlag.AlignVCenter, value)
            x += 79
        p.restore()
        self._badges(p, r.right() - 14, r.center().y(), a)

    def _pet_badge_span(self):
        return 14. * sum(bool(self.badges.get(k)) for k in ('mail', 'wechat', 'qq'))

    def pet_offset(self):
        if not (self.inline and self.inline.primary):
            return 0.
        return (18. + self._pet_badge_span()*.5)*smooth(self.inline.morph.x)

    def _paint_pet(self, p, r, a):
        cx, cy = r.center().x()-self.pet_offset(), r.center().y()
        travel = 9. if self.inline and self.inline.primary else 24.
        sx, sy = getattr(self, "squash", (1.0, 1.0))
        amount, rel = getattr(self, "press", (0.0, 0.0))
        amount = clamp(amount, 0.0, 1.2)
        side_w = abs(rel)                     # 0 = 按在中间，1 = 按在一端
        lean = -rel * min(1.0, amount * 1.6)   # 向没被按的一侧倾斜
        self.pet.spread = amount * (1 - side_w) * 9.0
        self.pet.tilt = amount * (1 - side_w) * 14.0
        p.save()
        p.translate(cx, cy)
        p.translate(lean * travel, 0)            # 明显地偏向没被按的一侧
        p.rotate(lean * 18.0)
        p.scale(sx, sy)                       # 灵动岛被按压时表情一起被压扁
        p.translate(-cx, -cy)
        if self.fx.on('stories') and not self.near:
            age = time.monotonic()-self.fx.story_at
            if 0 <= age <= 3.6 and self.fx.story == 0:
                p.translate(travel*math.sin(age*math.pi/1.8)*math.sin(age*math.pi/3.6), 0)
        self.pet.paint(p, cx, cy - 1, 1.0, a, self.look, self.near)
        p.restore()
        x = r.right() - 14
        self._badges(p, x, cy, a)

    def _badges(self, p, right: float, cy: float, a: float) -> float:
        x = right
        for kind in ("mail", "wechat", "qq"):
            if self.badges.get(kind):
                c = QtGui.QColor(KIND_COLORS.get(kind, KIND_COLORS["other"]))
                c.setAlphaF(a)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawEllipse(QtCore.QPointF(x - 4, cy), 4, 4)
                x -= 13
        return x

    def _deck(self, p, r, scene, a):
        cells = deck.layout(self, scene, r)
        self._deck_center = r.center()
        self.weather_rect = cells.get('weather')
        self.pet_rect = cells.get('pet')
        self.work_rect = cells.get('jobs')
        self.lyric_rect = cells.get('lyrics')
        now = time.monotonic()
        for key, box in cells.items():
            if key == 'date' and scene == 'idle' and self.inline and self.inline.primary:
                fade = smooth(self.inline.morph.x)
                if fade < 1.:
                    deck.widget(p, key, box, self, now, a*(1.-fade))
                self.inline.paint_slot(p, box, a)
            elif key not in ('lyrics','cover','play','bars'):
                deck.widget(p, key, box, self, now, a)
        self._badges(p, r.right()-10, r.center().y(), a)
        return cells

    def _paint_idle(self, p, r, a):
        self._deck(p, r, 'idle', a)

    def _paint_media(self, p, r, a, content=1.):
        cy = r.center().y()
        x = r.x() + 6
        now = time.monotonic()
        playing = self.playing()
        lit = playing and self.fx.on('music')
        bands = self.spectrum.read() if self.spectrum and playing and self.fx.on('spectrum') else None
        self.fx.bands = bands
        peak = bands[0] if bands else self._peak
        dt = clamp(now-self._energy_at, 0., .12)
        self._energy_at = now
        self.fx.energy += ((peak if lit else 0.)-self.fx.energy)*(1.-math.exp(-dt*4.))
        ink = self.light.ink() if self.fx.on('art') else theme.accent_text()
        if self.fx.on('rail') and not (self.inline and self.inline.primary and self.inline.rail):
            aurora.progress(p, r, self.media_pos(), self.media.get('duration'), ink, a*(.76 if playing else .5))
        if not playing:
            cr = QtCore.QRectF(x+4, cy-16, 32, 32)
            self.cover_rect = cr
            self._cover_art(p, r, cr, now, a)
            right = self._badges(p, r.right()-14, cy, a)-4 if any(self.badges.values()) else r.right()-8
            self.play_rect = QtCore.QRectF(right-28, cy-14, 28, 28)
            self._paint_paused(p, cr, self.play_rect, a, ink, content)
            if self.media.get('can_toggle') is False:self.play_rect=None
            return
        cells = self._deck(p, r, 'music', a)
        if self.inline and self.inline.primary and not self.inline.extra and 'bars' not in cells:
            # 窗口压缩到布局剔除频谱时，仅从正文借位，不覆盖播放键。
            text_box = cells['lyrics']
            if text_box.width() >= 60:
                cells['bars'] = QtCore.QRectF(text_box.right()-26, r.y(), 26, r.height())
                text_box.setRight(text_box.right()-35)
        self.cover_rect = self.play_rect = None
        if 'cover' in cells:
            size = min(32., max(26., r.height()-16))
            cr = QtCore.QRectF(0, 0, size, size)
            cr.moveCenter(cells['cover'].center())
            self.cover_rect = cr
            self._cover_art(p, r, cr, now, a)
        if 'play' in cells and self.media.get('can_toggle',True):
            self.play_rect = QtCore.QRectF(cells['play'].x(), cy-14, 28, 28)
            self._play_control(p, self.play_rect, ink, a)
        if 'bars' in cells:
            self._spectrum(p, cells['bars'].x(), cy, now, peak, bands, lit, ink, a*content)
        box = cells['lyrics']
        if self.music_modules[:4] == ['cover','lyrics','bars','play'] and 'bars' in cells and 'play' in cells:
            # 让两行歌词、显示器名及日冕的最高点共享同一条光学中轴。保留两侧控件的安全距离。
            axis=r.center().x()
            span=min(axis-box.left(),box.right()-axis)
            if span>=65:
                box.setLeft(axis-span);box.setRight(axis+span)
        if box.width() > 12:
            self._lyric_content(p, box, now, a*content, ink)

    def _cover_art(self, p, r, cr, now, a):
        change = (ease_out((now-self._cover_at)/.3) if self.fx.on('art') and not Motion.reduced
                  and self._old_cover is not None else 1.)
        p.save()
        p.translate(self.fx.parallax*1.1)
        if self.fx.on('touch') and self.near:
            rel = r.center()+self.look-cr.center()
            strength = clamp(1.-math.hypot(rel.x(), rel.y())/46, 0., 1.)
            p.translate(cr.center())
            p.rotate(rel.x()*.32*strength)
            p.scale(1+.055*strength, 1+.055*strength)
            p.translate(-cr.center())
        if change < 1:
            p.setOpacity(a*(1-change))
            p.drawPixmap(cr.adjusted(change*2, change*2, -change*2, -change*2).toRect(), self._old_cover)
        else:
            self._old_cover = None
        p.setOpacity(a*change)
        if self.cover is not None:
            p.drawPixmap(cr.translated(0, (1.-change)*5).toRect(), self.cover)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.card(1.4))
            p.drawRoundedRect(cr, 7, 7)
            p.setFont(icon_font(13))
            p.setPen(theme.text(.8))
            p.drawText(cr, Qt.AlignmentFlag.AlignCenter, G.MUSIC)
        p.restore()

    def _play_control(self, p, pr, ink, a):
        hov = self.play_hover
        if hov > .01 and self.fx.on('touch'):
            flow.pool(p, pr.center(), 24, ink, a*hov*.21)
        if hov > 0.01:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.hover() if hasattr(theme, "hover") else theme.card(1.2))
            p.setOpacity(a * hov)
            p.drawEllipse(pr.adjusted(1, 1, -1, -1))
            p.setOpacity(1.0)
        p.setFont(icon_font(14))
        p.setPen(theme.text(a))
        p.drawText(pr, Qt.AlignmentFlag.AlignCenter, G.PAUSE if self.media.get("playing") else G.PLAY)

    def _spectrum(self, p, bx, cy, now, peak, bands, lit, ink, a):
        t = now
        pk = clamp(peak*1.6, 0, 1) if lit else 0.
        for i in range(4):
            target = (0.16 + pk * (0.55 + 0.45 * math.sin(t * (7.3 + i * 2.1) + i * 1.7) ** 2)) * (.8 + .22*self.fx.energy)
            if bands:
                target = .035+bands[i]*.94
            self._bars[i] += (target-self._bars[i])*(.52 if target > self._bars[i] else .18)
            if self.inline and self.inline.primary:
                continue
            h = 4 + 14 * self._bars[i]
            br = QtCore.QRectF(bx + i * 7, cy - h / 2, 3.6, h)
            c = flow.alpha(flow.mix(theme.text(), ink, .25+.5*pk), .87*a)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(br, 1.8, 1.8)
        if self.inline and self.inline.primary:
            self.inline.paint_slot(p, QtCore.QRectF(bx,cy-15,26,30),a,self._bars,
                                   flow.mix(theme.text(),ink,.25+.5*pk))

    def _lyric_content(self, p, box, now, a, ink):
        p.save()
        p.setClipRect(box, Qt.ClipOperation.IntersectClip)
        pos = self.media_pos()+self.lyric_offset_ms/1000.
        idx, line, _ = self.lyrics.at(pos) if self.lyrics and self.playing() else (-1, "", "")
        if idx != self._lyr_idx:
            self._lyr_prev = self._lyr_idx if self._lyr_idx >= 0 and idx == self._lyr_idx+1 else None
            # 预告行已在原位，开唱时接管它而不是再从透明滑入一次。
            self._lyr_idx = idx
            self._lyr_t = now - 1. if self._preview == idx else now
            self._preview = None
        if not line:
            self._paint_break(p, box, idx, pos, now, a, ink)
        else:
            # 从展开态回到当前句或拖动进度时不补演中间的换句动效。
            duration = flow.transition(self.lyrics, idx)
            elapsed = now-self._lyr_t
            k = 1. if not self.fx.on("transition") or pos-self.lyrics.times[idx] > duration else ease_out(elapsed/duration)
            if self._lyr_prev is not None and k < 1. and self.lyrics.lines[self._lyr_prev]:
                self._paint_pair(p, box.translated(0, -6*k), self._lyr_prev, pos, ink, a*(1-k)**2, 1.)
            delay = min(.06, duration*.23)
            sub = 1. if k >= 1 else ease_out((elapsed-delay)/(duration-delay))
            self._paint_pair(p, box.translated(0, 7*(1-k)), idx, pos, ink, a*k, sub)
        p.restore()

    def _paint_pair(self, p, box, idx, pos, ink, opacity, sub):
        tr = self.lyrics.trans[idx] if self.lyric_translation else ""
        th = ui_metrics(self.translation_px).height()+1 if tr else 0
        swap = bool(tr and cfg.get('hub.swap'))
        ink = theme.detail('lyric',ink)
        main = box.adjusted(0, th, 0, 0) if swap else box.adjusted(0, 0, 0, -th)
        flow.draw_line(p, main, self.lyrics, idx, pos, self.lyric_px, ink,
                       karaoke=self.lyric_karaoke, opacity=opacity, animate=self.fx.on("music"))
        if tr:
            fm = ui_metrics(self.translation_px)
            y = box.top() if swap else main.center().y()+ui_metrics(self.lyric_px, W.DemiBold).height()/2+1
            p.setFont(ui_font(self.translation_px))
            p.setPen(theme.text(.81*opacity*sub))
            p.drawText(QtCore.QRectF(box.x(), y+2*(1-sub), box.width(), th), Qt.AlignmentFlag.AlignCenter,
                       fm.elidedText(tr, Qt.TextElideMode.ElideRight, int(box.width()-2)))

    def _paint_paused(self, p, cover, button, a, ink, content):
        # 书签态：暂停后不保留歌词字号和频谱的占位，位置数据继续可读。
        x, cy = cover.right()+10, button.center().y()
        w = button.left()-x-7
        p.save()
        p.setOpacity(a)
        if w > 14:
            p.save()
            p.setOpacity(a*content)
            p.translate(0, 4*(1-content))
            sub = self.media.get('artist') or self.media.get('app_name') or '已暂停'
            for label, px, weight, dy, tone in ((self.media['title'], 13, W.DemiBold, -8, theme.text()),
                                                 (sub, 10, W.Normal, 7, theme.text(.71))):
                p.setFont(ui_font(px, weight))
                p.setPen(tone)
                p.drawText(QtCore.QRectF(x, cy+dy-9, w, 18), Qt.AlignmentFlag.AlignVCenter,
                           ui_metrics(px, weight).elidedText(label, Qt.TextElideMode.ElideRight, int(w)))
            p.restore()
        if self.media.get('can_toggle') is False:
            p.restore()
            return
        p.setPen(aurora.pen(flow.alpha(ink, .26+.36*self.play_hover)))
        p.setBrush(flow.alpha(ink, .13+.16*self.play_hover))
        p.drawEllipse(button.adjusted(1, 1, -1, -1))
        p.translate(button.center())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        tri = QtGui.QPainterPath(QtCore.QPointF(-3.3, -4.6))
        tri.quadTo(-3.3, -6.1, -2., -5.25)
        tri.lineTo(5., -.9)
        tri.quadTo(6.4, 0., 5., .9)
        tri.lineTo(-2., 5.25)
        tri.quadTo(-3.3, 6.1, -3.3, 4.6)
        tri.closeSubpath()
        p.drawPath(tri)
        p.restore()

    def _paint_break(self, p, box, idx, pos, now, a, ink):
        self._preview = None
        if self.lyrics:
            j = idx+1
            while j < len(self.lyrics.lines) and not self.lyrics.lines[j]:
                j += 1
            left, span = None, 0.
            if j < len(self.lyrics.lines):
                left = self.lyrics.times[j]-pos
                span = self.lyrics.times[j]-(self.lyrics.times[idx] if idx >= 0 else 0.)
                if left < 1. and self.fx.on('transition'):
                    self._preview = j
                    k = smooth((1.-left)/.75)
                    self._paint_pair(p, box, j, pos, ink, a*k*.86, k)
                    a *= 1-k
            label = '尾奏' if left is None else '前奏' if idx < 0 else '间奏'
            aurora.interlude(p, box, ink, left, span, label, a, self.fx.on('music'))
            return
        message = {'loading':'正在同步歌词', 'error':self.media.get('title')}.get(self._lyr_state) or self.media.get('title') or '暂无歌词'
        p.setFont(ui_font(12, W.Medium))
        p.setPen(theme.text(a*.76))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter,
                   ui_metrics(12, W.Medium).elidedText(message, Qt.TextElideMode.ElideRight, int(box.width())))

    def _paint_activity(self, p, r, a):
        act = self.activity or {}
        cy = r.center().y()
        t = act.get("type")
        effects = self.fx.on("alerts")
        elapsed = time.monotonic()-act.get("start", 0)
        enter = ease_out(elapsed/.32) if effects else 1.
        color = act.get("color")
        # 左侧图标圆
        d = 26
        cr = QtCore.QRectF(r.x() + 9, cy - d / 2, d, d)
        if color is not None and not (effects and act.get("cue") == "mail"):
            c = QtGui.QColor(color)
            c.setAlphaF(a)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(cr)
            p.setPen(QtGui.QColor(255, 255, 255, round(255 * a)))
        else:
            p.setPen(theme.text(a))
        img = act.get("icon")
        if effects and aurora.activity_icon(p, cr, act, elapsed, a):
            pass
        elif isinstance(img, QtGui.QPixmap):
            p.setOpacity(a)
            p.drawPixmap(cr.toRect(), img)
            p.setOpacity(1)
        else:
            p.setFont(icon_font(13 if color is not None else 16))
            p.drawText(cr, Qt.AlignmentFlag.AlignCenter, act.get("glyph", G.BELL))
        x = cr.right() + 10
        if t in ("volume", "brightness"):
            now = time.monotonic()
            v_target = clamp(act.get("value", 0.0), 0.0, 1.0)
            dt = clamp(now - (self._act_frame_t or now), 0.0, 0.05)
            self._act_frame_t = now
            # 帧率无关的指数缓动：连续调音量时滑条会顺滑追随目标，而不是瞬间跳变。
            k = 1.0 - math.exp(-dt * 15.0) if effects else 1.
            self._act_val += (v_target - self._act_val) * k
            v = clamp(self._act_val, 0.0, 1.0)
            bw = r.right() - 52 - x
            pulse = clamp(1.0 - (now - self._act_change_t) / 0.55, 0.0, 1.0) if self._act_change_t else 0.0
            pulse = pulse * pulse * (3.0 - 2.0 * pulse) if effects else 0.
            th = 6.0 + 0.8 * pulse
            track = QtCore.QRectF(x, cy - th / 2.0, bw, th)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.track())
            p.drawRoundedRect(track, th / 2.0, th / 2.0)
            fill_w = max(4.0, bw * v * enter)
            # 填充条用主题强调色做柔和渐变 + 头部微光，变化时带回弹式光晕。
            fill = theme.text(a)
            acc = theme.accent
            if effects and t == 'brightness':
                fill = flow.alpha(QtGui.QColor('#86c7ff'), a)
                acc = flow.mix(fill, QtGui.QColor('#ffd482'), v)
            grad = QtGui.QLinearGradient(x, 0, x + max(fill_w, 1.0), 0)
            grad.setColorAt(0.0, fill)
            grad.setColorAt(1.0, QtGui.QColor(acc.red(), acc.green(), acc.blue(), fill.alpha()))
            p.setBrush(grad)
            p.drawRoundedRect(QtCore.QRectF(x, cy - th / 2.0, fill_w, th), th / 2.0, th / 2.0)
            if pulse > 0.01 and enter > 0.2:
                hx = x + fill_w
                halo = QtGui.QRadialGradient(hx, cy, 9.0 + 7.0 * pulse)
                halo.setColorAt(0.0, QtGui.QColor(acc.red(), acc.green(), acc.blue(), int(145 * pulse * a)))
                halo.setColorAt(1.0, QtGui.QColor(acc.red(), acc.green(), acc.blue(), 0))
                p.setBrush(halo)
                p.drawEllipse(QtCore.QPointF(hx, cy), 9.0 + 7.0 * pulse, 9.0 + 7.0 * pulse)
                p.setBrush(QtGui.QColor(255, 255, 255, int(220 * pulse * a)))
                p.drawEllipse(QtCore.QPointF(hx, cy), 2.8, 2.8)
            p.setFont(ui_font(12.5, W.DemiBold, num=True))
            p.setPen(theme.text(a))
            p.drawText(QtCore.QRectF(r.right() - 48, r.y(), 34, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       "静音" if act.get("muted") else f"{round(v_target * 100)}")
            return
        title = act.get("title", "")
        sub = act.get("sub", "")
        p.setFont(ui_font(13, W.DemiBold))
        fm = QtGui.QFontMetrics(p.font())
        tw = fm.horizontalAdvance(title)
        avail = r.right() - 14 - x
        tc = act.get("title_color")
        p.setPen(QtGui.QColor(tc) if tc else theme.text(a))
        p.drawText(QtCore.QRectF(x, r.y(), min(tw + 2, avail), r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, int(avail)))
        if sub and tw + 10 < avail:
            p.setFont(ui_font(12))
            fm2 = QtGui.QFontMetrics(p.font())
            sc = act.get("sub_color")
            p.setPen(QtGui.QColor(sc) if sc else theme.text2(a))
            sw = avail - tw - 10
            p.drawText(QtCore.QRectF(x + tw + 10, r.y(), sw, r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm2.elidedText(sub, Qt.TextElideMode.ElideRight, int(sw)))
