# -*- coding: utf-8 -*-
"""展开态多行歌词视图：YRC/增强 LRC 逐词推进、柔和光晕与渐隐排版。"""
import time

from PySide6 import QtCore, QtGui

from ...core.config import cfg
from .base import Page
from ..widgets import PillButton
from .. import theme as th
from .. import lyric_flow as flow
from ..aurora import interlude
from ..anim import Motion, clamp, ease_out, smooth
from ..theme import G, W, ui_font, ui_metrics


Qt = QtCore.Qt
Rect = QtCore.QRectF


def _clock(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    return f"{minutes}:{seconds:02}"


class LyricsPage(Page):
    key = "lyrics"
    glyph = G.MUSIC
    title = "歌词"
    height = 338
    defer_show_ms = 0

    def __init__(self, ctx):
        super().__init__(ctx)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self.refresh)
        self._scroll = 0.0
        self._manual = None
        self.resume = PillButton("回到当前", height=26, parent=self, primary=True)
        self.resume.clicked.connect(self._resume)
        self.resume.setFixedWidth(88)
        self.resume.hide()
        self.retry = PillButton("立即重试", height=28, parent=self, primary=True)
        self.retry.setFixedWidth(96)
        self.retry.hide()
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("歌词，方向键回看，Home 恢复跟随，支持跳转时按回车播放选中行")
        self.setMouseTracking(True)
        self._hover = self._pressed = None
        self._pointer = None
        self._rows = {}
        self._changed_at = -1.
        self._from = self._target = 0.
        self._span = .26
        self._playhead = 0.
        self._idx = -1
        self._pos = 0.0
        self._key = None
        self._key_t = -10.0
        self._state = "idle"
        self._lyrics = None
        self._media = {}
        th.theme.changed.connect(self.update)

    def on_show(self):
        super().on_show()
        # 同一首歌在收起或切页后保留回看锚点；仅曲目变化时重置。
        self.refresh()

    def on_hide(self):
        super().on_hide()
        self._timer.stop()
        self._hover = self._pressed = self._pointer = None
        self.unsetCursor()

    def _compact(self):
        isl = getattr(self.ctx, "island", None)
        return getattr(isl, "compact", None)

    def refresh(self):
        # 空态依赖媒体、封面和歌词事件唤醒，不以 30 Hz 重画静态占位符。
        if not self.active:
            return
        self._sync()
        moving_line = time.monotonic()-self._changed_at < self._span+.05
        interval = Motion.FRAME_MS if moving_line else 33
        if self._manual is not None and not moving_line:
            interval = 500  # 阅读时只更新顶部秒数，不持续重绘歌词
        elif Motion.reduced:
            interval = 140
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)
        moving = bool(self._lyrics and self._lyrics.lines) and (
            self._media.get("playing") or time.monotonic() - self._key_t < 0.32
            or abs(self._scroll - (max(0, self._idx) if self._manual is None else self._manual)) > 0.01)
        if moving and not self._timer.isActive():
            self._timer.start()
        elif not moving:
            self._timer.stop()
        self.update()

    def _sync(self):
        c = self._compact()
        now = time.monotonic()
        if c is None:
            self._state, self._lyrics, self._idx = "idle", None, -1
            self._manual = None
            self.resume.hide()
            self.retry.hide()
            return
        self._media = c.media or {}
        self._state = getattr(c, "_lyr_state", "idle")
        arrived = c.lyrics is not None and c.lyrics is not self._lyrics
        self._lyrics = c.lyrics
        self.retry.setVisible(self._state == "error" and bool(self._media.get("title")))
        key = (self._media.get("title"), self._media.get("artist"), self._media.get("album"),
               self._media.get("app_id"), self._media.get("song_id"))
        changed = key != self._key
        if changed:
            self._key = key
            self._rows.clear()
            self._hover = self._pressed = self._pointer = None
            self.unsetCursor()
            self._key_t = now
            self._scroll = 0.0
            self._manual = None
            self.resume.hide()
        self._playhead = c.media_pos()
        pos = self._playhead + c.lyric_offset_ms / 1000.0
        self._pos = pos
        if self._lyrics is not None:
            idx, _line, _tr = self._lyrics.at(pos)
            self._idx = idx
        else:
            self._idx = -1
        if not self._lyrics or not self._lyrics.lines:
            self._idx = -1
            self._manual = None
            self.resume.hide()
        if self._manual is not None:
            self._manual = min(self._manual, len(self._lyrics.lines)-1)
        if not self._seekable() and self._hover is not None:
            self._hover = self._pressed = self._pointer = None
            self.unsetCursor()
        target = self._manual if self._manual is not None else max(0, self._idx)
        # 播放中途恢复时直接在当前句淡入，不从第一句高速滚过几十行。
        if arrived:
            self._key_t = now
        if arrived or changed or Motion.reduced or abs(target-self._scroll) > 4:
            self._from = self._target = self._scroll = target
            self._changed_at = -1.
        elif target != self._target:
            self._from, self._target = self._scroll, target
            self._changed_at = now
            self._span = .18 if self._manual is not None else flow.transition(self._lyrics, self._idx)
        if self._changed_at >= 0:
            self._scroll = self._from+(target-self._from)*ease_out((now-self._changed_at)/self._span)
        if self._pointer is not None:
            self._update_hover()

    def _seekable(self):
        return bool(self._lyrics and self._media.get("can_seek") and (self._media.get("duration") or 0) > 0)

    def _hit(self, point):
        if self._seekable():
            return next((i for i, rect in self._rows.items() if rect.contains(point)), None)

    def _seek(self, i):
        if (not self._seekable() or i is None or not 0 <= i < len(self._lyrics.lines)
                or not self._lyrics.lines[i]):
            return
        offset = self._compact().lyric_offset_ms/1000.
        self.ctx.media.seek(clamp(self._lyrics.times[i]-offset, 0., self._media["duration"]))
        self._resume()  # 等播放器回报真实位置，不在界面伪造跳转成功。

    def mouseMoveEvent(self, e):
        self._pointer = e.position()
        self._update_hover()

    def _update_hover(self):
        hit = self._hit(self._pointer) if self._pointer is not None else None
        if hit != self._hover:
            self._hover = hit
            if hit is None:
                self.unsetCursor()
            else:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.update()

    def leaveEvent(self, e):
        self._hover = self._pointer = None
        self.unsetCursor()
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = self._hit(e.position())
            if self._pressed is not None:
                self.update()
                return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        i, self._pressed = self._pressed, None
        if e.button() == Qt.MouseButton.LeftButton and i is not None:
            if self._hit(e.position()) == i:
                self._seek(i)
            self.update()
            return
        super().mouseReleaseEvent(e)

    def resizeEvent(self, event):
        self.resume.move(self.width()-self.resume.width()-12, 12)
        self.retry.move((self.width() - self.retry.width()) // 2, self.preferred_height() // 2 + 54)

    def _resume(self):
        self._manual = None
        self.resume.hide()
        self.refresh()

    def _read(self, delta):
        if not self._lyrics or not self._lyrics.lines:
            return
        anchor = self._scroll if self._manual is None else self._manual
        self._manual = clamp(anchor + delta, 0, len(self._lyrics.lines)-1)
        self.resume.show()
        self.refresh()

    def keyPressEvent(self, event):
        keys = QtCore.Qt.Key
        if event.key() in (keys.Key_Up, keys.Key_Down):
            self._read(1 if event.key() == keys.Key_Down else -1)
        elif event.key() in (keys.Key_Return, keys.Key_Enter) and self._manual is not None and self._seekable():
            self._seek(round(self._manual))
        elif event.key() == keys.Key_Home:
            self._resume()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, e):
        dy = e.pixelDelta().y() / 49 if e.pixelDelta().y() else e.angleDelta().y() / 120
        if dy and self._lyrics and self._lyrics.lines:
            self._read(-dy)
            e.accept()
        else:
            super().wheelEvent(e)

    def focus_point(self):
        return QtCore.QPointF(self.width()/2, (self.preferred_height()+56)/2)

    def _header(self, p, c, w, ink, title):
        artist = self._media.get("artist") or self._media.get("app_name") or "多行歌词与翻译"
        cover = getattr(c, "cover", None)
        rect = Rect(18, 13, 38, 38)
        if isinstance(cover, QtGui.QPixmap) and not cover.isNull():
            p.drawPixmap(rect.toRect(), cover)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(flow.alpha(ink, .13))
            p.drawRoundedRect(rect, 10, 10)
            p.setPen(ink)
            p.setFont(th.icon_font(18))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, G.MUSIC)
        for label, size, weight, y, col in ((title or "光屿歌词", 14, W.DemiBold, 12, th.theme.text()),
                                             (artist, 11, W.Normal, 32, th.theme.text2())):
            p.setFont(ui_font(size, weight))
            p.setPen(col)
            p.drawText(Rect(68, y, w-186, 19), Qt.AlignmentFlag.AlignVCenter,
                       ui_metrics(size, weight).elidedText(label, Qt.TextElideMode.ElideRight, int(w-186)))
        if self._manual is None:
            duration = float(self._media.get('duration') or 0)
            if self._lyrics:
                label = "逐词同步" if self._lyrics.words else "逐行同步"
                if c.lyric_translation and not any(self._lyrics.trans):
                    label = "补取译文中" if self._lyrics.retry_translation else "当前源暂无译文"
            else:
                label = {"error":"自动重试中", "loading":"正在同步"}.get(self._state, "")
            p.setPen(ink)
            p.setFont(ui_font(11, W.Medium))
            right = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
            p.drawText(Rect(w-114, 12, 96, 19), right, label)
            if duration:
                p.setPen(th.theme.text2())
                p.setFont(ui_font(11, W.Normal, num=True))
                p.drawText(Rect(w-116, 32, 98, 19), right, f"{_clock(self._playhead)}  /  {_clock(duration)}")
        p.fillRect(Rect(18, 62, w-36, 1), th.theme.stroke())
        duration = self._media.get('duration') or 0
        if duration:
            head = 18+(w-36)*clamp(self._playhead/duration, 0, 1)
            p.fillRect(Rect(18, 62, head-18, 1), flow.alpha(ink, .82))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            p.drawEllipse(QtCore.QPointF(head, 62.5), 2.4, 2.4)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing | QtGui.QPainter.RenderHint.TextAntialiasing |
                         QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        w, h = float(self.width()), float(self.preferred_height())
        c = self._compact()
        fx = getattr(c, "fx", None)
        light = getattr(c, "light", None) if not fx or fx.on("art") else None
        accent = light.ink() if isinstance(light, flow.CoverLight) else th.theme.accent_text()
        tone = light.color() if isinstance(light, flow.CoverLight) else accent
        frame = QtGui.QPainterPath()
        frame.addRoundedRect(Rect(0, 0, w, h), 19, 19)
        p.setClipPath(frame)
        p.fillPath(frame, flow.alpha(th.theme.tint(), .38))
        flow.pool(p, QtCore.QPointF(40, 6), w*.56, tone, .18 if th.theme.dark else .12)
        flow.pool(p, QtCore.QPointF(w*.86, h), w*.54, th.theme.accent, .09)
        title = self._media.get("title") or ""
        self._header(p, c, w, accent, title)
        lr = Rect(14, 68, w-28, h-80)
        p.save()
        p.setClipRect(lr, Qt.ClipOperation.IntersectClip)
        lyrics = self._lyrics
        self._rows.clear()
        if lyrics is None or not lyrics.lines:
            msg = "正在同步歌词…" if self._state == "loading" else (
                "暂无歌词" if title else "播放音乐后，这里会显示多行歌词与翻译")
            if title and c and c.media.get('kind','music')!='music':
                msg = '此媒体不自动匹配歌词，可在播放台调整类型'
            elif title and not cfg.get('media.online',True):
                msg = '仅本地模式 · 在音乐页绑定歌词或开启在线匹配'
            elif self._state == "error":
                msg = "暂时无法获取歌词，播放不受影响"
            p.setPen(QtGui.QColor(accent.red(), accent.green(), accent.blue(), 150))
            p.setFont(th.icon_font(24))
            p.drawText(QtCore.QRectF(lr.x(), lr.center().y() - 44, lr.width(), 36),
                       QtCore.Qt.AlignmentFlag.AlignCenter, G.MUSIC)
            p.setPen(th.theme.text2())
            p.setFont(ui_font(12.5))
            p.drawText(QtCore.QRectF(lr.x(), lr.center().y() - 4, lr.width(), 28),
                       QtCore.Qt.AlignmentFlag.AlignCenter, msg)
            p.restore()
            p.end()
            return

        now = time.monotonic()
        transfer = getattr(self.island, "_reveal_effect", None)
        shared = getattr(transfer, "lyric_focus", None) is not None
        fade = 1. if Motion.reduced or shared else ease_out((now-self._key_t)/.24)
        reading = self._manual is not None
        current = round(self._manual) if reading else self._idx
        center = self.focus_point().y()
        span = self._span
        first = max(0, int(self._scroll)-3)
        last = min(len(lyrics.lines), int(self._scroll)+5)
        for i in range(first, last):
            # 越远的行稍晚起步；每行从自己的纵向位置靠近同一个阅读焦点。
            scroll = self._scroll
            if not Motion.reduced and self._changed_at >= 0 and not reading:
                lag = min(.036, abs(i-current)*.013)
                scroll = self._from+(self._target-self._from)*ease_out((now-self._changed_at-lag)/span)
            d = i-scroll
            cy = center+d*47+12*clamp(d, -1, 1)
            edge = smooth((cy-lr.top())/38)*smooth((lr.bottom()-cy)/38)
            if edge < .01:
                continue
            focus = smooth(1-abs(d))
            opacity = fade*edge*(.66+.34*focus)
            line = lyrics.lines[i]
            tr = lyrics.trans[i] if c.lyric_translation else ""
            hit = Rect(lr.x()+2, cy-22, lr.width()-4, 44)
            if line and edge > .35:
                self._rows[i] = hit.intersected(lr)
            if i == self._hover and self._seekable():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(flow.alpha(accent, .13 if i == self._pressed else .065))
                p.drawRoundedRect(hit, 12, 12)
            px = 21 if w >= 460 else 18
            if i == self._hover and self._seekable() and w >= 440 and flow.width(line, px) < w-158:
                p.setPen(accent)
                p.setFont(ui_font(11, W.Medium, num=True))
                p.drawText(hit.adjusted(10, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter,
                           "▷  "+_clock(lyrics.times[i]))
            # 用连续缩放让当前行与上下文交换层级，不在滚动中跳字号。
            scale = (14/px)+(1-14/px)*focus
            p.save()
            p.translate(w/2, cy)
            p.scale(scale, scale)
            bw = (lr.width()-24)/scale
            swap = tr and cfg.get('hub.swap')
            sub_px = min(17, cfg.get('hub.translation_px') or 14)
            main = Rect(-bw/2, -16+(11 if swap else -11 if tr else 0), bw, 32)
            if not line:
                if i == current:
                    j = next((n for n in range(i+1, len(lyrics.lines)) if lyrics.lines[n]), None)
                    left = lyrics.times[j]-self._pos if j is not None and not reading else None
                    span = lyrics.times[j]-lyrics.times[i] if j is not None else 0.
                    interlude(p, main, accent, left, span, '间奏' if j is not None else '尾奏', opacity,
                              not Motion.reduced and not reading and bool(self._media.get('playing'))
                              and (not fx or fx.on('music')))
            elif i == current:
                flow.draw_line(p, main, lyrics, i, self._pos, px, accent, karaoke=c.lyric_karaoke,
                               opacity=opacity, reading=reading, animate=not fx or fx.on("music"))
            else:
                p.setFont(ui_font(px, W.DemiBold))
                p.setPen(th.theme.text(opacity))
                label = ui_metrics(px, W.DemiBold).elidedText(line, Qt.TextElideMode.ElideRight, int(bw))
                p.drawText(main, Qt.AlignmentFlag.AlignCenter, label)
            if tr:
                p.setFont(ui_font(sub_px))
                p.setPen(th.theme.text(opacity*(.82-.04*focus)))
                p.drawText(Rect(-bw/2, -28 if swap else 5, bw, 23), Qt.AlignmentFlag.AlignCenter,
                           ui_metrics(sub_px).elidedText(tr, Qt.TextElideMode.ElideRight, int(bw)))
            p.restore()
        p.restore()
        p.end()
