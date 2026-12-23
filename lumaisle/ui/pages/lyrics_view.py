"""展开态多行歌词视图：YRC/增强 LRC 逐词推进、上下行预览、滚轮回看。

进入本页时在灵动岛展开面板内展示；停止滚轮后 3 秒自动回到当前播放行。
"""
import math
import time

from PySide6 import QtCore, QtGui, QtWidgets

from .base import Page
from .. import theme as th
from ..theme import G, W, ui_font


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class LyricsPage(Page):
    key = "lyrics"
    glyph = G.MUSIC
    title = "歌词"
    height = 292
    defer_show_ms = 0

    def __init__(self, ctx):
        super().__init__(ctx)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._scroll = 0.0
        self._manual = 0.0
        self._manual_until = 0.0
        self._idx = -1
        self._pos = 0.0
        self._key = None
        self._key_t = -10.0
        self._state = "idle"
        self._lyrics = None
        self._media = {}
        th.theme.changed.connect(self.update)

    def on_show(self):
        self._timer.start()
        self._sync()
        self._key = None
        self._sync()

    def on_hide(self):
        self._timer.stop()

    def _compact(self):
        isl = getattr(self.ctx, "island", None)
        return getattr(isl, "compact", None)

    def _tick(self):
        self._sync()
        self.update()

    def _sync(self):
        c = self._compact()
        now = time.monotonic()
        if c is None:
            self._state, self._lyrics, self._idx = "idle", None, -1
            return
        self._media = c.media or {}
        self._state = getattr(c, "_lyr_state", "idle")
        self._lyrics = c.lyrics
        key = (self._media.get("title"), self._media.get("artist"))
        if key != self._key:
            self._key = key
            self._key_t = now
            self._scroll = 0.0
            self._manual = 0.0
            self._manual_until = 0.0
        pos = c.media_pos() + c.lyric_offset_ms / 1000.0
        self._pos = pos
        if self._lyrics is not None:
            idx, _line, _tr = self._lyrics.at(pos)
            self._idx = idx
        else:
            self._idx = -1
        if now > self._manual_until and self._manual:
            self._manual *= 0.84
            if abs(self._manual) < 0.015:
                self._manual = 0.0
        target = max(0.0, float(self._idx) + self._manual) if self._idx >= 0 else 0.0
        if self._lyrics is not None:
            target = min(target, max(0.0, float(len(self._lyrics.lines) - 1)))
        self._scroll += (target - self._scroll) * 0.18

    def wheelEvent(self, e):
        if self._lyrics is None or not self._lyrics.lines:
            super().wheelEvent(e)
            return
        dy = e.angleDelta().y() / 120.0
        if dy:
            self._manual = _clamp(self._manual - dy * 0.8, -12.0, 12.0)
            self._manual_until = time.monotonic() + 3.0
            e.accept()
            self.update()
            return
        super().wheelEvent(e)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.preferred_height())
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(th.theme.card(1.2))
        p.drawRoundedRect(QtCore.QRectF(0, 0, w, h), 16, 16)
        media = self._media or {}
        title = media.get("title") or ""
        artist = media.get("artist") or ""
        c = self._compact()
        cover = getattr(c, "cover", None) if c is not None else None
        # header
        cover_rect = QtCore.QRectF(16, 14, 44, 44)
        p.save()
        clip = QtGui.QPainterPath()
        clip.addRoundedRect(cover_rect, 12, 12)
        p.setClipPath(clip)
        if cover is not None and not cover.isNull():
            p.drawPixmap(cover_rect.toRect(), cover)
        else:
            p.fillRect(cover_rect, th.theme.accent)
            p.setPen(th.theme.on_color())
            p.setFont(ui_font(20))
            p.drawText(cover_rect, QtCore.Qt.AlignmentFlag.AlignCenter, G.MUSIC)
        p.restore()
        p.setPen(th.theme.text())
        p.setFont(ui_font(15, W.DemiBold))
        p.drawText(QtCore.QRectF(72, 12, w - 160, 24),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   title or "LumaIsle 歌词")
        p.setPen(th.theme.text2())
        p.setFont(ui_font(11.5))
        p.drawText(QtCore.QRectF(72, 35, w - 160, 20),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   artist or ("桌面歌词 · 多行视图" if not title else ""))
        # mode badge
        if self._lyrics is not None:
            if getattr(self._lyrics, "words", None) is not None:
                badge = "YRC 逐词"
            else:
                badge = "逐行歌词"
        elif self._state == "loading":
            badge = "同步中"
        else:
            badge = "暂无歌词"
        bfm = QtGui.QFontMetrics(ui_font(10.5, W.Medium))
        bw = bfm.horizontalAdvance(badge) + 18
        br = QtCore.QRectF(w - bw - 16, 20, bw, 24)
        ac = QtGui.QColor(th.theme.accent)
        ac.setAlphaF(0.16)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(ac)
        p.drawRoundedRect(br, 12, 12)
        p.setPen(QtGui.QColor(th.theme.accent))
        p.setFont(ui_font(10.5, W.Medium))
        p.drawText(br, QtCore.Qt.AlignmentFlag.AlignCenter, badge)
        # divider
        dv = QtGui.QColor(th.theme.text())
        dv.setAlphaF(0.08)
        p.fillRect(QtCore.QRectF(12, 68, w - 24, 1), dv)
        # lyrics viewport
        lr = QtCore.QRectF(14, 76, w - 28, h - 90)
        p.save()
        p.setClipRect(lr)
        now = time.monotonic()
        fade = _clamp((now - self._key_t) / 0.38, 0.0, 1.0)
        fade = 1.0 - (1.0 - fade) ** 3
        lyrics = self._lyrics
        if lyrics is None or not lyrics.lines:
            msg = "正在同步逐词歌词…" if self._state == "loading" else (
                "暂无歌词" if title else "播放音乐后，这里会显示多行歌词与翻译")
            p.setPen(th.theme.text2())
            p.setFont(ui_font(13.5))
            p.drawText(lr, QtCore.Qt.AlignmentFlag.AlignCenter, msg)
            p.restore()
            p.end()
            return
        line_h = 54.0
        cy0 = lr.center().y()
        first = max(0, int(math.floor(self._scroll)) - 4)
        last = min(len(lyrics.lines) - 1, int(math.ceil(self._scroll)) + 4)
        for i in range(first, last + 1):
            cy = cy0 + (i - self._scroll) * line_h
            if cy < lr.top() - 20 or cy > lr.bottom() + 30:
                continue
            dist = abs(i - self._scroll)
            alpha = _clamp(1.0 - dist * 0.26, 0.16, 1.0) * fade
            text = lyrics.lines[i]
            tr = lyrics.trans[i] if i < len(lyrics.trans) else ""
            current = (i == self._idx)
            if current:
                font = ui_font(19.5, W.DemiBold)
                color = QtGui.QColor(th.theme.accent)
                tfont = ui_font(12.5, W.Normal)
            else:
                font = ui_font(14 if dist < 1.5 else 12.5, W.Normal)
                color = QtGui.QColor(th.theme.text2() if dist < 1.5 else th.theme.text3())
                tfont = ui_font(10.5, W.Normal)
            color.setAlphaF(_clamp(alpha, 0.0, 1.0))
            p.setFont(font)
            fm = QtGui.QFontMetrics(font)
            if current:
                cp = None
                cp_fn = getattr(lyrics, "char_progress", None)
                if cp_fn is not None:
                    cp = cp_fn(i, self._pos)
                if cp and len(cp) == len(text) and len(text) > 0:
                    full = float(fm.horizontalAdvance(text))
                    prefix = [0.0]
                    for ch in text:
                        prefix.append(prefix[-1] + fm.horizontalAdvance(ch))
                    x0 = lr.center().x() - full / 2.0
                    base = QtGui.QColor(th.theme.text(1.0))
                    acc = QtGui.QColor(th.theme.accent)
                    for ci, ch in enumerate(text):
                        ccol = QtGui.QColor(
                            int(base.red() + (acc.red() - base.red()) * cp[ci]),
                            int(base.green() + (acc.green() - base.green()) * cp[ci]),
                            int(base.blue() + (acc.blue() - base.blue()) * cp[ci]))
                        ccol.setAlphaF(_clamp(alpha, 0.0, 1.0))
                        p.setPen(ccol)
                        p.drawText(QtCore.QRectF(x0 + prefix[ci], cy - 20, prefix[ci + 1] - prefix[ci] + 2, 28),
                                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, ch)
                else:
                    p.setPen(color)
                    p.drawText(QtCore.QRectF(lr.x(), cy - 20, lr.width(), 28),
                               QtCore.Qt.AlignmentFlag.AlignCenter, text)
            else:
                p.setPen(color)
                p.drawText(QtCore.QRectF(lr.x(), cy - 18, lr.width(), 24),
                           QtCore.Qt.AlignmentFlag.AlignCenter,
                           fm.elidedText(text, QtCore.Qt.TextElideMode.ElideRight, int(lr.width() - 12)))
            if tr:
                tcol = QtGui.QColor(th.theme.accent if current else th.theme.text3())
                tcol.setAlphaF(_clamp(alpha * (0.72 if current else 0.62), 0.0, 1.0))
                p.setPen(tcol)
                p.setFont(tfont)
                tfm = QtGui.QFontMetrics(tfont)
                p.drawText(QtCore.QRectF(lr.x(), cy + 6, lr.width(), 20),
                           QtCore.Qt.AlignmentFlag.AlignCenter,
                           tfm.elidedText(tr, QtCore.Qt.TextElideMode.ElideRight, int(lr.width() - 20)))
        p.restore()
        # manual scroll hint
        if time.monotonic() < self._manual_until or abs(self._manual) > 0.05:
            hint = "滚轮回看中 · 约 3 秒后自动跟随当前歌词"
            p.setPen(th.theme.text3())
            p.setFont(ui_font(10))
            p.drawText(QtCore.QRectF(16, h - 24, w - 32, 18),
                       QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, hint)
        p.end()
