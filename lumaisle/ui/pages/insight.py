# -*- coding: utf-8 -*-
"""网络代理状态卡与系统检测卡。"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.bg import run_bg
from ...core.config import expand
from ...services.privacy import friendly_app
from ..theme import G, W, icon_font, theme, ui_font
from ..widgets import Card, Label, PillButton, hbox, paint_glass, vbox
from .base import Page
from .system import PerfPage, fmt_bytes


MODE_NAMES = {"rule": "规则", "global": "全局", "direct": "直连"}


class ProxyPage(Page):
    key, glyph, title, height = "net", G.GLOBE, "网络", 226

    def __init__(self, ctx):
        super().__init__(ctx)
        self._d: dict = {}
        self.status = Label("代理服务检测中…", 13, W.DemiBold)
        self.sub = Label("", 11, level=3)
        self.node = Label("节点  --", 11.5, level=2)
        self.traffic = Label("↑ --  ↓ --", 11.5, level=2, num=True)
        self.extra = Label("TUN -- · 系统代理 -- · 模式 --", 11, level=3)
        self.btn_sys = PillButton("系统代理", height=28)
        self.btn_tun = PillButton("TUN", height=28)
        self.btn_open = PillButton("打开代理设置", G.GLOBE, height=28, primary=True)
        self.btn_sys.clicked.connect(self._toggle_sysproxy)
        self.btn_tun.clicked.connect(self._toggle_tun)
        self.btn_open.clicked.connect(self._open_proxy_settings)
        top = Card(radius=18)
        top.setLayout(vbox(self.status, self.sub, self.node, self.traffic, spacing=2, margins=(14, 10, 14, 10)))
        bottom = Card(radius=18)
        bottom.setLayout(vbox(self.extra, hbox(self.btn_sys, self.btn_tun, None, self.btn_open, spacing=6),
                              spacing=6, margins=(14, 8, 14, 8)))
        self.setLayout(vbox(top, bottom, spacing=8))

    def set_clash(self, d: dict):
        if not isinstance(d, dict):
            return
        self._d = d
        if not self.active:
            return
        ok = bool(d.get("ok"))
        g = d.get("generic")
        if not isinstance(g, dict) or "active" not in g:
            # 兼容旧的 / 测试中的 Clash-only 数据
            g = {
                "active": bool(ok or d.get("sysproxy") or d.get("tun")),
                "configured": bool(ok or d.get("sysproxy") or d.get("tun")),
                "system_proxy": bool(d.get("sysproxy")),
                "proxy_server": "",
                "pac": False, "pac_url": "",
                "winhttp": False, "winhttp_proxy": "",
                "tun": bool(d.get("tun")), "tun_adapters": [],
                "proxy_listening": None, "listener_process": "", "listener_port": None,
                "reasons": (["tun"] if d.get("tun") else []) + (["system_proxy"] if d.get("sysproxy") else []),
            }
        active = bool(g.get("active"))
        configured = bool(g.get("configured"))
        reasons = list(g.get("reasons") or [])
        names = {"system_proxy": "系统代理", "pac": "PAC 自动代理",
                 "winhttp": "WinHTTP", "tun": "TUN / 虚拟网卡"}

        if active:
            self.status.setText("● 代理已启用")
            self.sub.setText(" · ".join(names.get(x, x) for x in reasons) or "已检测到代理接管")
        elif configured:
            self.status.setText("◐ 已配置但未生效")
            self.sub.setText("检测到代理配置，但对应端口/通道未确认生效")
        else:
            self.status.setText("○ 未检测到代理")
            self.sub.setText("未发现系统代理 / PAC / WinHTTP / TUN 接管")

        # 第一行详情：Clash 运行时优先节点；否则显示实际代理目标的概览
        tun_names = " / ".join(str(a.get("name") or "") for a in (g.get("tun_adapters") or []) if isinstance(a, dict))
        if ok and d.get("node"):
            self.node.setText(f"节点  {d.get('node') or '--'}")
        elif g.get("system_proxy"):
            srv = str(g.get("proxy_server") or "").strip() or "已开启"
            self.node.setText(f"系统代理  {srv}")
        elif g.get("pac"):
            self.node.setText(f"PAC  {str(g.get('pac_url') or '').strip() or '已配置'}")
        elif g.get("tun"):
            self.node.setText(f"虚拟网卡  {tun_names or 'TUN'}")
        elif g.get("winhttp"):
            self.node.setText(f"WinHTTP  {g.get('winhttp_proxy') or '已启用'}")
        else:
            self.node.setText("节点  --")

        up, down = d.get("up"), d.get("down")
        if ok and up is not None:
            self.traffic.setText(f"↑ {_rate(up)}  ↓ {_rate(down)}")
        elif g.get("tun"):
            self.traffic.setText(f"流量接管  {tun_names or 'TUN'}")
        else:
            self.traffic.setText("↑ --  ↓ --")

        chips = [
            f"系统代理 {'开' if g.get('system_proxy') else '关'}",
            f"TUN {'开' if g.get('tun') else '关'}",
            f"WinHTTP {'开' if g.get('winhttp') else '关'}",
            f"PAC {'开' if g.get('pac') else '关'}",
        ]
        local_err = g.get("proxy_listening") is False
        if g.get("system_proxy") and local_err:
            chips[0] += "（端口未监听）"
        elif g.get("system_proxy") and g.get("proxy_listening") and g.get("listener_process"):
            chips[0] += f"（{g.get('listener_process')}）"
        if ok:
            chips.append(f"Clash {MODE_NAMES.get(d.get('mode'), d.get('mode') or '--')}")
        self.extra.setText(" · ".join(chips))

        # 按钮：Clash 在时提供系统代理/TUN 开关；不在时改为打开 Windows 代理设置
        self.btn_sys.setVisible(ok)
        self.btn_tun.setVisible(ok)
        if ok:
            self.btn_sys.set_text("系统代理 开" if g.get("system_proxy") else "系统代理 关")
            self.btn_tun.set_text("TUN 开" if g.get("tun") else "TUN 关")
            self.btn_sys.set_primary(bool(g.get("system_proxy")))
            self.btn_tun.set_primary(bool(g.get("tun")))
            self.btn_open.set_text("打开 Clash")
        else:
            self.btn_open.set_text("打开代理设置")
            self.btn_open.set_primary(bool(active))

    def _toggle_sysproxy(self):
        if self._d.get("ok"):
            self.ctx.clash.set_sysproxy(not self._d.get("sysproxy"))
        else:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl("ms-settings:network-proxy"))

    def _toggle_tun(self):
        if self._d.get("ok"):
            self.ctx.clash.set_tun(not self._d.get("tun"))

    def _open_proxy_settings(self):
        if self._d.get("ok"):
            self.ctx.clash.open_app()
        else:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl("ms-settings:network-proxy"))

    def on_show(self):
        super().on_show()
        last = getattr(self.ctx.clash, "last", None)
        if last:
            self.set_clash(last)
        try:
            self.ctx.clash._wake.set()
        except Exception:
            pass


def _rate(v) -> str:
    try:
        v = float(v)
    except Exception:
        return "--"
    if v >= 1024 * 1024:
        return f"{v / 1024 / 1024:.1f} MB/s"
    if v >= 1024:
        return f"{v / 1024:.0f} KB/s"
    return f"{v:.0f} B/s"


class SystemPage(Page):
    """BrimDeck 风格的四列仪表盘式系统监控页。"""
    key, glyph, title, height = "sys", G.MONITOR, "系统检测", 386
    defer_show_ms = 0

    def __init__(self, ctx):
        super().__init__(ctx)
        self._data: dict = {}
        self._privacy_items: list[dict] = []
        self._top_cache: list[dict] = []
        self._top_busy = False
        self._battery = None
        self.ttimer = QtCore.QTimer(self, interval=3000, timeout=self._top)

    def set_data(self, d: dict):
        if not isinstance(d, dict):
            return
        self._data = d
        try:
            import psutil
            self._battery = psutil.sensors_battery()
        except Exception:
            self._battery = None
        if self.active:
            self.update()

    def set_privacy(self, items):
        self._privacy_items = list(items or [])
        if self.active:
            self.update()

    def _top(self):
        if not self.active or self._top_busy:
            return
        self._top_busy = True

        def done(rows):
            self._top_busy = False
            if rows:
                self._top_cache = rows
                if self.active:
                    self.update()

        def failed(_exc):
            self._top_busy = False

        run_bg(self.ctx.perf.top_processes, 4, on_done=done, on_error=failed)

    def on_show(self):
        super().on_show()
        st = getattr(self.ctx.perf, "state", None) or self._data
        self.set_data(st)
        self.set_privacy(getattr(getattr(self.ctx, "privacy", None), "items", []))
        try:
            self.ctx.devices.wake()
        except Exception:
            pass
        self.ttimer.start()
        QtCore.QTimer.singleShot(600, lambda: self._top() if self.active else None)

    def on_hide(self):
        super().on_hide()
        self.ttimer.stop()

    # ---------------- paint helpers ----------------
    @staticmethod
    def _card(p, r, title, color):
        paint_glass(p, r, 15, alpha=1.0, accent=QtGui.QColor(color))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(color))
        p.drawRoundedRect(QtCore.QRectF(r.left() + 10, r.top() + 11, 3, 12), 1.5, 1.5)
        p.setFont(ui_font(10.5, W.Medium))
        p.setPen(theme.text2(0.82))
        p.drawText(QtCore.QRectF(r.left() + 20, r.top() + 8, r.width() - 28, 18),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, title)

    @staticmethod
    def _spark(p, r, values, color, fixed_max=None):
        vals = [float(x or 0) for x in (values or [])][-48:]
        if len(vals) < 2:
            return
        mx = float(fixed_max) if fixed_max else max(1.0, max(vals))
        p.save()
        p.setClipRect(r)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(255, 255, 255, 14))
        p.drawRoundedRect(r, 5, 5)
        path = QtGui.QPainterPath()
        n = len(vals)
        for i, v in enumerate(vals):
            x = r.left() + r.width() * i / (n - 1)
            y = r.bottom() - max(0.0, min(1.0, v / mx)) * (r.height() - 4)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        c = QtGui.QColor(color)
        p.setPen(QtGui.QPen(c, 1.6))
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.restore()

    def _metric_card(self, p, r, title, color, value, sub, spark=None, fixed_max=None, value_px=19):
        self._card(p, r, title, color)
        p.setFont(ui_font(value_px, W.DemiBold, num=True))
        p.setPen(theme.text(0.96))
        p.drawText(QtCore.QRectF(r.left() + 12, r.top() + 26, r.width() - 20, 24),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, value)
        p.setFont(ui_font(9))
        p.setPen(theme.text2(0.68))
        p.drawText(QtCore.QRectF(r.left() + 12, r.top() + 49, r.width() - 18, 16),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, sub)
        if spark is not None:
            self._spark(p, QtCore.QRectF(r.left() + 10, r.top() + 68, r.width() - 20, r.height() - 76), spark, color, fixed_max)

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
        d = self._data or {}
        w, h = float(self.width()), float(self.preferred_height())
        cpu, mem = float(d.get("cpu") or 0), float(d.get("mem_pct") or 0)
        issues = []
        if cpu >= 90:
            issues.append("CPU 偏高")
        if mem >= 88:
            issues.append("内存偏高")
        # 标题与整体健康状态（BrimDeck 风格：左标题，右状态点）
        p.setFont(ui_font(14, W.DemiBold))
        p.setPen(theme.text(0.95))
        p.drawText(QtCore.QRectF(16, 8, 180, 24), QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft, "系统监控")
        status_col = QtGui.QColor("#FF5555" if issues else "#50FA7B")
        p.setFont(ui_font(11, W.DemiBold))
        p.setPen(status_col)
        p.drawText(QtCore.QRectF(w - 176, 8, 160, 24),
                   QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   ("● 需要关注 · " + " / ".join(issues)) if issues else "● 运行正常")
        margin = 14.0
        gap = 8.0
        inner = w - margin * 2
        col = (inner - gap * 3) / 4
        y = 38.0
        r1h = 108.0
        hist = d.get("history") or {}
        net_down = float(d.get("net_down") or 0)
        net_up = float(d.get("net_up") or 0)
        rects = []
        for i in range(4):
            rects.append(QtCore.QRectF(margin + i * (col + gap), y, col, r1h))
        gpu = d.get("gpu")
        self._metric_card(p, rects[0], "CPU", "#8BE9FD", f"{cpu:.0f}%",
                          f"{len(d.get('cpu_per_core') or []) or '--'} 线程", hist.get("cpu"), 100)
        self._metric_card(p, rects[1], "GPU", "#BD93F9",
                          "--" if gpu is None else f"{float(gpu):.0f}%",
                          (f"显存 {fmt_bytes(d.get('gpu_mem'))}" if d.get("gpu_mem") else "无 GPU 数据"),
                          [x for x in (hist.get("gpu") or []) if x is not None], 100)
        self._metric_card(p, rects[2], "内存", "#50FA7B", f"{mem:.0f}%",
                          f"{fmt_bytes(d.get('mem_used') or 0)} / {fmt_bytes(d.get('mem_total') or 0)}",
                          hist.get("mem"), 100)
        # 网络卡：下载大数字 + 上传副标题 + 下载曲线
        self._metric_card(p, rects[3], "网络", "#FFB86C", "↓ " + fmt_bytes(net_down, True),
                          "↑ " + fmt_bytes(net_up, True) + " · 实时",
                          hist.get("net_down"), None)
        # 第二行：电源、磁盘、隐私、设备
        y2 = y + r1h + gap
        r2h = 82.0
        rects2 = [QtCore.QRectF(margin + i * (col + gap), y2, col, r2h) for i in range(4)]
        bat = self._battery
        if bat is not None:
            bval = f"{bat.percent:.0f}%"
            bsub = "充电中 · 电源接入" if getattr(bat, "power_plugged", False) else "电池供电"
            bcol = "#F1FA8C" if getattr(bat, "power_plugged", False) else "#50FA7B"
        else:
            bval, bsub, bcol = "--", "未检测到本机电池", "#7E84A3"
        self._metric_card(p, rects2[0], "电源 / 电池", bcol, bval, bsub)
        disk = f"{fmt_bytes(d.get('disk_r') or 0, True)} / {fmt_bytes(d.get('disk_w') or 0, True)}"
        self._metric_card(p, rects2[1], "磁盘 读 / 写", "#8BE9FD", disk, "实时吞吐", value_px=12.5)
        priv = self._privacy_items
        if priv:
            pdev = "、".join(dict.fromkeys(
                ("摄像头" if x.get("kind") in ("cam", "webcam") else
                 ("屏幕共享" if x.get("kind") == "screen" else "麦克风")) for x in priv))
            psub = "、".join(dict.fromkeys(friendly_app(x.get("app")) for x in priv))[:16]
            pcol = "#FF5555"
            pval = pdev + " 占用"
        else:
            pcol, pval, psub = "#7E84A3", "未占用", "麦克风 / 摄像头 / 屏幕"
        self._metric_card(p, rects2[2], "隐私设备", pcol, pval, psub)
        try:
            devs = list(getattr(self.ctx.devices, "items", []) or [])
        except Exception:
            devs = []
        if devs:
            dsub = f"{friendly_app(devs[0].get('name'))} 等"[:16]
            dval = f"{len(devs)} 台"
            dcol = "#50FA7B"
        else:
            dval, dsub, dcol = "0 台", "未发现标准蓝牙/HID", "#7E84A3"
        self._metric_card(p, rects2[3], "设备电量", dcol, dval, dsub)
        # 第三行：高占用进程 + 设备电量列表
        y3 = y2 + r2h + gap
        r3h = max(96.0, h - y3 - 12.0)
        left_w = (inner - gap) * 0.64
        right_w = inner - gap - left_w
        pr = QtCore.QRectF(margin, y3, left_w, r3h)
        dr = QtCore.QRectF(margin + left_w + gap, y3, right_w, r3h)
        self._card(p, pr, "占用最高的应用", "#FF79C6")
        rows = self._top_cache or []
        if not rows:
            p.setFont(ui_font(10.5))
            p.setPen(theme.text2(0.66))
            p.drawText(pr.adjusted(12, 34, -12, -8), QtCore.Qt.AlignmentFlag.AlignCenter, "正在后台采样…")
        else:
            yy = pr.top() + 44
            p.setFont(ui_font(10.5, W.Medium))
            for i, row in enumerate(rows[:4]):
                name = str(row.get("name") or "?").removesuffix(".exe")[:20]
                p.setPen(theme.text(0.88))
                if i == 0:
                    p.setPen(theme.text(0.7))
                    p.setFont(ui_font(9))
                    for tx, xx, al in (("应用", pr.left() + 14, QtCore.Qt.AlignmentFlag.AlignLeft),
                                       ("CPU", pr.right() - 112, QtCore.Qt.AlignmentFlag.AlignRight),
                                       ("内存", pr.right() - 14, QtCore.Qt.AlignmentFlag.AlignRight)):
                        p.drawText(QtCore.QRectF(xx, yy - 14, 72, 14), al | QtCore.Qt.AlignmentFlag.AlignVCenter, tx)
                    p.setFont(ui_font(10.5, W.Medium))
                p.setPen(theme.text(0.88))
                p.drawText(QtCore.QRectF(pr.left() + 14, yy, pr.width() - 140, 18),
                           QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, name)
                p.drawText(QtCore.QRectF(pr.right() - 112, yy, 52, 18),
                           QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                           f"{float(row.get('cpu') or 0):.1f}%")
                p.drawText(QtCore.QRectF(pr.right() - 58, yy, 46, 18),
                           QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                           fmt_bytes(row.get("mem") or 0))
                yy += 19
        self._card(p, dr, "设备电量", "#8BE9FD")
        if not devs:
            p.setFont(ui_font(10))
            p.setPen(theme.text2(0.64))
            p.drawText(dr.adjusted(12, 34, -12, -8),
                       int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.TextFlag.TextWordWrap),
                       "未发现支持电量的无线设备\n支持 Windows 标准蓝牙电量报告")
        else:
            yy = dr.top() + 34
            p.setFont(ui_font(10, W.Medium))
            for row in devs[:4]:
                nm = friendly_app(row.get("name"))[:16]
                lvl = max(0, min(100, int(row.get("level") or 0)))
                p.setPen(theme.text(0.88))
                p.drawText(QtCore.QRectF(dr.left() + 12, yy, dr.width() - 64, 18),
                           QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, nm)
                p.setPen(theme.text2(0.85))
                p.drawText(QtCore.QRectF(dr.right() - 54, yy, 40, 18),
                           QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{lvl}%")
                p.setPen(QtCore.Qt.PenStyle.NoPen)
                p.setBrush(QtGui.QColor(255, 255, 255, 28))
                p.drawRoundedRect(QtCore.QRectF(dr.left() + 12, yy + 19, dr.width() - 24, 3), 1.5, 1.5)
                p.setBrush(QtGui.QColor("#50FA7B" if lvl > 20 else "#FF5555"))
                p.drawRoundedRect(QtCore.QRectF(dr.left() + 12, yy + 19, (dr.width() - 24) * lvl / 100.0, 3), 1.5, 1.5)
                yy += 29
        p.end()


class PrivacyNoticePage(Page):
    """麦克风/摄像头开启时的醒目警示页，复用灵动岛展开样式。"""
    key, glyph, title, height = "privacy_notice", G.LIVE, "隐私提示", 230

    def __init__(self, ctx):
        super().__init__(ctx)
        self.kicker = Label("● 隐私提醒 · 请立即确认", 12.5, W.DemiBold)
        self.head = Label("设备正在被使用", 20, W.Bold, wrap=True)
        self.mic = Label("○ 麦克风（设备）  未使用", 13, W.DemiBold, level=2)
        self.cam = Label("○ 摄像头（设备）  未使用", 13, W.DemiBold, level=2)
        self.screen = Label("○ 屏幕共享 / 录制  未使用", 13, W.DemiBold, level=2)
        self.foot = Label("仅作隐私提醒：不会关闭应用，也不会阻止屏幕共享或屏幕录制。点击此卡片可收起。",
                          10.5, level=2, wrap=True)
        self.setLayout(vbox(self.kicker, self.head, self.mic, self.cam, self.screen, self.foot,
                            spacing=5, margins=(72, 14, 20, 12)))
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        self._pulse_timer = QtCore.QTimer(self)
        self._pulse_timer.setInterval(45)
        self._pulse_timer.timeout.connect(self.update)

    def on_show(self):
        super().on_show()
        self._pulse_timer.start()

    def on_hide(self):
        super().on_hide()
        self._pulse_timer.stop()

    @staticmethod
    def _warn_color() -> QtGui.QColor:
        return QtGui.QColor("#FF8A65") if theme.dark else QtGui.QColor("#D93025")

    def _row_text(self, label: str, items: list[dict]) -> tuple[str, QtGui.QColor | None]:
        if not items:
            return f"○ {label}（设备）  未使用", None
        apps = []
        for x in items:
            name = friendly_app(x.get("app"))
            if name not in apps:
                apps.append(name)
        return f"● {label}（设备）  正在使用 · {'、'.join(apps)}", self._warn_color()

    def set_items(self, items: list[dict]):
        warn = self._warn_color()
        self.kicker.set_color(warn)
        self.head.set_color(warn)
        active = list(items or [])
        # PrivacyService 的 kind 取值为 mic / cam / screen（兼容旧数据的 webcam 写法）
        mic = [x for x in active if x.get("kind") not in ("cam", "webcam", "screen")]
        cam = [x for x in active if x.get("kind") in ("cam", "webcam")]
        screen = [x for x in active if x.get("kind") == "screen"]
        text, color = self._row_text("麦克风", mic)
        self.mic.setText(text)
        self.mic.set_color(color)
        text, color = self._row_text("摄像头", cam)
        self.cam.setText(text)
        self.cam.set_color(color)
        text, color = self._row_text("屏幕共享 / 录制", screen)
        self.screen.setText(text)
        self.screen.set_color(color)
        names = []
        if mic:
            names.append("麦克风（设备）")
        if cam:
            names.append("摄像头（设备）")
        if screen:
            names.append("屏幕共享（设备）")
        self.head.setText(" 与 ".join(names) + " 正在使用" if names else "设备正在被使用")
        self.update()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QtGui.QPainterPath()
        path.addRoundedRect(r, 18, 18)
        pulse = abs(((time.monotonic() * 2.6) % 2.0) - 1.0)
        if theme.dark:
            fill = QtGui.QColor(255, 80, 60, int(34 + 42 * pulse))
            border = QtGui.QColor(255, 130, 105, int(140 + 110 * pulse))
        else:
            fill = QtGui.QColor(220, 38, 38, int(24 + 34 * pulse))
            border = QtGui.QColor(217, 48, 37, int(130 + 115 * pulse))
        p.fillPath(path, fill)
        p.setPen(QtGui.QPen(border, 1.8 + 2.2 * pulse))
        p.drawPath(path)
        # 左侧大型警示圆标：即使在远处也能一眼看出这是隐私告警。
        icon_c = QtGui.QColor("#FF5A4F") if theme.dark else QtGui.QColor("#D93025")
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(icon_c)
        p.drawEllipse(QtCore.QPointF(37, 46), 20, 20)
        p.setPen(QtGui.QColor("#FFFFFF"))
        p.setBrush(QtGui.QColor("#FFFFFF"))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.drawRoundedRect(QtCore.QRectF(34.5, 35, 5, 13), 2.5, 2.5)
        p.drawEllipse(QtCore.QPointF(37, 54.5), 2.8, 2.8)
        p.end()

    def mousePressEvent(self, e):
        isl = getattr(self.ctx, "island", None)
        if isl is not None:
            try:
                isl._close_privacy_notice()
                return
            except Exception:
                pass
        super().mousePressEvent(e)


class ProxyNoticePage(Page):
    """代理启用/关闭时的状态提醒页，样式与隐私提醒一致但更克制。"""
    key, glyph, title, height = "proxy_notice", G.GLOBE, "代理状态", 236

    def __init__(self, ctx):
        super().__init__(ctx)
        self._active = False
        self.kicker = Label("● 代理状态提醒", 12.5, W.DemiBold)
        self.head = Label("代理已启用", 20, W.Bold, wrap=True)
        self.sub = Label("", 12, W.DemiBold, level=2, wrap=True)
        self.sys = Label("○ 系统代理  关闭", 12.5, W.DemiBold, level=2, wrap=True)
        self.tun = Label("○ TUN / 虚拟网卡  未接管", 12.5, W.DemiBold, level=2, wrap=True)
        self.other = Label("WinHTTP 关 · PAC 关", 11, level=3, wrap=True)
        self.foot = Label("仅作代理状态提醒：不会修改任何网络或代理配置。点击此卡片可收起。",
                          10.5, level=2, wrap=True)
        self.setLayout(vbox(self.kicker, self.head, self.sub, self.sys, self.tun, self.other, self.foot,
                            spacing=4, margins=(72, 12, 20, 10)))
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        self._pulse_timer = QtCore.QTimer(self)
        self._pulse_timer.setInterval(45)
        self._pulse_timer.timeout.connect(self.update)

    def on_show(self):
        super().on_show()
        self._pulse_timer.start()

    def on_hide(self):
        super().on_hide()
        self._pulse_timer.stop()

    def _accent(self) -> QtGui.QColor:
        if self._active:
            return QtGui.QColor("#38BDF8") if theme.dark else QtGui.QColor("#0284C7")
        return QtGui.QColor("#94A3B8") if theme.dark else QtGui.QColor("#64748B")

    def set_state(self, active: bool, d: dict):
        self._active = bool(active)
        d = d if isinstance(d, dict) else {}
        g = d.get("generic") if isinstance(d.get("generic"), dict) else d
        reasons = list(g.get("reasons") or [])
        names = {"system_proxy": "系统代理", "pac": "PAC 自动代理",
                 "winhttp": "WinHTTP", "tun": "TUN / 虚拟网卡"}
        accent = self._accent()
        self.kicker.set_color(accent)
        self.head.set_color(accent)
        self.head.setText("代理已启用" if self._active else "代理已关闭")
        if self._active:
            self.sub.setText(" · ".join(names.get(x, x) for x in reasons) or "已检测到代理接管")
        else:
            self.sub.setText("代理接管已结束" if g.get("configured") is False else "当前未检测到代理接管")
        self.sub.set_color(accent if self._active else None)

        # 系统代理
        if g.get("system_proxy"):
            srv = str(g.get("proxy_server") or "").strip()
            tail = ""
            if g.get("proxy_listening") is False:
                tail = " · 本地端口未监听"
            elif g.get("proxy_listening") and g.get("listener_process"):
                tail = f" · {g.get('listener_process')} 监听中"
            self.sys.setText(f"● 系统代理  开启{f' · {srv}' if srv else ''}{tail}")
            self.sys.set_color(accent)
        else:
            self.sys.setText("○ 系统代理  关闭")
            self.sys.set_color(None)

        # TUN / 虚拟网卡
        adapters = [str(a.get("name") or "") for a in (g.get("tun_adapters") or [])
                    if isinstance(a, dict) and a.get("name")]
        if g.get("tun"):
            self.tun.setText("● TUN / 虚拟网卡  已接管" + (f" · {' / '.join(adapters)}" if adapters else ""))
            self.tun.set_color(accent)
        else:
            self.tun.setText("○ TUN / 虚拟网卡  未接管")
            self.tun.set_color(None)

        other = [
            f"WinHTTP {'开' if g.get('winhttp') else '关'}",
            f"PAC {'开' if g.get('pac') else '关'}",
        ]
        if d.get("ok"):
            mode = MODE_NAMES.get(d.get("mode"), d.get("mode") or "--")
            other.append(f"Clash {mode}")
            if d.get("node"):
                other.append(f"节点 {d.get('node')}")
        self.other.setText(" · ".join(other))
        self.update()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QtGui.QPainterPath()
        path.addRoundedRect(r, 18, 18)
        pulse = abs(((time.monotonic() * 2.2) % 2.0) - 1.0) if self._active else 0.35
        accent = self._accent()
        fill = QtGui.QColor(accent)
        fill.setAlpha(int(26 + (34 if self._active else 14) * pulse))
        border = QtGui.QColor(accent)
        border.setAlpha(int(120 + (90 if self._active else 45) * pulse))
        p.fillPath(path, fill)
        p.setPen(QtGui.QPen(border, 1.8 + (1.8 if self._active else 0.8) * pulse))
        p.drawPath(path)
        icon_c = QtGui.QColor("#38BDF8") if (self._active and theme.dark) else (
            QtGui.QColor("#0284C7") if self._active else QtGui.QColor("#64748B"))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(icon_c)
        p.drawEllipse(QtCore.QPointF(37, 46), 20, 20)
        p.setFont(icon_font(24))
        p.setPen(QtGui.QColor("#FFFFFF"))
        p.drawText(QtCore.QRectF(17, 26, 40, 40), QtCore.Qt.AlignmentFlag.AlignCenter, G.GLOBE)
        p.end()

    def mousePressEvent(self, e):
        isl = getattr(self.ctx, "island", None)
        if isl is not None:
            try:
                isl._close_proxy_notice()
                return
            except Exception:
                pass
        super().mousePressEvent(e)
