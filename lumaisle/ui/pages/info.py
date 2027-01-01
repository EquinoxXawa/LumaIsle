# -*- coding: utf-8 -*-
"""股票（腾讯财经公开行情）与天气（Open-Meteo / OpenWeather）。"""
from __future__ import annotations

import datetime as dt

from PySide6 import QtCore, QtGui, QtWidgets

from ..theme import G, W, icon_font, theme, ui_font
from ..widgets import (Card, IconButton, Label, LineEdit, ScrollArea, Segmented,
                       Sparkline, Themed, hbox, painter, vbox)
from .base import Page
from ...core.config import cfg

Qt = QtCore.Qt
MARKETS = [("a", "A股"), ("hk", "港股"), ("us", "美股")]


def _pct_color(pct):
    if pct is None or abs(pct) < 1e-9:
        return theme.text2()
    return theme.up() if pct > 0 else theme.down()


class StockList(QtWidgets.QWidget, Themed):
    picked = QtCore.Signal(dict)
    menu_requested = QtCore.Signal(dict)
    ROW = 36

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []
        self.sel = None
        self.hover = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hook_theme()

    def set_rows(self, rows):
        self.rows = rows
        self.setFixedHeight(len(rows) * self.ROW if rows else 180)
        self.update()

    def mouseMoveEvent(self, e):
        i = int(e.position().y() // self.ROW)
        if i != self.hover:
            self.hover = i
            self.update()

    def leaveEvent(self, e):
        self.hover = -1
        self.update()

    def mouseReleaseEvent(self, e):
        i = int(e.position().y() // self.ROW)
        if e.button() == Qt.MouseButton.RightButton:
            if 0 <= i < len(self.rows):
                self.menu_requested.emit(self.rows[i])
            return
        if 0 <= i < len(self.rows):
            self.sel = self.rows[i].get("code")
            self.picked.emit(self.rows[i])
            self.update()

    def paintEvent(self, e):
        p = painter(self)
        if not self.rows:
            p.setPen(theme.accent_text())
            p.setFont(icon_font(24))
            p.drawText(self.rect().translated(0, -24), Qt.AlignmentFlag.AlignCenter, G.STOCK)
            p.setFont(ui_font(13))
            p.setPen(theme.text2())
            p.drawText(self.rect().translated(0, 13), Qt.AlignmentFlag.AlignCenter, "暂无自选，点 + 搜索名称或代码")
            return
        w = self.width()
        for i, s in enumerate(self.rows):
            y = i * self.ROW
            r = QtCore.QRectF(0, y + 1, w, self.ROW - 2)
            if i == self.hover or s.get("code") == self.sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(theme.hover() if i == self.hover else theme.card(0.8))
                p.drawRoundedRect(r, 12, 12)
            p.setFont(ui_font(13, W.Medium))
            p.setPen(theme.text())
            name = s.get("name") or s.get("code") or ""
            span = max(30, min(136, w-201))
            p.drawText(QtCore.QRectF(8, y, span, self.ROW), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, span))
            p.setFont(ui_font(10.5, num=True))
            p.setPen(theme.text3())
            if w > 470:
                p.drawText(QtCore.QRectF(150, y, 108, self.ROW), Qt.AlignmentFlag.AlignVCenter, s.get("code", ""))
            price, pct = s.get("price"), s.get("pct")
            p.setFont(ui_font(13.5, W.DemiBold, num=True))
            p.setPen(theme.text())
            p.drawText(QtCore.QRectF(w - 191, y, 91, self.ROW), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       "--" if price is None else (f"{price:.3f}" if price < 10 else f"{price:.2f}"))
            # 涨跌幅胶囊
            pr = QtCore.QRectF(w - 88, y + 7, 78, self.ROW - 14)
            col = _pct_color(pct)
            bg = QtGui.QColor(col)
            bg.setAlpha(46)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(pr, pr.height() / 2, pr.height() / 2)
            p.setPen(col)
            p.setFont(ui_font(12.5, W.DemiBold, num=True))
            p.drawText(pr, Qt.AlignmentFlag.AlignCenter, "--" if pct is None else f"{pct:+.2f}%")


class StocksPage(Page):
    key, glyph, title, height = "stock", G.STOCK, "股票", 330

    def __init__(self, ctx):
        super().__init__(ctx)
        self.data: dict = {}
        self.market = "a"
        self._query = 0
        self.seg = Segmented([n for _, n in MARKETS])
        self.seg.setFixedWidth(180)
        self.seg.changed.connect(self._market)
        self.status = Label("", 11.5, level=3, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.add_btn = IconButton(G.ADD, 28, 12, "添加自选（代码 / 名称 / 拼音）")
        self.add_btn.clicked.connect(self._start_add)
        self.add_edit = LineEdit("代码 / 名称 / 拼音，回车搜索")
        self.add_edit.setMaximumWidth(220)
        self.add_edit.setFixedHeight(30)
        self.add_edit.hide()
        self.add_edit.focus_wanted.connect(self.want_focus)
        self.add_edit.returnPressed.connect(self._do_search)
        self.add_edit.installEventFilter(self)
        # 分时卡片
        self.detail = Card(radius=16)
        self.d_name = Label("", 13, W.DemiBold)
        self.d_price = Label("", 13, W.DemiBold, num=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.spark = Sparkline()
        self.spark.setFixedHeight(56)
        self.detail.setLayout(vbox(hbox(self.d_name, self.d_price), self.spark, spacing=2, margins=(12, 8, 12, 8)))
        self.detail.hide()
        self.list = StockList()
        self.list.picked.connect(self._pick)
        self.list.menu_requested.connect(self._row_menu)
        sc = ScrollArea()
        lay = QtWidgets.QVBoxLayout(sc.inner)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.addWidget(self.list)
        lay.addStretch(1)
        self.err = Label("", 12, level=2, align=Qt.AlignmentFlag.AlignCenter)
        self.err.hide()
        self.setLayout(vbox(hbox(self.seg, None, self.add_edit, self.status, self.add_btn, spacing=6),
                            self.detail, self.err, (sc, 1), spacing=8))

    def _market(self, i):
        self.market = MARKETS[i][0]
        self.detail.hide()
        self.list.sel = None
        self._render()

    def _pick(self, s):
        self.d_name.setText(s.get("name") or s.get("code"))
        pct = s.get("pct")
        self.d_price.setText(f"{s.get('price') or '--'}   {pct:+.2f}%" if pct is not None else "--")
        self.d_price.set_color(_pct_color(pct))
        self.detail.show()
        code = s.get("code")
        prev = s.get("prev_close")
        self.ctx.stocks.minute(code, lambda pts, prev=prev: self._minute(code, pts, prev))

    # ---------- 添加 / 删除自选 ----------
    def _start_add(self):
        self.seg.setHidden(self.width() < 450)
        self.add_btn.hide()
        self.status.hide()
        self.add_edit.clear()
        self.add_edit.show()
        self.want_focus()
        self.add_edit.setFocus()

    def on_hide(self):
        if not self.add_edit.isHidden():
            self._end_add()
        super().on_hide()

    def _end_add(self):
        self._query += 1
        self.add_edit.hide()
        self.add_btn.show()
        self._render()
        self.seg.show()
        self.status.show()
        if self.island is not None:
            self.island.release_focus()

    def _do_search(self):
        q = self.add_edit.text().strip()
        if not q:
            self._end_add()
            return
        self.status.setText("正在搜索…")
        self.status.show()
        self._query += 1
        ticket = self._query
        def found(items):
            if self.active and ticket == self._query and q == self.add_edit.text().strip():
                self._results(items)
        self.ctx.stocks.search(q, found)

    def _results(self, items):
        from .system import styled_menu
        self._end_add()
        m = styled_menu(self)
        if not items:
            m.addAction("没有找到匹配的股票").setEnabled(False)
        for it in items[:10]:
            a = m.addAction(f"{it['name']}    {it['code']}")
            a.triggered.connect(lambda _=False, c=it["code"]: self._add(c))
        if self.island:
            self.island.locks.add("menu")
            m.aboutToHide.connect(lambda: self.island.locks.discard("menu"))
        m.aboutToHide.connect(m.deleteLater)
        m.popup(QtGui.QCursor.pos())

    def _add(self, code):
        from ...services.stocks import market_of
        self.ctx.stocks.add(code)
        i = [k for k, _ in MARKETS].index(market_of(code))
        self.seg.set_index(i)
        self._market(i)

    def _row_menu(self, row):
        from .system import styled_menu
        m = styled_menu(self)
        m.addAction(f"从自选删除 {row.get('name') or row.get('code')}").triggered.connect(
            lambda: self.ctx.stocks.remove(row.get("code", "")))
        if self.island:
            self.island.locks.add("menu")
            m.aboutToHide.connect(lambda: self.island.locks.discard("menu"))
        m.aboutToHide.connect(m.deleteLater)
        m.popup(QtGui.QCursor.pos())

    def eventFilter(self, obj, ev):
        if obj is self.add_edit and ev.type() == QtCore.QEvent.Type.KeyPress and ev.key() == Qt.Key.Key_Escape:
            self._end_add()
            return True
        if obj is self.add_edit and ev.type() == QtCore.QEvent.Type.FocusOut and not self.add_edit.text().strip():
            self._end_add()
        return False

    def _minute(self, code, pts, prev):
        if self.list.sel != code:
            return
        col = _pct_color((pts[-1] - prev) if pts and prev else 0)
        self.spark.color = col
        self.spark.set_values(pts, baseline=prev)

    def set_data(self, d: dict):
        self.data = d
        if self.active:
            self._render()

    def _render(self):
        d = self.data or {}
        rows = (d.get("markets") or {}).get(self.market) or []
        st = (d.get("status") or {}).get(self.market, "")
        t = d.get("time")
        ts = dt.datetime.fromtimestamp(t).strftime("%H:%M:%S") if isinstance(t, (int, float)) else (t or "")
        self.status.setText(f"{st}  {ts}".strip())
        if not rows and (not cfg.get('access.stocks') or cfg.get('public.pause')):
            self.err.setText('行情服务未启动，请到模块中心开启')
            self.err.show()
        elif not d.get("ok") and d.get("error"):
            self.err.setText(d["error"])
            self.err.show()
        else:
            self.err.hide()
        self.list.set_rows(rows)

    def on_show(self):
        super().on_show()
        self._render()


# ======================================================================== 天气
def _fmt_clock(ts, tz_off):
    if not ts:
        return "--"
    return dt.datetime.fromtimestamp(int(ts) + int(tz_off or 0), dt.timezone.utc).strftime("%H:%M")


def _wind_dir(deg):
    if deg is None:
        return ""
    return ["北", "东北", "东", "东南", "南", "西南", "西", "西北"][int(((deg + 22.5) % 360) // 45)] + "风"


class Forecast(QtWidgets.QWidget, Themed):
    """同一条时间轴可在逐时、逐日、气象细节之间切换。"""
    def __init__(self):
        super().__init__()
        self.mode = 0
        self.data = {}
        self._hook_theme()

    def switch(self, mode):
        self.mode = mode
        self.update()

    def paintEvent(self, event):
        from ...services.weather import weather_glyph
        p = painter(self)
        d = self.data
        tz = d.get('tz_offset') or 0
        def cell(x, y, w, h, text, color, size=12, font=None):
            p.setFont(font or ui_font(size, W.Medium))
            p.setPen(color)
            p.drawText(QtCore.QRectF(x, y, w, h), Qt.AlignmentFlag.AlignCenter,
                       p.fontMetrics().elidedText(str(text), Qt.TextElideMode.ElideRight, int(w)))
        if self.mode == 2:
            def unit(key, suffix, divisor=1):
                value = d.get(key)
                return f'{value/divisor:g}{suffix}' if value is not None else '—'
            entries = [('体感', unit('feels_like', '°')), ('湿度', unit('humidity', '%')),
                       ('风速', _wind_dir(d.get('wind_deg')) + unit('wind', 'm/s')),
                       ('气压', unit('pressure', 'hPa')), ('能见度', unit('visibility', 'km', 1000)),
                       ('云量', unit('clouds', '%')), ('日出', _fmt_clock(d.get('sunrise'), tz)),
                       ('日落', _fmt_clock(d.get('sunset'), tz))]
            cols = 2 if self.width() < 460 else 4
            cw = self.width() / cols
            rh = self.height() / (8 // cols)
            for j, (label, value) in enumerate(entries):
                x, y = j % cols * cw, j // cols * rh
                if cols == 2:
                    cell(x, y, 41, rh, label, theme.text3(), 11)
                    cell(x+41, y, cw-41, rh, value, theme.text())
                else:
                    cell(x, y, cw, rh*.5, label, theme.text3(), 11)
                    cell(x, y+rh*.38, cw, rh*.5, value, theme.text(), 14)
            return
        daily = self.mode == 1
        rows = (d.get('daily' if daily else 'hourly') or [])[:5 if daily else 8]
        if not rows:
            cell(0, 0, self.width(), self.height(), '当前城市暂无这段预报', theme.text2())
            return
        narrow = self.width() < 460
        cols = min(len(rows), 4) if narrow and not daily else len(rows)
        cw = self.width() / cols
        rh = self.height() / ((len(rows) + cols - 1) // cols)
        def degrees(value):
            return '—' if value is None else f'{round(value)}°'
        for i, row in enumerate(rows):
            x, y = (i % cols)*cw, (i // cols)*rh
            clock = str(row.get('date') or '')[5:].replace('-', '/') if daily else _fmt_clock(row.get('time'), tz)
            cell(x, y, cw, rh*.23, clock, theme.text2(), 11)
            glyph, family = weather_glyph(row.get('icon'))
            font = QtGui.QFont(family)
            font.setPixelSize(17 if rh < 100 else 25)
            cell(x, y+rh*.23, cw, rh*.31, glyph, theme.accent_text(), font=font)
            cell(x, y+rh*.54, cw, rh*.24, degrees(row.get('max' if daily else 'temp')), theme.text(), 13)
            pop = row.get('pop')
            sub = degrees(row.get('min')) if daily else f'{pop:.0%}' if pop else ''
            cell(x, y+rh*.78, cw, rh*.21, sub, theme.text2() if daily else theme.status('info'), 11)


class WeatherPage(Page):
    key, glyph, title, height = 'weather', G.CLOUD, '天气', 380

    def __init__(self, ctx):
        super().__init__(ctx)
        from ..horizon import Cape
        self.sel = 0
        self.data = []
        self.chips = []
        self.cities = QtWidgets.QComboBox()
        self.cities.setAccessibleName('天气城市')
        self.cities.setFixedHeight(32)
        self.cities.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cities.currentIndexChanged.connect(self.select)
        self.manage = IconButton(G.SLIDERS, 32, 15, '设置默认城市或删除')
        self.manage.clicked.connect(lambda: self._menu(self.sel))
        self.manage.setEnabled(False)
        self.add_btn = IconButton(G.ADD, 32, 14, '添加城市')
        self.add_btn.clicked.connect(self._start_add)
        self.add_edit = LineEdit('输入城市，回车添加')
        self.add_edit.hide()
        self.add_edit.focus_wanted.connect(self.want_focus)
        self.add_edit.returnPressed.connect(self._do_add)
        self.add_edit.installEventFilter(self)
        refresh = IconButton(G.REFRESH, 32, 15, '刷新天气')
        refresh.clicked.connect(lambda: ctx.weather.refresh())
        self.msg = Label('', 11, level=2, align=Qt.AlignmentFlag.AlignCenter)
        self.temp = Label('', 34, W.DemiBold)
        self.city = Label('', 12, level=2)
        self.desc = Label('', 13, W.Medium)
        hero = self.sky = Cape(116)
        hero.setLayout(hbox((vbox(self.desc, self.temp, self.city, spacing=0), 6),
                             (QtWidgets.QWidget(), 4), margins=(16, 6, 0, 6)))
        self.tabs = Segmented(['逐时预报', '五日预报', '气象详情'], height=31)
        self.forecast = Forecast()
        self.tabs.changed.connect(self.forecast.switch)
        self.body = QtWidgets.QWidget()
        self.body.setLayout(vbox(hero, self.tabs, (self.forecast, 1), spacing=6))
        self.err = Label('正在载入天气数据…', 13, level=2, align=Qt.AlignmentFlag.AlignCenter, wrap=True)
        self.body.hide()
        self.setLayout(vbox(hbox((self.cities, 1), (self.add_edit, 1), self.manage, self.add_btn, refresh),
                             (self.body, 1), (self.err, 1), self.msg, spacing=5, margins=(4, 2, 4, 2)))
        theme.changed.connect(self._style)
        self._style()
        ctx.weather.cities_updated.connect(self.set_cities)
        ctx.weather.city_added.connect(self._added)

    def _style(self):
        surface, fg, sel = theme.menu_qss()
        self.cities.setStyleSheet(f'QComboBox{{background:{theme.qss_color(theme.card())};border-radius:10px;'
                                  f'padding:0 12px;color:{fg}}} QComboBox:focus{{border:1px solid {theme.accent.name()}}}'
                                  f'QAbstractItemView{{color:{fg};background:{surface};selection-background-color:{sel};selection-color:{fg}}}')

    def set_data(self, d):
        if not self.data and d.get('temp') is not None:
            self.set_cities([d])
        elif not d.get('ok') and not self.data:
            self.err.setText(d.get('error') or '暂无天气数据')
        elif d.get('error') and self.sel == 0:
            self.msg.setText(d['error'])

    def set_cities(self, data):
        self.data = data
        self.chips = [d.get('name') or d.get('city') or '未命名' for d in data]
        with QtCore.QSignalBlocker(self.cities):
            self.cities.clear()
            for i, (name, row) in enumerate(zip(self.chips, data)):
                value = row.get('temp')
                self.cities.addItem(name + (f'   {value:.0f}°' if value is not None else '') + ('   ·   默认' if i == 0 else ''))
        self.manage.setEnabled(bool(data))
        if not data:
            self.sel = 0
            self.msg.setText('')
            self.err.setText('还没有城市 · 点击 + 添加城市')
            self.err.show()
            self.body.hide()
            return
        self.select(min(self.sel, len(data)-1))

    def select(self, i):
        if not 0 <= i < len(self.data):
            return
        self.sel = i
        with QtCore.QSignalBlocker(self.cities):
            self.cities.setCurrentIndex(i)
        d = self.data[i]
        ok = d.get('temp') is not None
        self.body.setVisible(ok)
        self.err.setVisible(not ok)
        self.msg.setText('')
        if not ok:
            self.err.setText(d.get('error') or '暂无数据，请刷新')
            return
        unit = '°F' if cfg.get('weather.units')=='imperial' else '°'
        self.temp.setText(f"{d['temp']:.0f}{unit}")
        self.desc.setText(self.chips[i] + '   /   ' + (d.get('desc') or '当前天气'))
        lo, hi = d.get('temp_min'), d.get('temp_max')
        self.city.setText(f'最低 {lo:.0f}°    最高 {hi:.0f}°' if None not in (lo, hi) else '实况温度')
        self.sky.conditions=str(d.get("icon") or "")
        self.sky.update()
        self.forecast.data = d
        self.forecast.update()
        self.msg.setText(d.get('error') or '')

    def _menu(self, i: int):
        from .system import styled_menu
        m = styled_menu(self)
        if i > 0:
            m.addAction("设为默认").triggered.connect(lambda: self._default(i))
        a = m.addAction("删除该城市")
        a.setEnabled(len(self.data) > 1)
        a.triggered.connect(lambda: self._remove(i))
        if self.island:
            self.island.locks.add("menu")
            m.aboutToHide.connect(lambda: self.island.locks.discard("menu"))
        m.aboutToHide.connect(m.deleteLater)
        m.popup(self.manage.mapToGlobal(self.manage.rect().bottomLeft()))

    def _default(self, i):
        self.sel = 0
        self.ctx.weather.make_default(i)

    def _remove(self, i):
        if self.sel >= i and self.sel > 0:
            self.sel -= 1
        self.ctx.weather.remove_city(i)

    def _start_add(self):
        self.add_btn.hide()
        self.cities.hide()
        self.manage.hide()
        self.add_edit.clear()
        self.add_edit.show()
        self.want_focus()
        self.add_edit.setFocus()
        # 点到输入框以外的任何地方就取消（灵动岛内外都算）
        self._add_armed = False
        if not hasattr(self, "_add_watch"):
            self._add_watch = QtCore.QTimer(self, interval=25, timeout=self._watch_add)
        self._add_watch.start()

    def _watch_add(self):
        import ctypes
        if not self.add_edit.isVisible():
            self._add_watch.stop()
            return
        down = any(ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000 for k in (0x01, 0x02))
        if not self._add_armed:
            self._add_armed = not down
        elif down and not self.add_edit.rect().contains(self.add_edit.mapFromGlobal(QtGui.QCursor.pos())):
            self._end_add()

    def on_hide(self):
        if not self.add_edit.isHidden():
            self._end_add()
        super().on_hide()

    def _end_add(self):
        self.add_edit.hide()
        self.add_btn.show()
        self.cities.show()
        self.manage.show()
        if getattr(self, "_add_watch", None) is not None:
            self._add_watch.stop()
        if self.island is not None:
            self.island.release_focus()

    def _do_add(self):
        q = self.add_edit.text().strip()
        if q:
            self.msg.setText(f"正在查找 {q}…")
            self.ctx.weather.add_city(q)
        self._end_add()

    def _added(self, ok: bool, text: str):
        self.msg.setText(text)
        if ok:
            self.sel = len(self.data)       # 新城市在末尾，刷新后选中它
        QtCore.QTimer.singleShot(4000, lambda: self.msg.setText(""))

    def eventFilter(self, obj, ev):
        if obj is self.add_edit and ev.type() == QtCore.QEvent.Type.KeyPress and ev.key() == Qt.Key.Key_Escape:
            self._end_add()
            return True
        if obj is self.add_edit and ev.type() == QtCore.QEvent.Type.FocusOut and not self.add_edit.text().strip():
            self._end_add()
        return False

    def on_show(self):
        super().on_show()
        if self.data:
            self.select(self.sel)
