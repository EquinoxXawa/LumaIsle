# -*- coding: utf-8 -*-
"""收起状态的内容（直接画在灵动岛上，不用子控件）。

三种内容，优先级：临时活动 > 正在播放 > 常态（时间 + 天气 + 未读小圆点）。
"""
from __future__ import annotations

import math
import time

from PySide6 import QtCore, QtGui

from .anim import clamp, ease_out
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

# 歌词/长文本字形宽度缓存：文本不变时无需每帧重复测量每个字符。
_TEXT_METRICS_CACHE: dict[tuple[str, int], tuple[object, float, list[float]]] = {}


def _text_metrics(text: str, px: float):
    key = (text or "", max(1, round(px)))
    hit = _TEXT_METRICS_CACHE.get(key)
    if hit is None:
        fm = ui_metrics(key[1], W.Medium)
        widths = [0.0]
        for ch in key[0]:
            widths.append(widths[-1] + fm.horizontalAdvance(ch))
        if len(_TEXT_METRICS_CACHE) > 320:
            _TEXT_METRICS_CACHE.clear()
        hit = (fm, widths[-1], widths)
        _TEXT_METRICS_CACHE[key] = hit
    return hit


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
        self._near = False
        self.blink_at = time.monotonic() + 2.5
        self.last_attention = time.monotonic()
        self.surprise_until = 0.0
        self._t = time.monotonic()
        self.spread = 0.0          # 被按压时两眼额外分开的距离（s=1 时的像素）
        self.tilt = 0.0            # 被按压时每只眼向外倾斜的角度

    # ---------- 事件 ----------
    def react(self, kind: str = "surprise"):
        self.last_attention = time.monotonic()
        if kind == "surprise":
            self.surprise_until = time.monotonic() + 1.4
            self.wide.v += 9.0

    def _pick(self):
        import random
        choices = [m for m in self.MOODS if m != self._last_mood]
        self.mood = random.choice(choices)
        self._last_mood = self.mood

    # ---------- 状态推进 ----------
    def _step(self, look: QtCore.QPointF, near: bool, s: float):
        now = time.monotonic()
        dt = min(0.05, max(0.001, now - self._t))
        self._t = now
        if near and not self._near:
            self._pick()                       # 鼠标刚靠近：随机换表情
        elif not near and self._near:
            self.mood = "default"
        self._near = near
        if near:
            self.last_attention = now
        m = self.mood if near else "default"
        if now < self.surprise_until:
            m = "surprise"
        self._m = m
        # 视线
        if not near and abs(look.x()) > 420 * s:
            tx = math.sin(now * 0.55) * 0.8 + math.sin(now * 1.7) * 0.15
            ty = math.sin(now * 0.37) * 0.35
        else:
            tx = clamp(look.x() / (90.0 * s), -1, 1)
            ty = clamp(look.y() / (60.0 * s), -1, 1)
        if m == "shy":
            tx, ty = tx * 0.3 + 0.5, 0.75          # 害羞：看向斜下方
        self.ex.to(tx)
        self.ey.to(ty)
        self.lh.to({"happy": 1, "laugh": 1, "shy": 0.55, "wink": 1}.get(m, 0) if m != "wink" else 0)
        self.rh.to({"happy": 1, "laugh": 1, "shy": 0.55, "wink": 1}.get(m, 0))
        self.tired.to(0.55 if (now - self.last_attention > 60 and m == "default") else 0.0)
        self.wide.to({"star": 0.3, "surprise": 0.35}.get(m, 0.0))
        self.morph.to(1.0 if m in ("love", "squint", "pout") else 0.0)
        self.blush.to({"shy": 1.0, "love": 0.8, "happy": 0.5, "laugh": 0.6, "wink": 0.5}.get(m, 0.0))
        for sp in (self.ex, self.ey, self.lh, self.rh, self.tired, self.wide, self.morph, self.blush):
            sp.step(dt)
        # 眨眼（特殊表情时不眨）
        dur = 0.16 + 0.18 * self.tired.x
        if now >= self.blink_at + dur:
            gap = 2.4 + (math.sin(now * 12.9898) * 0.5 + 0.5) * 3.2
            self.blink_at = now + gap * (1.6 if self.tired.x > 0.3 else 1.0)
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
        eye_col = theme.text(0.95 * a)
        glow_col = QtGui.QColor(theme.on_color()) if theme.dark else QtGui.QColor(0, 0, 0, 0)
        pink = QtGui.QColor(255, 92, 138)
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
        self.cover: QtGui.QPixmap | None = None
        self.activity: dict | None = None
        self._act_val: float = 0.0
        self._act_frame_t: float = 0.0
        self._act_change_t: float = 0.0
        self.badges: dict[str, int] = {}
        self.weather: tuple | None = None   # (glyph, "18°", font_family)
        self.ticker: list[tuple[str, float, float]] = []  # (name, price, pct)
        self._mode = "idle"
        self._mode_t = 0.0
        # 收起态视图（滚轮切换）：clock = 时间天气，pet = 可爱形象，music = 音乐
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
        self.pet = PetFace()
        self._bars = [0.0] * 4
        self._peak = 0.0
        # 歌词（由 app 设置：services.lyrics.Lyrics 或 None）
        self.lyrics = None
        self._lyr_state = "idle"      # idle / loading / none / ready
        self.lyric_px = LYRIC_SIZE_DEFAULT
        self._lyr_w = 0.0
        self._lyr_idx = -2
        self._lyr_prev = ""
        self._lyr_t = 0.0
        self._lyr_cur = ""
        self._lyr_tr_cur = ""
        self._lyr_tr_prev = ""
        self._lyr_tr_t = -10.0
        self._lyr_w_from = 0.0
        self._lyr_w_to = 0.0
        self._lyr_w_t = -10.0
        self._lyr_anim_w = 0.0
        self._lyr_beat = 0.0
        self._lyr_beat_avg = 0.0
        self._lyr_beat_last = 0.0
        self._lyr_beat_paint = 0.0
        self.lyric_offset_ms = 0
        self.lyric_translation = True
        self.lyric_karaoke = True
        # 隐私设备占用（麦克风 / 摄像头）指示点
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
    def set_media(self, m: dict):
        self.media = m or {}

    def lyric_font(self) -> QtGui.QFont:
        return ui_font(self.lyric_px, W.Medium)

    def _sync_lyric_width(self):
        """按当前字号与整首最长一行计算胶囊宽度，避免每句都抖动。"""
        if self.lyrics:
            fm = ui_metrics(self.lyric_px, W.Medium)
            widest = max((fm.horizontalAdvance(x) for x in self.lyrics.lines), default=0)
            if self.lyric_translation:
                fmt = ui_metrics(max(9, int(round(self.lyric_px * 0.68))), W.Normal)
                widest = max(widest, max((fmt.horizontalAdvance(x) for x in self.lyrics.trans if x), default=0))
            max_w = min(LYRIC_MAX_W, max(760.0, 760.0 * self.lyric_px / LYRIC_SIZE_DEFAULT))
            self._lyr_w = clamp(widest + 160, W_TEXT, max_w)
        else:
            self._lyr_w = 0.0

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
        self.monitor = dict(st or {})

    def set_lyrics(self, lyr):
        """设置当前歌曲的歌词；按最长一行确定胶囊宽度（避免每句都改变宽度）。"""
        now = time.monotonic()
        if lyr:
            self.lyrics = lyr
            self._lyr_state = "ready"
            # 新歌词就绪：让首行从下方弹性滑入并淡入；' ' 作为虚拟旧行触发入场动效
            self._lyr_prev = " "
            self._lyr_idx, self._lyr_t = -2, now
            self._lyr_cur = self._lyr_tr_cur = self._lyr_tr_prev = ""
            self._lyr_tr_t = now
            self._sync_lyric_width()
            self._lyr_w_from = self._anim_lyric_width(now)
            self._lyr_w_to = self._lyr_w
            self._lyr_w_t = now
        else:
            # 切歌过渡：保留旧行状态，让下一次 paint 自动把它淡出
            self.lyrics = None
            self._lyr_state = "idle"

    def set_lyrics_state(self, state: str):
        """歌词加载状态：loading=同步中，none=暂无歌词，error=加载失败（后台仍会重试）。"""
        if state not in ("idle", "loading", "none", "error", "ready"):
            state = "idle"
        if state == self._lyr_state:
            return
        self._lyr_state = state
        now = time.monotonic()
        if state in ("loading", "none", "error"):
            self.lyrics = None
            # 保留 _lyr_idx/_lyr_cur 以便旧歌词平滑淡出
            self._lyr_w_from = self._anim_lyric_width(now)
            self._lyr_w_to = 360.0 if state == "loading" else (330.0 if state == "error" else 300.0)
            self._lyr_w_t = now
        elif state == "idle":
            self._lyr_w_from = self._anim_lyric_width(now)
            self._lyr_w_to = 300.0
            self._lyr_w_t = now

    def media_pos(self) -> float:
        m = self.media
        pos = float(m.get("position") or 0)
        if m.get("playing"):
            pos += time.monotonic() - float(m.get("stamp") or time.monotonic())
        dur = float(m.get("duration") or 0)
        return min(pos, dur) if dur > 0 else pos

    def lyric_now(self) -> tuple[int, str, str]:
        """-> (行号, 歌词, 翻译)；没有歌词 / 没在播放时行号为 -1。"""
        if not self.playing() or not self.lyrics or not self.media.get("title"):
            return -1, "", ""
        return self.lyrics.at(self.media_pos() + self.lyric_offset_ms / 1000.0)

    def _lyric_width_for(self, text: str, tr: str = "") -> float:
        fm = ui_metrics(self.lyric_px, W.Medium)
        w = _text_metrics(text or "", self.lyric_px)[1]
        if tr and self.lyric_translation:
            ft = ui_metrics(max(9, int(round(self.lyric_px * 0.68))), W.Normal)
            w = max(w, float(ft.horizontalAdvance(tr)))
        max_w = min(LYRIC_MAX_W, max(760.0, 760.0 * self.lyric_px / LYRIC_SIZE_DEFAULT))
        return clamp(w + 160.0, 320.0, max_w)

    @staticmethod
    def _ease_back(x: float) -> float:
        x = clamp(x, 0.0, 1.0)
        c1 = 1.70158
        c3 = c1 + 1.0
        y = x - 1.0
        return 1.0 + c3 * y * y * y + c1 * y * y

    def _anim_lyric_width(self, now: float) -> float:
        if self._lyr_w_to > 0.0:
            k = self._ease_back((now - self._lyr_w_t) / 0.38)
            self._lyr_anim_w = self._lyr_w_from + (self._lyr_w_to - self._lyr_w_from) * k
        else:
            self._lyr_anim_w = max(self._lyr_anim_w, self._lyr_w if self.lyrics else 0.0)
        return clamp(max(300.0, self._lyr_anim_w), 300.0, LYRIC_CAPSULE_MAX_W - 34.0)

    def _step_beat(self, peak: float, now: float) -> float:
        dt = clamp(now - self._lyr_beat_paint, 0.0, 0.12)
        self._lyr_beat_paint = now
        p = clamp(float(peak or 0.0), 0.0, 1.0)
        if p > max(0.16, self._lyr_beat_avg * 1.45) and now - self._lyr_beat_last > 0.22:
            self._lyr_beat = 1.0
            self._lyr_beat_last = now
        self._lyr_beat_avg += (p - self._lyr_beat_avg) * 0.04
        self._lyr_beat *= math.exp(-dt * 8.0)
        return self._lyr_beat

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
        self.cover = rounded_pixmap(img, 26, 7) if img is not None else None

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
        if m != self._mode:
            self._mode = m
            self._mode_t = now
        return m

    def busy(self) -> bool:
        """是否需要持续动画帧。"""
        return self.mode() in ("media", "activity", "pet", "subtitle") or time.monotonic() - self._view_t < 1.4

    # --- 尺寸 ---
    def size_hint(self) -> tuple[float, float]:
        m = self.mode()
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
            h = float(H_MEDIA)
            if self.lyrics:
                fh = float(ui_metrics(self.lyric_px, W.Medium).height())
                if self.lyric_translation and any(self.lyrics.trans):
                    fh += float(ui_metrics(max(9, int(round(self.lyric_px * 0.68))), W.Normal).height()) - 4
                h = max(h, fh + 14)
            now = time.monotonic()
            w = self._anim_lyric_width(now)
            return min(LYRIC_CAPSULE_MAX_W, max(300.0, w) + 34 + nb * 12), h
        if m == "monitor":
            return 348 + nb * 12, H_MEDIA
        if m == "pet":
            return 150 + nb * 14, H_IDLE
        w = 150 + (64 if self.weather else 0) + nb * 14
        return w, H_IDLE

    # --- 绘制 ---
    def paint(self, p: QtGui.QPainter, r: QtCore.QRectF, alpha: float, peak: float):
        if alpha <= 0.01 or r.width() < 40:
            return
        m = self.mode()
        fade = ease_out((time.monotonic() - self._mode_t) / 0.28)
        a = alpha * fade
        self._peak = self._peak * 0.6 + peak * 0.4
        p.save()
        p.setClipRect(r.adjusted(6, 0, -6, 0), Qt.ClipOperation.IntersectClip)
        p.translate(0.0, (1.0 - fade) * 3.0)
        if m != "media":
            self.play_rect = None
        if m == "activity":
            self._paint_activity(p, r, a)
        elif m == "subtitle":
            self._paint_subtitle(p, r, a)
        elif m == "media":
            if not self.media.get("title"):
                self._paint_no_media(p, r, a)
            else:
                self._paint_media(p, r, a)
        elif m == "monitor":
            self._paint_monitor(p, r, a)
        elif m == "pet":
            self._paint_pet(p, r, a)
        else:
            self._paint_idle(p, r, a)
        p.restore()
        self._paint_privacy(p, r, alpha)
        if m != "activity":
            self._paint_dots(p, r, alpha)

    def _paint_privacy(self, p, r, alpha):
        """隐私指示灯：麦克风 / 摄像头 / 屏幕共享占用时在胶囊右上角显示脉动徽标。"""
        from ..core.config import cfg
        if not cfg.get("privacy.indicator", True):
            return
        if not self.privacy:
            return
        kinds = {str(x.get("kind") or "") for x in self.privacy}
        if "cam" in kinds or "webcam" in kinds:
            col = (255, 59, 48)
        elif "screen" in kinds:
            col = (174, 124, 255)
        else:
            col = (255, 159, 10)
        now = time.monotonic()
        pulse = 0.5 + 0.5 * math.sin(now * 4.4)
        cx, cy = r.right() - 10.0, r.y() + 9.0
        p.save()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        glow = QtGui.QRadialGradient(cx, cy, 13.0)
        glow.setColorAt(0.0, QtGui.QColor(*col, int((190 + 50 * pulse) * alpha)))
        glow.setColorAt(0.45, QtGui.QColor(*col, int(95 * alpha)))
        glow.setColorAt(1.0, QtGui.QColor(*col, 0))
        p.setBrush(QtGui.QBrush(glow))
        p.drawEllipse(QtCore.QPointF(cx, cy), 13.0, 13.0)
        # 向外扩散的警示环
        ring_r = 5.5 + 4.5 * pulse
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.setPen(QtGui.QPen(QtGui.QColor(*col, int((135 + 90 * pulse) * alpha)), 1.5))
        p.drawEllipse(QtCore.QPointF(cx, cy), ring_r, ring_r)
        # 实心徽标
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(*col, int(245 * alpha)))
        p.drawEllipse(QtCore.QPointF(cx, cy), 3.8, 3.8)
        p.setBrush(QtGui.QColor(255, 255, 255, int(190 * alpha)))
        p.drawEllipse(QtCore.QPointF(cx - 1.1, cy - 1.2), 1.15, 1.15)
        p.restore()

    def _paint_dots(self, p, r, alpha):
        """（已关闭）切换视图时不显示页码小圆点。"""
        return
        k = time.monotonic() - self._view_t
        if k > 1.4:
            return
        a = alpha * (1.0 if k < 0.9 else max(0.0, 1 - (k - 0.9) / 0.5))
        n = len(self.views)
        cx = r.center().x()
        y = r.bottom() - 4.5 if r.height() > 30 else r.bottom() - 3
        for i, v in enumerate(self.views):
            on = v == self.view
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.text((0.9 if on else 0.3) * a))
            w = 9 if on else 3.4
            x = cx + (i - (n - 1) / 2) * 9
            p.drawRoundedRect(QtCore.QRectF(x - w / 2, y - 1.7, w, 3.4), 1.7, 1.7)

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
        """BrimDeck 风格的系统紧凑读数：CPU / GPU / 内存 / 实时网速。"""
        st = self.monitor or {}
        cpu = float(st.get("cpu") or 0.0)
        gpu = st.get("gpu")
        mem = float(st.get("mem_pct") or 0.0)
        down = float(st.get("net_down") or 0.0)

        def rate(v: float) -> str:
            if v >= 1024 * 1024:
                return f"{v / 1024 / 1024:.1f}M/s"
            if v >= 1024:
                return f"{v / 1024:.0f}K/s"
            return f"{v:.0f}B/s"

        cols = [
            ("CPU", f"{cpu:.0f}%", clamp(cpu / 100.0, 0.0, 1.0), QtGui.QColor("#5AC8FA")),
            ("GPU", "--" if gpu is None else f"{float(gpu):.0f}%",
             0.0 if gpu is None else clamp(float(gpu) / 100.0, 0.0, 1.0), QtGui.QColor("#BF5AF2")),
            ("内存", f"{mem:.0f}%", clamp(mem / 100.0, 0.0, 1.0), QtGui.QColor("#30D158")),
            ("网速", rate(down), clamp(down / (8 * 1024 * 1024), 0.0, 1.0), QtGui.QColor("#FF9F0A")),
        ]
        pad = 16.0
        gap = 8.0
        w = (r.width() - pad * 2 - gap * 3) / 4
        for i, (label, value, frac, color) in enumerate(cols):
            x = r.x() + pad + i * (w + gap)
            p.setFont(ui_font(9.5))
            p.setPen(theme.text2(0.78 * a))
            p.drawText(QtCore.QRectF(x, r.y() + 5, w, 12),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
            p.setFont(ui_font(13, W.DemiBold, num=True))
            p.setPen(theme.text(0.95 * a))
            p.drawText(QtCore.QRectF(x, r.y() + 15, w, 17),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, value)
            # 底部液光线：BrimDeck 式细读条
            br = QtCore.QRectF(x, r.bottom() - 7.5, w, 2.5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(255, 255, 255, int(26 * a)))
            p.drawRoundedRect(br, 1.2, 1.2)
            c = QtGui.QColor(color)
            c.setAlphaF(a)
            p.setBrush(c)
            p.drawRoundedRect(QtCore.QRectF(br.x(), br.y(), max(2.0, br.width() * frac), br.height()), 1.2, 1.2)

    def _paint_pet(self, p, r, a):
        cx, cy = r.center().x(), r.center().y()
        sx, sy = getattr(self, "squash", (1.0, 1.0))
        amount, rel = getattr(self, "press", (0.0, 0.0))
        amount = clamp(amount, 0.0, 1.2)
        side_w = abs(rel)                     # 0 = 按在中间，1 = 按在一端
        lean = -rel * min(1.0, amount * 1.6)   # 向没被按的一侧倾斜
        self.pet.spread = amount * (1 - side_w) * 9.0
        self.pet.tilt = amount * (1 - side_w) * 14.0
        p.save()
        p.translate(cx, cy)
        p.translate(lean * 24.0, 0)            # 明显地偏向没被按的一侧
        p.rotate(lean * 18.0)
        p.scale(sx, sy)                       # 灵动岛被按压时表情一起被压扁
        p.translate(-cx, -cy)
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

    def _paint_idle(self, p, r, a):
        cy = r.center().y()
        now = time.localtime()
        p.setFont(ui_font(15, W.DemiBold, num=True))
        p.setPen(theme.text(a))
        txt = time.strftime("%H:%M", now)
        p.drawText(QtCore.QRectF(r.x() + 18, r.y(), 80, r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)
        # 时钟旁补上日期 / 星期，收起态不再只剩一个孤零零的时间
        tw = QtGui.QFontMetrics(p.font()).horizontalAdvance(txt)
        wd = "一二三四五六日"[now.tm_wday]
        p.setFont(ui_font(11, W.Medium))
        p.setPen(theme.text3(a))
        p.drawText(QtCore.QRectF(r.x() + 26 + tw, r.y(), 90, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   f"{now.tm_mon}/{now.tm_mday} 周{wd}")
        x = r.right() - 16
        x = self._badges(p, x, cy, a) - 4
        if self.weather:
            glyph, temp = self.weather[0], self.weather[1]
            fam = self.weather[2] if len(self.weather) > 2 else None
            p.setFont(ui_font(13, W.Medium, num=True))
            p.setPen(theme.text2(a))
            fm = QtGui.QFontMetrics(p.font())
            tw = fm.horizontalAdvance(temp)
            p.drawText(QtCore.QRectF(x - tw, r.y(), tw + 2, r.height()), Qt.AlignmentFlag.AlignVCenter, temp)
            f = icon_font(13)
            if fam:
                f.setFamilies([fam, "Segoe Fluent Icons", "Segoe UI Symbol"])
            p.setFont(f)
            p.drawText(QtCore.QRectF(x - tw - 22, r.y(), 20, r.height()), Qt.AlignmentFlag.AlignCenter, glyph)

    def _paint_media(self, p, r, a):
        cy = r.center().y()
        x = r.x() + 6
        now = time.monotonic()
        beat = self._step_beat(self._peak, now)
        cr = QtCore.QRectF(x + 2, cy - 13, 26, 26)
        p.setOpacity(a)
        if self.cover is not None:
            p.drawPixmap(cr.toRect(), self.cover)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.card(1.4))
            p.drawRoundedRect(cr, 7, 7)
            p.setFont(icon_font(13))
            p.setPen(theme.text(0.8))
            p.drawText(cr, Qt.AlignmentFlag.AlignCenter, G.MUSIC)
        p.setOpacity(1.0)
        if beat > 0.02:
            p.save()
            ring = QtGui.QColor(theme.accent)
            ring.setAlphaF(clamp(a * 0.62 * beat, 0.0, 1.0))
            p.setPen(QtGui.QPen(ring, 1.2 + 0.9 * beat))
            p.setBrush(Qt.BrushStyle.NoBrush)
            pad = 2.0 + 2.2 * beat
            p.drawRoundedRect(cr.adjusted(-pad, -pad, pad, pad), 7.0 + pad, 7.0 + pad)
            p.restore()
        # 最右侧：播放 / 暂停键（收起时也能直接点）；左边是音频律动条（跟随系统输出峰值）
        right = self._badges(p, r.right() - 14, cy, a) - 4 if any(self.badges.values()) else r.right() - 8
        pr = QtCore.QRectF(right - 28, cy - 14, 28, 28)
        self.play_rect = pr
        hov = self.play_hover
        if hov > 0.01:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.hover() if hasattr(theme, "hover") else theme.card(1.2))
            p.setOpacity(a * hov)
            p.drawEllipse(pr.adjusted(1, 1, -1, -1))
            p.setOpacity(1.0)
        p.setFont(icon_font(14))
        p.setPen(theme.text(a))
        p.drawText(pr, Qt.AlignmentFlag.AlignCenter, G.PAUSE if self.media.get("playing") else G.PLAY)
        bars_w = 26
        bx = pr.left() - 6 - bars_w
        t = now
        pk = clamp(self._peak * 1.6, 0, 1)
        for i in range(4):
            target = (0.16 + pk * (0.55 + 0.45 * math.sin(t * (7.3 + i * 2.1) + i * 1.7) ** 2)) * (0.78 + 0.42 * beat)
            self._bars[i] += (target - self._bars[i]) * 0.35
            h = 4 + 14 * self._bars[i]
            br = QtCore.QRectF(bx + i * 7, cy - h / 2, 3.6, h)
            c = theme.text(0.85 * a)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(br, 1.8, 1.8)
        if beat > 0.03:
            p.save()
            edge = QtGui.QColor(theme.accent)
            edge.setAlphaF(clamp(a * 0.42 * beat, 0.0, 1.0))
            p.setPen(QtGui.QPen(edge, 1.0 + 0.6 * beat))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), max(4.0, (r.height() - 3.0) / 2.0), max(4.0, (r.height() - 3.0) / 2.0))
            p.restore()
        # 中间：当前歌词 / 间奏预告 / 标题 · 歌手
        tx = cr.right() + 10
        tw = bx - 10 - tx
        pos = self.media_pos() + self.lyric_offset_ms / 1000.0
        title_text = (self.media.get("title") or "").strip()
        is_playing = self.playing()
        if is_playing and self.lyrics and self.media.get("title"):
            idx, line, tr = self.lyrics.at(pos)
        else:
            idx, line, tr = -1, "", ""
        has_lyrics = bool(is_playing and self.lyrics and self.lyrics.times)
        status_text = ""
        preview_mode = False
        next_line = ""
        next_in = None
        if not is_playing:
            # 暂停 / 已停止：不显示歌词、间奏预告或倒计时，只保留标题。
            line, tr, status_text = "", "", ""
        elif has_lyrics:
            if idx < 0:
                # 歌曲开头、第一句尚未到时：显示前奏倒计时/预告
                next_line = self.lyrics.lines[0] if self.lyrics.lines else ""
                next_in = max(0.0, self.lyrics.times[0] - pos)
                if next_in > 0.0:
                    preview_mode = True
                    line, tr = "", ""
            elif not (line or "").strip():
                # 只有时间轴上明确给出的空歌词行才算间奏；
                # 正常歌词行无论持续多久都不会被中途切成间奏，避免长句歌词突然消失。
                j = idx + 1
                while j < len(self.lyrics.times) and not (self.lyrics.lines[j] or "").strip():
                    j += 1
                if j < len(self.lyrics.times):
                    next_line = self.lyrics.lines[j]
                    next_in = max(0.0, self.lyrics.times[j] - pos)
                preview_mode = True
                line, tr = "", ""
        else:
            # 还没有歌词时不显示歌名占位（旧版会闪成“歌名 · 歌手”空白行）
            if self._lyr_state == "loading":
                status_text = "歌词同步中…"
            elif self._lyr_state == "error":
                status_text = "歌词加载失败，稍后重试"
            else:
                status_text = "暂无歌词"
            preview_mode = True
            line, tr = "", ""
            next_line, next_in = "", None
        if not is_playing:
            disp, show_preview_text = -1, False
            cur_text = title_text
        elif preview_mode:
            disp = 10000 + int(idx) if idx >= 0 else 10000
            show_preview_text = bool(next_line and next_in is not None and next_in <= 1.0)
            cur_text = next_line if show_preview_text else ""
        elif line:
            disp, show_preview_text = idx, False
            cur_text = line
        else:
            disp, show_preview_text = -1, False
            cur_text = title_text
        if disp != self._lyr_idx:
            if self._lyr_idx != -2:
                self._lyr_prev = self._lyr_cur
            elif self._lyr_prev != " ":
                self._lyr_prev = ""
            self._lyr_idx, self._lyr_t = disp, now
            if preview_mode:
                target = self._lyric_width_for(next_line if show_preview_text else "", "")
                if not show_preview_text:
                    target = max(target, 360.0 if has_lyrics else 300.0)
            elif line:
                target = self._lyric_width_for(line, tr if self.lyric_translation else "")
            else:
                target = 300.0
            self._lyr_w_from = self._lyr_anim_w or self._lyr_w
            self._lyr_w_to = target
            self._lyr_w_t = now
        self._lyr_cur = cur_text
        cur_tr = tr if (line and self.lyric_translation) else ""
        if cur_tr != self._lyr_tr_cur:
            self._lyr_tr_prev = self._lyr_tr_cur
            self._lyr_tr_cur = cur_tr
            self._lyr_tr_t = now
        k_raw = clamp((now - self._lyr_t) / 0.42, 0.0, 1.0)
        k = self._ease_back(k_raw)
        kf = ease_out(k_raw)
        lyric_px = self.lyric_px if line else 13
        main_font = ui_font(lyric_px, W.Medium)
        p.setFont(main_font)
        fm, full, prefix = _text_metrics(cur_text, lyric_px)
        rise = 9.0 * lyric_px / 13.0
        show_tr = bool(cur_tr)
        tr_px = max(9, int(round(lyric_px * 0.68)))
        tr_font = ui_font(tr_px, W.Normal)
        tr_fm = ui_metrics(tr_px, W.Normal)
        top_off = (r.height() - fm.height() - tr_fm.height()) / 2.0 if show_tr else 0.0
        main_h = float(fm.height()) if show_tr else r.height()
        tr_y = r.y() + top_off + fm.height() - 4.0
        p.save()
        p.setClipRect(QtCore.QRectF(tx, r.y(), tw, r.height()))
        # 旧行：上移、淡出、轻微缩小
        if (k_raw < 1.0 and self._lyr_prev and self._lyr_prev != cur_text
                and not (preview_mode and not show_preview_text and has_lyrics)):
            p.save()
            cx0, cy0 = tx + tw / 2.0, r.center().y()
            p.translate(cx0, cy0 - rise * kf)
            p.scale(1.0 - 0.05 * kf, 1.0 - 0.05 * kf)
            p.translate(-cx0, -cy0)
            p.setFont(main_font)
            p.setPen(theme.text(a * (1.0 - kf) * 0.8))
            p.drawText(QtCore.QRectF(tx, r.y() + top_off, tw, main_h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
                       fm.elidedText(self._lyr_prev, Qt.TextElideMode.ElideRight, int(tw)))
            p.restore()
        if preview_mode:
            if show_preview_text and next_line:
                ink = clamp(1.0 - (next_in or 0.0), 0.0, 1.0)
                p.setFont(main_font)
                p.setPen(theme.text(a * (0.20 + 0.58 * ink)))
                p.drawText(QtCore.QRectF(tx, r.y() - rise * 0.35 * (1.0 - ink), tw, r.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
                           fm.elidedText(next_line, Qt.TextElideMode.ElideRight, int(tw)))
            else:
                cyv = r.center().y()
                if has_lyrics:
                    count_txt = f"间奏 · 下一句 {int(math.ceil(next_in or 0.0))}s" if next_line else "间奏"
                else:
                    count_txt = status_text or "暂无歌词"
                p.setFont(ui_font(10.5, W.Normal))
                cfm = QtGui.QFontMetrics(p.font())
                cw = float(cfm.horizontalAdvance(count_txt))
                total = 34.0 + 10.0 + cw
                left = tx + (tw - total) / 2.0
                for di in range(3):
                    ph = (now * 1.9 + di * 0.22) % 1.0
                    pulse = math.sin(math.pi * ph) ** 2
                    rad = 1.8 + 1.4 * pulse
                    col = QtGui.QColor(theme.accent)
                    col.setAlphaF(clamp(a * (0.45 + 0.55 * pulse), 0.0, 1.0))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(col)
                    p.drawEllipse(QtCore.QPointF(left + di * 12.0, cyv), rad, rad)
                p.setPen(theme.text(a * 0.58))
                p.drawText(QtCore.QRectF(left + 44.0, r.y(), cw + 8.0, r.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, count_txt)
            p.restore()
            return
        # 新行：弹性滑入 + 轻微放大
        sliding = bool(self._lyr_prev and self._lyr_prev != cur_text)
        if sliding:
            p.save()
            cx0, cy0 = tx + tw / 2.0, r.center().y()
            p.translate(cx0, cy0 + rise * (1.0 - k))
            sk = 0.97 + 0.03 * clamp(k, 0.0, 1.25)
            p.scale(sk, sk)
            p.translate(-cx0, -cy0)
        base_alpha = kf if sliding else 1.0
        if line and full <= tw:
            rr = QtCore.QRectF(tx, r.y() + top_off, tw, main_h)
            if self.lyric_karaoke and self.lyrics:
                cprog = None
                try:
                    t0 = self.lyrics.times[idx]
                    t1 = self.lyrics.times[idx + 1] if idx + 1 < len(self.lyrics.times) else t0 + 6.0
                    pfrac = clamp((pos - t0) / max(0.2, t1 - t0), 0.0, 1.0)
                    cp_fn = getattr(self.lyrics, "char_progress", None)
                    if cp_fn is not None:
                        cprog = cp_fn(idx, pos)
                except Exception:
                    pfrac = 0.0
                n = max(1, len(cur_text))
                if not cprog or len(cprog) != len(cur_text):
                    cprog = [clamp((pfrac - ci / n) * n, 0.0, 1.0) for ci in range(len(cur_text))]
                x0 = tx + (tw - full) / 2.0
                accent = QtGui.QColor(theme.accent)
                base = QtGui.QColor(theme.text(1.0))
                p.setFont(main_font)
                for ci, ch0 in enumerate(cur_text):
                    cw = prefix[ci + 1] - prefix[ci]
                    cp = cprog[ci]
                    col = QtGui.QColor(
                        int(base.red() + (accent.red() - base.red()) * cp),
                        int(base.green() + (accent.green() - base.green()) * cp),
                        int(base.blue() + (accent.blue() - base.blue()) * cp))
                    col.setAlphaF(clamp(a * base_alpha, 0.0, 1.0))
                    env = math.sin(math.pi * cp) if 0.0 < cp < 1.0 else 0.0
                    cxp = x0 + prefix[ci] + cw / 2.0
                    p.save()
                    p.translate(cxp, rr.center().y() - 1.6 * env)
                    sc = 1.0 + 0.028 * env
                    p.scale(sc, sc)
                    p.translate(-cxp, -rr.center().y())
                    if env > 0.04:
                        gc = QtGui.QColor(theme.accent)
                        gc.setAlphaF(clamp(0.20 * a * base_alpha * env, 0.0, 1.0))
                        p.setPen(gc)
                        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            p.drawText(QtCore.QRectF(x0 + prefix[ci] + ox, rr.y() + oy, cw + 2, rr.height()),
                                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, ch0)
                    p.setPen(col)
                    p.drawText(QtCore.QRectF(x0 + prefix[ci], rr.y(), cw + 2, rr.height()),
                               Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, ch0)
                    p.restore()
            else:
                p.setPen(theme.text(a * base_alpha))
                p.drawText(rr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter, cur_text)
        elif line:
            gap = 40
            period = (full + gap) / 34.0
            t_roll = now - self._lyr_t
            ph = t_roll % (period + 2.0)
            off = 0.0 if ph < 2.0 else (ph - 2.0) * 34.0
            p.setPen(theme.text(a * base_alpha))
            for kk in (0, 1):
                p.drawText(QtCore.QRectF(tx - off + kk * (full + gap), r.y() + top_off, full + 4, main_h),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, cur_text)
            if self.lyric_karaoke and self.lyrics:
                try:
                    t0 = self.lyrics.times[idx]
                    t1 = self.lyrics.times[idx + 1] if idx + 1 < len(self.lyrics.times) else t0 + 6.0
                    frac = clamp((pos - t0) / max(0.2, t1 - t0), 0.0, 1.0)
                    p.save()
                    p.setClipRect(QtCore.QRectF(tx, r.y() + top_off, tw * frac, main_h))
                    p.setPen(theme.accent)
                    for kk in (0, 1):
                        p.drawText(QtCore.QRectF(tx - off + kk * (full + gap), r.y() + top_off, full + 4, main_h),
                                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, cur_text)
                    p.restore()
                except Exception:
                    pass
        else:
            p.setPen(theme.text(a * base_alpha))
            p.drawText(QtCore.QRectF(tx, r.y(), tw, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(cur_text, Qt.TextElideMode.ElideRight, int(tw)))
        # 翻译行：延迟淡入 + 从下方擦除；旧翻译先轻轻上移淡出
        if show_tr:
            wt = clamp((now - self._lyr_tr_t) / 0.26, 0.0, 1.0)
            we = ease_out(wt)
            p.setFont(tr_font)
            if self._lyr_tr_prev and self._lyr_tr_prev != cur_tr and wt < 1.0:
                p.setPen(theme.text(a * 0.30 * base_alpha * (1.0 - we)))
                p.drawText(QtCore.QRectF(tx, tr_y - 3.0 * we, tw, tr_fm.height() + 2),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
                           tr_fm.elidedText(self._lyr_tr_prev, Qt.TextElideMode.ElideRight, int(tw)))
            p.save()
            reveal_h = max(1.0, we * (tr_fm.height() + 2.0))
            p.setClipRect(QtCore.QRectF(tx, tr_y + (tr_fm.height() + 2.0 - reveal_h), tw, reveal_h))
            p.setPen(theme.text(a * 0.58 * base_alpha * (0.55 + 0.45 * we)))
            p.drawText(QtCore.QRectF(tx, tr_y + 4.0 * (1.0 - we), tw, tr_fm.height() + 2),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
                       tr_fm.elidedText(cur_tr, Qt.TextElideMode.ElideRight, int(tw)))
            p.restore()
        if sliding:
            p.restore()
        p.restore()

    def _paint_activity(self, p, r, a):
        act = self.activity or {}
        cy = r.center().y()
        t = act.get("type")
        enter = ease_out((time.monotonic() - act.get("start", 0)) / 0.35)
        color = act.get("color")
        # 左侧图标圆
        d = 26
        cr = QtCore.QRectF(r.x() + 9, cy - d / 2, d, d)
        if color is not None:
            c = QtGui.QColor(color)
            c.setAlphaF(a)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(cr)
            p.setPen(QtGui.QColor(255, 255, 255, round(255 * a)))
        else:
            p.setPen(theme.text(a))
        img = act.get("icon")
        if isinstance(img, QtGui.QPixmap):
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
            k = 1.0 - math.exp(-dt * 15.0)
            self._act_val += (v_target - self._act_val) * k
            v = clamp(self._act_val, 0.0, 1.0)
            bw = r.right() - 52 - x
            pulse = clamp(1.0 - (now - self._act_change_t) / 0.55, 0.0, 1.0) if self._act_change_t else 0.0
            pulse = pulse * pulse * (3.0 - 2.0 * pulse)
            th = 6.0 + 0.8 * pulse
            track = QtCore.QRectF(x, cy - th / 2.0, bw, th)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.track())
            p.drawRoundedRect(track, th / 2.0, th / 2.0)
            fill_w = max(4.0, bw * v * enter)
            # 填充条用主题强调色做柔和渐变 + 头部微光，变化时带回弹式光晕。
            fill = theme.text(a)
            acc = theme.accent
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
