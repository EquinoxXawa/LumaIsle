# -*- coding: utf-8 -*-
"""展开态多行歌词视图：YRC/增强 LRC 逐词推进、柔和光晕与渐隐排版。"""
import math
import time

from PySide6 import QtCore, QtGui, QtWidgets

from .base import Page
from .. import theme as th
from ..theme import G, W, ui_font


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _fit_font(text: str, px: float, weight, max_w: float):
    font = ui_font(px, weight)
    fm = QtGui.QFontMetrics(font)
    if max_w > 20 and fm.horizontalAdvance(text) > max_w:
        px = max(12.5, px * max_w / fm.horizontalAdvance(text))
        font = ui_font(px, weight)
    return font


class LyricsPage(Page):
    key = "lyrics"
    glyph = G.MUSIC
    title = "歌词"
    height = 300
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

    def _scrim_color(self):
        base = QtGui.QColor("#0a0e20")
        try:
            tint = QtGui.QColor(th.theme.tint())
            if tint.lightness() > 145:
                base = QtGui.QColor("#f4f6ff")
        except Exception:  # noqa: BLE001
            pass
        base.setAlpha(80 if base.lightness() < 100 else 130)
        return base

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.preferred_height())
        # 整个页面只铺一层很淡的渐变遮罩，不再额外套一层卡片
        scrim = QtGui.QGradient if False else QtGui.QLinearGradient(0, 0, 0, h)
        c1 = self._scrim_color()
        c2 = QtGui.QColor(c1)
        c2.setAlpha(max(0, c1.alpha() - 34))
        scrim.setColorAt(0.0, c1)
        scrim.setColorAt(1.0, c2)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QBrush(scrim))
        p.drawRoundedRect(QtCore.QRectF(0, 0, w, h), 18, 18)

        media = self._media or {}
        title = media.get("title") or ""
        artist = media.get("artist") or ""
        c = self._compact()
        cover = getattr(c, "cover", None) if c is not None else None
        accent = QtGui.QColor(th.theme.accent)
        text = QtGui.QColor(th.theme.text())

        # ---------------- 紧凑头部 ----------------
        cover_rect = QtCore.QRectF(16, 12, 36, 36)
        p.save()
        clip = QtGui.QPainterPath()
        clip.addRoundedRect(cover_rect, 10, 10)
        p.setClipPath(clip)
        if cover is not None and not cover.isNull():
            p.drawPixmap(cover_rect.toRect(), cover)
        else:
            p.fillRect(cover_rect, accent)
            p.setPen(text)
            p.setFont(ui_font(16))
            p.drawText(cover_rect, QtCore.Qt.AlignmentFlag.AlignCenter, G.MUSIC)
        p.restore()
        title_font = ui_font(13.5, W.DemiBold)
        t_fm = QtGui.QFontMetrics(title_font)
        p.setPen(text)
        p.setFont(title_font)
        p.drawText(QtCore.QRectF(60, 7, w - 144, 21),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   t_fm.elidedText(title or "LumaIsle 歌词", QtCore.Qt.TextElideMode.ElideRight, int(w - 148)))
        sub = artist or ("桌面歌词 · 多行视图" if not title else "")
        p.setPen(th.theme.text2())
        p.setFont(ui_font(10.5))
        p.drawText(QtCore.QRectF(60, 28, w - 144, 18),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, sub[:60])
        # 右上角极轻的模式文字
        if self._lyrics is not None:
            badge = "YRC 逐词" if getattr(self._lyrics, "words", None) is not None else "逐行"
        elif self._state == "loading":
            badge = "同步中"
        else:
            badge = "暂无"
        p.setPen(QtGui.QColor(accent.red(), accent.green(), accent.blue(), 175))
        p.setFont(ui_font(9.5, W.Medium))
        p.drawText(QtCore.QRectF(w - 92, 12, 76, 22),
                   QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, badge)

        # ---------------- 歌词区域 ----------------
        lr = QtCore.QRectF(18, 56, w - 36, h - 68)
        p.save()
        p.setClipRect(lr)
        lyrics = self._lyrics
        if lyrics is None or not lyrics.lines:
            msg = "正在同步逐词歌词…" if self._state == "loading" else (
                "暂无歌词" if title else "播放音乐后，这里会显示多行歌词与翻译")
            p.setPen(QtGui.QColor(accent.red(), accent.green(), accent.blue(), 150))
            p.setFont(ui_font(24))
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
        fade = _clamp((now - self._key_t) / 0.30, 0.0, 1.0)
        fade = 1.0 - (1.0 - fade) ** 3
        line_h = 42.0
        cy0 = lr.center().y()
        first = max(0, int(math.floor(self._scroll)) - 5)
        last = min(len(lyrics.lines) - 1, int(math.ceil(self._scroll)) + 5)
        accent_rgb = (accent.red(), accent.green(), accent.blue())
        base_rgb = (242, 246, 255)
        for i in range(first, last + 1):
            cy = cy0 + (i - self._scroll) * line_h
            if cy < lr.top() - 24 or cy > lr.bottom() + 28:
                continue
            dist = abs(i - self._scroll)
            edge = _clamp((cy - lr.top()) / 30.0, 0.0, 1.0) * _clamp((lr.bottom() - cy) / 30.0, 0.0, 1.0)
            alpha = _clamp((1.0 - dist * 0.24) * edge * fade, 0.0, 1.0)
            line = lyrics.lines[i]
            tr = lyrics.trans[i] if i < len(lyrics.trans) else ""
            current = (i == self._idx)
            if current:
                font = _fit_font(line, 18.5, W.DemiBold, lr.width() - 28)
                fm = QtGui.QFontMetrics(font)
                ty = cy - 7.0
                if tr:
                    ty -= 4.0
                p.setFont(font)
                if tr:
                    tr_font = _fit_font(tr, 11.5, W.Normal, lr.width() - 28)
                    tfm = QtGui.QFontMetrics(tr_font)
                    tr_y = ty + fm.height() + 1
                else:
                    tr_font = tfm = None
                    tr_y = 0
                # 当前行左侧的小竖条 + 柔和主题色底光
                p.fillRect(QtCore.QRectF(4, ty - 1, 2.5, fm.height() + 2),
                           QtGui.QColor(*accent_rgb, 210))
                cp = None
                cp_fn = getattr(lyrics, "char_progress", None)
                if cp_fn is not None:
                    cp = cp_fn(i, self._pos)
                if cp and len(cp) == len(line) and line:
                    full = float(fm.horizontalAdvance(line))
                    prefix = [0.0]
                    for ch in line:
                        prefix.append(prefix[-1] + fm.horizontalAdvance(ch))
                    x0 = lr.center().x() - full / 2.0
                    for ci, ch in enumerate(line):
                        k = _clamp(cp[ci], 0.0, 1.0)
                        col = QtGui.QColor(
                            int(base_rgb[0] + (accent_rgb[0] - base_rgb[0]) * k),
                            int(base_rgb[1] + (accent_rgb[1] - base_rgb[1]) * k),
                            int(base_rgb[2] + (accent_rgb[2] - base_rgb[2]) * k))
                        col.setAlphaF(_clamp(alpha, 0.0, 1.0))
                        p.setPen(col)
                        p.drawText(QtCore.QRectF(x0 + prefix[ci], ty, prefix[ci + 1] - prefix[ci] + 2, fm.height()),
                                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, ch)
                else:
                    p.setPen(QtGui.QColor(*accent_rgb, int(255 * alpha)))
                    p.drawText(QtCore.QRectF(lr.x(), ty, lr.width(), fm.height()),
                               QtCore.Qt.AlignmentFlag.AlignCenter, line)
                if tr_font is not None and tr:
                    p.setPen(QtGui.QColor(*accent_rgb, int(190 * alpha)))
                    p.setFont(tr_font)
                    p.drawText(QtCore.QRectF(lr.x(), tr_y, lr.width(), tfm.height()),
                               QtCore.Qt.AlignmentFlag.AlignCenter, tr)
                continue
            font = ui_font(13.2 if dist < 1.5 else 11.8, W.Normal)
            fm = QtGui.QFontMetrics(font)
            y = cy - fm.height() / 2.0
            col = QtGui.QColor(230 if dist < 1.5 else 190, 236 if dist < 1.5 else 200, 250 if dist < 1.5 else 224,
                               int(255 * alpha * (0.86 if dist < 1.5 else 1.0)))
            p.setPen(col)
            p.setFont(font)
            p.drawText(QtCore.QRectF(lr.x() + 8, y, lr.width() - 16, fm.height()),
                       QtCore.Qt.AlignmentFlag.AlignCenter,
                       fm.elidedText(line, QtCore.Qt.TextElideMode.ElideRight, int(lr.width() - 28)))
            if tr:
                tf = ui_font(9.8, W.Normal)
                tfm = QtGui.QFontMetrics(tf)
                p.setPen(QtGui.QColor(220, 226, 244, int(160 * alpha)))
                p.setFont(tf)
                p.drawText(QtCore.QRectF(lr.x() + 8, y + fm.height() - 2, lr.width() - 16, tfm.height()),
                           QtCore.Qt.AlignmentFlag.AlignCenter,
                           tfm.elidedText(tr, QtCore.Qt.TextElideMode.ElideRight, int(lr.width() - 30)))
        p.restore()
        if time.monotonic() < self._manual_until or abs(self._manual) > 0.05:
            hint = "滚轮回看中 · 约 3 秒后自动跟随当前歌词"
            p.setPen(th.theme.text3())
            p.setFont(ui_font(9.5))
            p.drawText(QtCore.QRectF(16, h - 22, w - 32, 16),
                       QtCore.AlignmentFlag.AlignRight | QtCore.AlignmentFlag.AlignVCenter
                       if False else QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, hint)
        p.end()
