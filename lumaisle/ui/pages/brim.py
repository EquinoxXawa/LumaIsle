# -*- coding: utf-8 -*-
"""BrimDeck 风格的剪贴板 / 通知 / 天气页面（PySide6 逐项移植自 Apache-2.0 BrimDeck 布局）。"""
from __future__ import annotations

import datetime as dt
import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import expand
from ..theme import G, W, icon_font, theme, ui_font
from ..widgets import paint_glass
from .base import Page

BG0 = QtGui.QColor("#0A0B0E")
BG1 = QtGui.QColor("#12151B")
BG2 = QtGui.QColor("#191D25")
FG = QtGui.QColor("#F2F4F8")
FG2 = QtGui.QColor("#8E96A3")
ACCENT = QtGui.QColor("#5CC8FF")
GREEN = QtGui.QColor("#3DDC84")
YELLOW = QtGui.QColor("#FFD60A")
RED = QtGui.QColor("#FF5A5F")


def _rr(p, r, rad, color):
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(r, rad, rad)


def _elide(fm, text, width):
    return fm.elidedText(str(text or ""), QtCore.Qt.TextElideMode.ElideRight, max(0, int(width)))


class _BrimBase(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self._panel = QtCore.QRectF()
        self.setMouseTracking(True)

    def _begin(self):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(4, 4, -4, -4)
        self._panel = r
        return p


class BrimClipboardPage(_BrimBase):
    key, glyph, title, height = "clip", G.CLIP, "剪贴板", 360

    def __init__(self, ctx):
        super().__init__(ctx)
        self._tab = 0
        self._tabs = [("剪贴板", G.CLIP), ("文件暂存", G.COPY), ("中转箱", G.TRANSLATE)]
        self._clip_rects = []
        self._file_rects = []
        ctx.clipboard.changed.connect(self._changed)
        ctx.stash.changed.connect(self.update)
        self._dirty = True

    def _changed(self):
        self._dirty = True
        if self.active:
            self.update()

    def refresh(self):
        self._dirty = False
        self.update()

    def on_show(self):
        super().on_show()
        self.refresh()

    def _files(self):
        files = list(getattr(self.ctx.stash, "files", []) or [])
        notes = list(getattr(self.ctx.stash, "notes", []) or [])
        out = []
        for x in files + notes:
            nm = x.get("name") if isinstance(x, dict) else getattr(x, "name", str(x))
            sz = x.get("size", 0) if isinstance(x, dict) else 0
            out.append((str(nm or "文件"), int(sz or 0)))
        try:
            for x in list(getattr(self.ctx.downloads, "history", []) or [])[:4]:
                out.append((str(x.get("name") or "下载"), int(x.get("size") or 0)))
        except Exception:
            pass
        return out[:7]

    def paintEvent(self, e):
        p = self._begin()
        w, h = self.width(), self.preferred_height()
        x0, y0 = self._panel.left() + 16, self._panel.top() + 13
        # 顶部：三个切换标签
        tx = x0
        for i, (name, glyph) in enumerate(self._tabs):
            label = f"{glyph}  {name}"
            fm = QtGui.QFontMetrics(ui_font(10.5, W.DemiBold))
            tw = fm.horizontalAdvance(label) + 26
            rr = QtCore.QRectF(tx, y0, tw, 26)
            if i == self._tab:
                _rr(p, rr, 13, QtGui.QColor("#242A35"))
            p.setFont(ui_font(10.5, W.DemiBold))
            p.setPen(FG if i == self._tab else FG2)
            p.drawText(rr, QtCore.Qt.AlignmentFlag.AlignCenter, label)
            tx += tw + 8
        p.setPen(FG2)
        p.setFont(ui_font(9.5))
        p.drawText(QtCore.QRectF(w - 170, y0, 150, 26),
                   QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   f"共 {len(self.ctx.clipboard.items())} 条 · 点击即复制")
        # 左右分栏
        top = y0 + 38
        bottom = self._panel.bottom() - 12
        lw = (w - 48) * 0.48
        lx, rx = x0, x0 + lw + 18
        rw = w - rx - x0
        # 左：剪贴板历史
        p.setFont(ui_font(11, W.DemiBold))
        p.setPen(FG)
        p.drawText(QtCore.QRectF(lx, top, lw, 18), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, "剪贴板")
        items = list(self.ctx.clipboard.items() or [])
        self._clip_rects = []
        yy = top + 24
        max_rows = max(1, int((bottom - yy) // 30))
        for item in items[:max_rows]:
            rr = QtCore.QRectF(lx, yy, lw, 28)
            self._clip_rects.append((rr, item))
            _rr(p, rr, 7, QtGui.QColor("#141820"))
            col = {"text": ACCENT, "image": GREEN}.get(item.get("kind"), YELLOW)
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QtCore.QPointF(rr.left() + 12, rr.center().y()), 3.5, 3.5)
            txt = " ".join(str(item.get("text") or "").split()) if item.get("kind") == "text" else (
                "图片" if item.get("kind") == "image" else str(item.get("kind") or "内容"))
            p.setFont(ui_font(10))
            p.setPen(FG)
            fm = QtGui.QFontMetrics(p.font())
            p.drawText(QtCore.QRectF(rr.left() + 22, rr.top(), rr.width() - 86, rr.height()),
                       QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, _elide(fm, txt, rr.width() - 90))
            p.setFont(ui_font(9, num=True))
            p.setPen(FG2)
            p.drawText(QtCore.QRectF(rr.right() - 58, rr.top(), 48, rr.height()),
                       QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignRight,
                       time.strftime("%H:%M", time.localtime(item.get("time", 0))))
            yy += 32
        if not items:
            p.setPen(FG2)
            p.setFont(ui_font(10.5))
            p.drawText(QtCore.QRectF(lx, top + 30, lw, 80), QtCore.Qt.AlignmentFlag.AlignCenter, "剪贴板暂无记录")
        # 右：文件传输 / 暂存
        p.setFont(ui_font(11, W.DemiBold))
        p.setPen(FG)
        p.drawText(QtCore.QRectF(rx, top, rw, 18), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, "文件传输")
        files = self._files()
        self._file_rects = []
        yy = top + 24
        for nm, sz in files[:max_rows]:
            rr = QtCore.QRectF(rx, yy, rw, 36)
            self._file_rects.append((rr, nm))
            _rr(p, rr, 8, QtGui.QColor("#141820"))
            p.setFont(icon_font(16))
            p.setPen(ACCENT)
            p.drawText(QtCore.QRectF(rr.left() + 8, rr.top(), 24, rr.height()), QtCore.Qt.AlignmentFlag.AlignCenter, G.COPY)
            p.setFont(ui_font(10.5, W.Medium))
            p.setPen(FG)
            fm = QtGui.QFontMetrics(p.font())
            p.drawText(QtCore.QRectF(rr.left() + 36, rr.top() + 3, rr.width() - 48, 16),
                       QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, _elide(fm, nm, rr.width() - 50))
            p.setFont(ui_font(8.5, num=True))
            p.setPen(FG2)
            p.drawText(QtCore.QRectF(rr.left() + 36, rr.top() + 18, rr.width() - 48, 14),
                       QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
                       (time.strftime("%Y-%m-%d", time.localtime(item_time)) if False else f"{sz / 1024:.0f} KB" if sz else "已暂存"))
            yy += 40
        if not files:
            p.setPen(FG2)
            p.setFont(ui_font(10.5))
            p.drawText(QtCore.QRectF(rx, top + 30, rw, 80), QtCore.Qt.AlignmentFlag.AlignCenter, "暂无文件")
        p.end()

    def mousePressEvent(self, e):
        pos = e.position()
        x0, y0 = self._panel.left() + 16, self._panel.top() + 13
        tx = x0
        for i, (name, glyph) in enumerate(self._tabs):
            label = f"{glyph}  {name}"
            tw = QtGui.QFontMetrics(ui_font(10.5, W.DemiBold)).horizontalAdvance(label) + 26
            if QtCore.QRectF(tx, y0, tw, 26).contains(pos):
                self._tab = i
                self.update()
                return
            tx += tw + 8
        for rr, item in self._clip_rects:
            if rr.contains(pos):
                try:
                    self.ctx.clipboard.copy(item.get("id"))
                except Exception:
                    pass
                self.update()
                return
        super().mousePressEvent(e)


class BrimMessagesPage(_BrimBase):
    key, glyph, title, height = "msg", G.MESSAGE, "消息", 350
    _tabs = ["全部", "应用", "邮件", "QQ / 微信"]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._tab = 0
        self._rows = []
        self._rows_rects = []
        self._dl = []

    def _c(self, kind):
        return {"qq": ACCENT, "wechat": GREEN, "mail": YELLOW}.get(kind, QtGui.QColor("#B58CFF"))

    def refresh(self):
        self.update()

    def set_downloads(self, active, recent):
        lines = []
        for d in list(active or [])[:2]:
            lines.append(("↓", d.get("name", ""), f"{d.get('speed', 0) / 1024 / 1024:.1f} MB/s"))
        for d in list(recent or [])[:2]:
            lines.append(("✓", d.get("name", ""), time.strftime("%H:%M", time.localtime(d.get("time", 0)))))
        self._dl = lines
        if self.active:
            self.update()

    def on_show(self):
        super().on_show()
        self.refresh()

    def _history(self):
        hist = list(getattr(self.ctx.notify, "history", []) or [])
        if self._tab == 1:
            hist = [x for x in hist if x.get("kind") in ("qq", "wechat")]
        elif self._tab == 2:
            hist = [x for x in hist if x.get("kind") == "mail"]
        elif self._tab == 3:
            hist = [x for x in hist if x.get("kind") in ("qq", "wechat")]
        return hist

    def paintEvent(self, e):
        p = self._begin()
        w, h = self.width(), self.preferred_height()
        x0, y0 = self._panel.left() + 16, self._panel.top() + 13
        rx = self._panel.right() - 16
        fg, fg2, fg3 = theme.text(0.95), theme.text2(0.92), theme.text3(0.95)
        # 顶部标签
        tx = x0
        for i, name in enumerate(self._tabs):
            label = name
            tw = QtGui.QFontMetrics(ui_font(10.5, W.DemiBold)).horizontalAdvance(label) + 24
            rr = QtCore.QRectF(tx, y0, tw, 26)
            if i == self._tab:
                paint_glass(p, rr, 13, alpha=1.0, selected=True)
            p.setFont(ui_font(10.5, W.DemiBold))
            p.setPen(theme.pill_text(1.0) if i == self._tab else fg2)
            p.drawText(rr, QtCore.Qt.AlignmentFlag.AlignCenter, label)
            tx += tw + 6
        # 居中的时间
        p.setPen(fg3)
        p.setFont(ui_font(10, num=True))
        p.drawText(QtCore.QRectF(w / 2 - 40, y0, 80, 26), QtCore.Qt.AlignmentFlag.AlignCenter, time.strftime("%H:%M"))
        p.setFont(icon_font(15))
        p.setPen(fg2)
        p.drawText(QtCore.QRectF(rx - 28, y0, 28, 26), QtCore.Qt.AlignmentFlag.AlignCenter, G.SEARCH)
        p.drawText(QtCore.QRectF(rx - 62, y0, 28, 26), QtCore.Qt.AlignmentFlag.AlignCenter, G.GEAR)
        # 分栏
        top = y0 + 38
        lw = (w - 48) * 0.52
        lx = x0
        rxx = lx + lw + 16
        rw = w - rxx - x0
        hist = self._history()
        latest = hist[0] if hist else None
        bottom = self._panel.bottom() - 10
        # 一整块玻璃内容面板，中间只用柔和渐变分隔，不再放两个实心黑盒子
        body = QtCore.QRectF(x0 - 4, top - 4, rx - x0 + 8, bottom - top + 4)
        paint_glass(p, body, 18, alpha=1.0, accent=theme.accent)
        sep = QtGui.QLinearGradient(rxx - 8, top, rxx - 8, bottom)
        sep.setColorAt(0.0, QtGui.QColor(255, 255, 255, 0))
        sep.setColorAt(0.5, QtGui.QColor(255, 255, 255, 46 if theme.dark else 110))
        sep.setColorAt(1.0, QtGui.QColor(255, 255, 255, 0))
        p.setPen(QtGui.QPen(QtGui.QBrush(sep), 1.0))
        p.drawLine(QtCore.QPointF(rxx - 8, top + 6), QtCore.QPointF(rxx - 8, bottom - 6))
        p.setFont(ui_font(10.5, W.DemiBold))
        p.setPen(fg2)
        p.drawText(QtCore.QRectF(lx + 16, top + 10, lw - 32, 20), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, "最新消息")
        p.setPen(fg3)
        p.setFont(ui_font(9.5))
        p.drawText(QtCore.QRectF(lx + 16, top + 30, lw - 32, 18), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   "Windows · 系统通知" if not latest else str(latest.get("name") or "系统"))
        if latest:
            col = self._c(latest.get("kind"))
            _rr(p, QtCore.QRectF(lx + 16, top + 56, 38, 38), 11, col)
            p.setFont(icon_font(18))
            p.setPen(QtGui.QColor("#FFFFFF"))
            p.drawText(QtCore.QRectF(lx + 16, top + 56, 38, 38), QtCore.Qt.AlignmentFlag.AlignCenter,
                       {"qq": G.CHAT, "wechat": G.MESSAGE, "mail": G.MAIL}.get(latest.get("kind"), G.BELL))
            p.setFont(ui_font(9))
            p.setPen(fg3)
            p.drawText(QtCore.QRectF(lx + 64, top + 54, lw - 80, 18), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                       str(latest.get("name") or "通知"))
            p.setFont(ui_font(14, W.DemiBold))
            p.setPen(fg)
            fm = QtGui.QFontMetrics(p.font())
            p.drawText(QtCore.QRectF(lx + 64, top + 72, lw - 80, 24), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                       _elide(fm, latest.get("sender") or latest.get("title") or "新消息", lw - 84))
            body = latest.get("text") or latest.get("body") or "打开应用查看完整内容"
            p.setFont(ui_font(10.5))
            p.setPen(fg2)
            p.drawText(QtCore.QRectF(lx + 16, top + 112, lw - 32, 58),
                       int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.TextFlag.TextWordWrap), str(body)[:160])
            # 操作按钮
            p.setFont(ui_font(10.5, W.DemiBold))
            btn = QtCore.QRectF(lx + 16, self._panel.bottom() - 42, 94, 26)
            paint_glass(p, btn, 13, accent=theme.accent, selected=True)
            p.setPen(theme.on_fg(0.98))
            p.drawText(btn, QtCore.Qt.AlignmentFlag.AlignCenter, "打开应用")
            btn2 = QtCore.QRectF(btn.right() + 8, btn.top(), 78, 26)
            paint_glass(p, btn2, 13)
            p.setPen(fg2)
            p.drawText(btn2, QtCore.Qt.AlignmentFlag.AlignCenter, "全部已读")
        else:
            p.setPen(fg3)
            p.setFont(ui_font(10.5))
            p.drawText(QtCore.QRectF(lx, top + 60, lw, 80), QtCore.Qt.AlignmentFlag.AlignCenter, "未读消息会出现在这里")
        # 右侧通知列表
        p.setFont(ui_font(10.5, W.DemiBold))
        p.setPen(fg)
        p.drawText(QtCore.QRectF(rxx, top, rw, 20), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   f"通知  {len(hist)} 条")
        yy = top + 28
        self._rows_rects = []
        max_rows = max(1, int((self._panel.bottom() - yy - 10) // 34))
        for n, row in enumerate(hist[:max_rows]):
            rr = QtCore.QRectF(rxx, yy, rw, 30)
            self._rows_rects.append(rr)
            if n == 0:
                paint_glass(p, rr, 10, alpha=0.95, accent=self._c(row.get("kind")), hover=0.3)
            col = self._c(row.get("kind"))
            _rr(p, QtCore.QRectF(rr.left(), rr.top() + 4, 22, 22), 7, col)
            p.setFont(icon_font(10))
            p.setPen(QtGui.QColor("#FFFFFF"))
            p.drawText(QtCore.QRectF(rr.left(), rr.top() + 4, 22, 22), QtCore.Qt.AlignmentFlag.AlignCenter,
                       {"qq": G.CHAT, "wechat": G.MESSAGE, "mail": G.MAIL}.get(row.get("kind"), G.BELL))
            p.setFont(ui_font(10, W.Medium))
            p.setPen(fg)
            title = str(row.get("sender") or row.get("name") or "通知")
            fm = QtGui.QFontMetrics(p.font())
            p.drawText(QtCore.QRectF(rr.left() + 30, rr.top() + 2, rw - 100, 14),
                       QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, _elide(fm, title, rw - 104))
            p.setFont(ui_font(9))
            p.setPen(fg2)
            p.drawText(QtCore.QRectF(rr.left() + 30, rr.top() + 15, rw - 100, 13),
                       QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
                       _elide(QtGui.QFontMetrics(p.font()), row.get("text") or row.get("name") or "新消息", rw - 104))
            p.setFont(ui_font(8.5, num=True))
            p.setPen(fg3)
            p.drawText(QtCore.QRectF(rr.right() - 58, rr.top() + 2, 54, 14),
                       QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                       time.strftime("%H:%M", time.localtime(row.get("time", 0))))
            yy += 34
        p.end()

    def mousePressEvent(self, e):
        pos = e.position()
        x0, y0 = self._panel.left() + 16, self._panel.top() + 13
        tx = x0
        for i, name in enumerate(self._tabs):
            label = name
            tw = QtGui.QFontMetrics(ui_font(10.5, W.DemiBold)).horizontalAdvance(label) + 24
            if QtCore.QRectF(tx, y0, tw, 26).contains(pos):
                self._tab = i
                self.update()
                return
            tx += tw + 6
        # 打开应用 / 全部已读
        if self._panel.bottom() - 46 <= pos.y() <= self._panel.bottom() - 12:
            hist = self._history()
            kind = (hist[0].get("kind") if hist else None) or "qq"
            if pos.x() < self._panel.left() + 130:
                try:
                    self.ctx.notify.open(kind)
                    if self.island:
                        self.island.collapse()
                except Exception:
                    pass
            else:
                for k in list(self.ctx.notify.counts):
                    self.ctx.notify.clear(k)
                self.update()
            return
        super().mousePressEvent(e)


class BrimWeatherPage(_BrimBase):
    key, glyph, title, height = "weather", G.CLOUD, "天气", 340

    def __init__(self, ctx):
        super().__init__(ctx)
        self.sel = 0
        self.data = []
        ctx.weather.cities_updated.connect(self.set_cities)
        ctx.weather.city_added.connect(lambda *_: self.update())

    def set_data(self, d):
        if isinstance(d, list):
            self.set_cities(d)

    def set_cities(self, data):
        self.data = list(data or [])
        self.sel = min(self.sel, max(0, len(self.data) - 1))
        if self.active:
            self.update()

    def select(self, i):
        if self.data:
            self.sel = i % len(self.data)
            self.update()

    def on_show(self):
        super().on_show()
        self.set_cities(getattr(self.ctx.weather, "data", self.data))
        try:
            self.ctx.weather.refresh()
        except Exception:
            pass

    def _glyph(self, icon):
        from ...services.weather import weather_glyph
        return weather_glyph(icon)

    def paintEvent(self, e):
        p = self._begin()
        w, h = self.width(), self.preferred_height()
        x0, y0 = self._panel.left() + 16, self._panel.top() + 12
        if not self.data:
            p.setPen(FG2)
            p.setFont(ui_font(12))
            p.drawText(self._panel, QtCore.Qt.AlignmentFlag.AlignCenter, "正在获取天气…")
            p.end()
            return
        d = self.data[self.sel]
        # 顶部：城市 + 更新时间 + 刷新
        p.setFont(ui_font(11, W.DemiBold))
        p.setPen(FG)
        city = f"{d.get('name', '--')}  {d.get('area', '')}".strip()
        p.drawText(QtCore.QRectF(x0, y0, 260, 22), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, "⌖ " + city)
        p.setFont(ui_font(9, num=True))
        p.setPen(FG2)
        tz = d.get("tz_offset", 0)
        upd = dt.datetime.now().strftime("%H:%M")
        p.drawText(QtCore.QRectF(w / 2 - 120, y0, 240, 22), QtCore.Qt.AlignmentFlag.AlignCenter, f"更新 {upd}")
        p.setFont(icon_font(14))
        p.setPen(FG2)
        p.drawText(QtCore.QRectF(self._panel.right() - 44, y0, 26, 22), QtCore.Qt.AlignmentFlag.AlignCenter, G.REFRESH)
        # 分栏
        top = y0 + 34
        lw = (w - 48) * 0.42
        lx = x0
        rx = lx + lw + 18
        rw = w - rx - x0
        # 左：当前天气
        temp = d.get("temp")
        p.setFont(ui_font(46, W.DemiBold, num=True))
        p.setPen(FG)
        p.drawText(QtCore.QRectF(lx, top, 130, 54), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   "--°" if temp is None else f"{round(float(temp))}°")
        g, fam = self._glyph(d.get("icon"))
        f = QtGui.QFont()
        f.setFamilies([fam, "Segoe Fluent Icons", "Segoe UI Symbol"])
        f.setPixelSize(26)
        p.setFont(f)
        p.setPen(FG)
        p.drawText(QtCore.QRectF(lx + 126, top + 8, 42, 38), QtCore.Qt.AlignmentFlag.AlignCenter, g)
        p.setFont(ui_font(11.5, W.DemiBold))
        p.drawText(QtCore.QRectF(lx + 170, top + 8, lw - 172, 20), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, str(d.get("desc") or ""))
        lo, hi = d.get("temp_min"), d.get("temp_max")
        if lo is not None and hi is not None:
            p.setFont(ui_font(9.5, num=True))
            p.setPen(FG2)
            p.drawText(QtCore.QRectF(lx + 170, top + 28, lw - 172, 18), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                       f"{round(float(lo))}° / {round(float(hi))}°")
        # 降水提示
        lines = []
        if d.get("precip_text"):
            lines.append(str(d.get("precip_text")))
        elif d.get("precip_prob") is not None:
            lines.append(f"降水概率 {round(float(d.get('precip_prob', 0)) * 100)}%")
        if d.get("air"):
            lines.append(f"空气质量 {d.get('air')}")
        p.setFont(ui_font(9.5))
        p.setPen(FG2)
        p.drawText(QtCore.QRectF(lx, top + 62, lw, 34),
                   int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.TextFlag.TextWordWrap),
                   "  ·  ".join(lines) if lines else "暂无降水提醒")
        # 左侧事实
        facts = []
        if d.get("feels_like") is not None:
            facts.append(("体感", f"{round(float(d['feels_like']))}°"))
        if d.get("humidity") is not None:
            facts.append(("湿度", f"{d['humidity']}%"))
        if d.get("wind") is not None:
            facts.append(("风力", f"{d['wind']} m/s"))
        if d.get("air"):
            facts.append(("空气", str(d['air'])))
        fy = top + 104
        fx = lx
        for nm, val in facts[:4]:
            p.setFont(ui_font(8.5))
            p.setPen(FG2)
            p.drawText(QtCore.QRectF(fx, fy, lw / 4 - 4, 13), QtCore.Qt.AlignmentFlag.AlignLeft, nm)
            p.setFont(ui_font(10, W.DemiBold, num=True))
            p.setPen(FG)
            p.drawText(QtCore.QRectF(fx, fy + 14, lw / 4 - 4, 16), QtCore.Qt.AlignmentFlag.AlignLeft, val)
            fx += lw / 4
        # 左下：逐小时小条
        hourly = list(d.get("hourly") or [])[:6]
        if hourly:
            hy = self._panel.bottom() - 76
            colw = lw / len(hourly)
            for i, it in enumerate(hourly):
                hx = lx + i * colw
                p.setFont(ui_font(8.5, num=True))
                p.setPen(FG2)
                p.drawText(QtCore.QRectF(hx, hy, colw, 14), QtCore.Qt.AlignmentFlag.AlignCenter, str(it.get("time", ""))[-5:])
                gg, ff = self._glyph(it.get("icon"))
                f2 = QtGui.QFont(); f2.setFamilies([ff, "Segoe Fluent Icons", "Segoe UI Symbol"]); f2.setPixelSize(15)
                p.setFont(f2); p.setPen(FG)
                p.drawText(QtCore.QRectF(hx, hy + 15, colw, 20), QtCore.Qt.AlignmentFlag.AlignCenter, gg)
                p.setFont(ui_font(8.5, W.Medium, num=True)); p.setPen(FG)
                p.drawText(QtCore.QRectF(hx, hy + 36, colw, 14), QtCore.Qt.AlignmentFlag.AlignCenter,
                           "--°" if it.get("temp") is None else f"{round(float(it['temp']))}°")
        # 右：逐小时曲线卡
        rr = QtCore.QRectF(rx, top, rw, self._panel.bottom() - top - 12)
        _rr(p, rr, 16, BG1)
        p.setFont(ui_font(10.5, W.DemiBold)); p.setPen(FG)
        p.drawText(QtCore.QRectF(rr.left() + 14, rr.top() + 9, 80, 20), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, "Today")
        p.setFont(ui_font(10)); p.setPen(FG2)
        p.drawText(QtCore.Qt.AlignmentFlag.AlignRight if False else QtCore.QRectF(rr.right() - 180, rr.top() + 9, 166, 20),
                   QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, "逐小时 · Hourly  Daily  Details")
        hours = list(d.get("hourly") or [])[:8]
        if hours:
            temps = [float(x.get("temp") or 0) for x in hours]
            lo_t, hi_t = min(temps) - 2, max(temps) + 2
            gx = rr.left() + 18
            gw = rr.width() - 36
            gy1 = rr.top() + 40
            gh = 58
            cw = gw / max(1, len(hours))
            # 降水柱
            for i, it in enumerate(hours):
                pop = float(it.get("pop") or 0)
                bh = gh * min(1.0, max(0.0, pop))
                bx = gx + i * cw + cw * 0.28
                _rr(p, QtCore.QRectF(bx, gy1 + gh - bh, cw * 0.44, bh), 2, QtGui.QColor("#1E63D6"))
                p.setFont(ui_font(7.5, num=True)); p.setPen(FG2)
                p.drawText(QtCore.QRectF(gx + i * cw, gy1 + gh + 2, cw, 12), QtCore.Qt.AlignmentFlag.AlignCenter,
                           f"{round(pop * 100)}%" if pop > 0.01 else "")
                p.setPen(FG2); p.setFont(ui_font(8, num=True))
                p.drawText(QtCore.QRectF(gx + i * cw, gy1 + gh + 14, cw, 12), QtCore.Qt.AlignmentFlag.AlignCenter, str(it.get("time", ""))[-5:])
            # 温度线
            ty0 = rr.top() + 104
            ty1 = rr.top() + 130
            span = max(1.0, hi_t - lo_t)
            path = QtGui.QPainterPath()
            pts = []
            for i, t in enumerate(temps):
                x = gx + i * cw + cw / 2
                y = ty0 + (hi_t - t) / span * (ty1 - ty0)
                pts.append((x, y))
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            p.setPen(QtGui.QPen(ACCENT, 1.5))
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setFont(ui_font(8, W.Medium, num=True)); p.setPen(FG)
            for (x, y), t in zip(pts, temps):
                p.drawText(QtCore.QRectF(x - 16, y - 16, 32, 13), QtCore.Qt.AlignmentFlag.AlignCenter, f"{round(t)}°")
            p.setPen(FG2); p.setFont(ui_font(8))
            p.drawText(QtCore.QRectF(rr.left() + 14, rr.bottom() - 22, rw - 28, 16),
                       QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                       "☁ 数据来自本地天气服务 · 点击左侧切换城市")
        else:
            p.setFont(ui_font(10.5)); p.setPen(FG2)
            p.drawText(rr, QtCore.Qt.AlignmentFlag.AlignCenter, "暂无逐小时数据")
        p.end()

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.MouseButton.LeftButton and self.data:
            if e.position().x() < self.width() * 0.42:
                self.select(self.sel + 1)
                return
        super().mousePressEvent(e)
