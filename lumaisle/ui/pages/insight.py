# -*- coding: utf-8 -*-
"""网络代理状态卡与系统检测卡。"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.bg import run_bg
from ...services.privacy import friendly_app
from ..theme import G, W, theme
from ..widgets import Card, Label, PillButton, hbox, vbox
from .base import Page
from ..horizon import Heading, Stream
from ..widgets import Segmented, fmt_bytes
from ..history_plot import HistoryPlot
from .system import styled_menu
from .notices import PrivacyNoticePage, ProxyNoticePage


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
        self.mode = Segmented(["规则", "全局", "直连"])
        self.mode.setFixedWidth(160)
        self.mode.changed.connect(lambda index: self.ctx.clash.set_mode(tuple(MODE_NAMES)[index]))
        self.nodes = PillButton("切换节点", G.GLOBE, height=28)
        self.nodes.clicked.connect(self._node_menu)
        self.controls = QtWidgets.QWidget()
        self.controls.setLayout(hbox(self.mode, None, self.nodes, spacing=4))
        self.controls.hide()
        self.btn_sys.hide()
        self.btn_tun.hide()
        top = Card(radius=18)
        top.setLayout(vbox(self.status, self.sub, self.node, self.traffic, spacing=2, margins=(14, 10, 14, 10)))
        bottom = Card(radius=18)
        self._buttons = hbox(hbox(self.btn_sys, self.btn_tun, spacing=4), hbox(None, self.btn_open), spacing=4)
        bottom.setLayout(vbox(self.extra, self.controls, self._buttons,
                              spacing=6, margins=(14, 8, 14, 8)))
        self.setLayout(vbox(Heading("网络", "系统代理与隧道"), top, bottom, spacing=6))
        self._narrow = False
        self.height = 244

    def adapt_width(self, width):
        self._narrow = width < 410
        self._buttons.setDirection(QtWidgets.QBoxLayout.Direction.TopToBottom if self._narrow
                                   else QtWidgets.QBoxLayout.Direction.LeftToRight)
        self.height = self._height()

    def _height(self):
        return 244 + (40 if self._d.get("ok") else 0) + (32 if self._narrow else 0)

    def _node_menu(self):
        menu = styled_menu(self)
        group = self._d.get("group")
        for node in self._d.get("nodes") or []:
            action = menu.addAction(str(node).replace("&", "&&"))
            action.triggered.connect(lambda _, n=node: self.ctx.clash.select(group, n))
        if self._d.get("node"):
            menu.addSeparator()
            node = self._d["node"]
            menu.addAction("测试当前延迟").triggered.connect(lambda: self._test(node))
        if self.island:
            self.island.locks.add("menu")
            menu.aboutToHide.connect(lambda: self.island.locks.discard("menu"))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.nodes.mapToGlobal(self.nodes.rect().bottomLeft()))

    def _test(self, node):
        self.nodes.set_text("测速中…")
        def done(value):
            if self._d.get("node") == node:
                self.nodes.set_text(f"{value} ms" if value is not None else "超时")
        self.ctx.clash.test_delay(node, done)

    def set_clash(self, d: dict):
        if not isinstance(d, dict):
            return
        if d.get("node") != self._d.get("node"):
            self.nodes.set_text("切换节点")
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
        self.controls.setVisible(ok)
        self.set_height(self._height())
        self.nodes.setEnabled(bool(d.get("nodes") or d.get("node")))
        if d.get("mode") in MODE_NAMES:
            self.mode.set_index(tuple(MODE_NAMES).index(d["mode"]))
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
        last = getattr(self.ctx.clash, "last", None) or self._d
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
    """采样曲线与设备、进程共享同一纵向视口。"""
    key, glyph, title, height = "sys", G.MONITOR, "系统检测", 450
    metrics = (("cpu", "CPU"), ("gpu", "GPU"), ("mem_pct", "内存"), ("net_down", "网络"))

    def __init__(self, ctx):
        super().__init__(ctx)
        self._data = {}
        self._privacy_items = []
        self._top_cache = []
        self._top_busy = False
        self._sampled_at = -float("inf")
        self._last_metric = None
        self._sample_status = "正在后台采样…"
        self.ttimer = QtCore.QTimer(self, interval=3000, timeout=self._top)
        from .portal import combo, button
        from ..widgets import LineEdit
        self.period = combo([(60,'1 分钟'),(300,'5 分钟'),(900,'15 分钟')],'历史范围')
        self.period.activated.connect(lambda _:self._render())
        self.compare = button('对比',self.toggle_compare)
        self.comparing = False
        self.header = Heading('系统检测','',self.compare,self.period)
        self.pins = set()
        self.search = LineEdit('按进程名或 PID 筛选')
        self.search.focus_wanted.connect(self.want_focus)
        self.search.textChanged.connect(lambda _: self._render(reset=True))
        self.sort = combo([('cpu','CPU'),('mem','内存'),('name','名称')],'进程排序')
        self.sort.activated.connect(lambda _:self._render(reset=True))
        self.process_tools = QtWidgets.QWidget()
        self.process_tools.setLayout(hbox((self.search,1),self.sort,button('置顶 / 取消', self.pin)))
        self.process_tools.hide()
        self.tabs = Segmented([name for _, name in self.metrics], height=31)
        self.tabs.setMinimumWidth(0)
        self.tabs.changed.connect(lambda _: self._render())
        self.value = Label("—", 25, W.DemiBold, num=True)
        self.caption = Label("等待采样", 11, level=2)
        self.graph = HistoryPlot()
        plot = Card()
        plot.setLayout(vbox(hbox(self.value, None, self.caption), self.graph, spacing=4, margins=(14, 6, 14, 10)))
        self.sections = Segmented(["资源概览", "进程", "设备电量"])
        self.sections.setMinimumWidth(0)
        self.sections.changed.connect(self._section)
        self.list = Stream("系统读数")
        self.list.itemClicked.connect(self._choose_metric)
        self.list.itemActivated.connect(self._choose_metric)
        self.empty = Label("", 12, level=2, wrap=True, align=QtCore.Qt.AlignmentFlag.AlignCenter)
        self.setLayout(vbox(self.header, self.tabs, plot, self.sections, self.process_tools, (self.list, 1), (self.empty, 1),
                            spacing=6, margins=(4, 0, 4, 4)))
        theme.changed.connect(self._render)

    @staticmethod
    def _health(cpu, memory):
        issues = []
        if cpu is not None and cpu >= 90:
            issues.append("CPU 偏高")
        if memory is not None and memory >= 88:
            issues.append("内存偏高")
        if issues:
            return "● 需要关注 · " + " / ".join(issues), theme.status("error")
        if cpu is None or memory is None:
            return "○ 正在采集", theme.text2()
        return "● 运行正常", theme.status("success")

    def _choose_metric(self, item):
        if self.sections.index == 0:
            key = self.list.keys[self.list.row(item)]
            for j, (metric, _) in enumerate(self.metrics):
                if key == metric:
                    self.tabs.set_index(j, emit=True)
                    break

    def toggle_compare(self):
        self.comparing = not self.comparing
        self.compare.set_text('取消对比' if self.comparing else '对比')
        self._render()

    def pin(self):
        j = self.list.currentRow()
        if 0 <= j < len(self.list.keys):
            pid = self.list.keys[j]
            self.pins.symmetric_difference_update({(pid,self.list.item(j).text())})
            self._render()

    def _section(self, index):
        self.process_tools.setVisible(index==1)
        self.graph.setFixedHeight(78 if index==1 else 113)
        self._render(reset=True)
        if self.active and index == 1:
            self.ttimer.start()
            self._top()
        else:
            self.ttimer.stop()

    def set_data(self, d):
        self._data = d if isinstance(d, dict) else {}
        if self.active:
            self._render()

    def set_privacy(self, items):
        self._privacy_items = list(items or [])
        if self.active:
            self._render()

    def _top(self):
        if not self.active or self._top_busy or self.sections.index != 1:
            return
        if time.monotonic() - self._sampled_at < 2.5:
            return
        if self.island is not None and self.island.is_animating():
            return  # on_settled 会重新调度
        self._top_busy = True

        def done(rows):
            self._top_busy = False
            if rows is not None:
                self._top_cache = rows
                self._sampled_at = time.monotonic()
            else:
                self._top_cache = []
            self._sample_status = "进程计数器不可用，稍后重试" if rows is None else "暂无进程样本"
            if self.active and self.sections.index == 1:
                self._render()
        run_bg(self.ctx.perf.top_processes, 2048, on_done=done, on_error=lambda _: done(None))

    def _render(self, reset=False):
        if not self.active:
            return
        d = self._data
        status, color = self._health(d.get("cpu"), d.get("mem_pct"))
        self.header.hint.setText(status)
        self.header.hint.set_color(color)
        def fmt(key):
            if d.get(key) is None:
                return "—"
            if key.startswith(("net_", "disk_")):
                return fmt_bytes(d[key], True)
            if key in ("gpu_mem", "mem_used", "mem_total"):
                return fmt_bytes(d[key])
            return f"{d[key]:.0f}%"
        parts = [f"{len(d.get('cpu_per_core') or []) or '—'} 线程", f"显存 {fmt('gpu_mem')}",
                 f"{fmt('mem_used')} / {fmt('mem_total')}", f"上传 {fmt('net_up')}"]
        key = self.metrics[self.tabs.index][0]
        self.value.setText(fmt(key))
        self.caption.setText(parts[self.tabs.index] if d.get(key) is not None else "暂无读数")
        values = (d.get("history") or {}).get("mem" if key == "mem_pct" else key, [])
        self.graph.limit = self.period.currentData()
        other, label = [('mem','内存'),('cpu','CPU'),('cpu','CPU'),('net_up','上传')][self.tabs.index]
        comparison = (d.get('history') or {}).get(other,[]) if self.comparing else []
        if comparison:
            self.caption.setText('虚线 · '+label)
        self.graph.set_series(key, values if d.get(key) is not None else [], comparison)
        rows = []
        if self.sections.index == 0:
            for j, (code, label) in enumerate(self.metrics):
                rows.append((code, (G.CPU, G.MONITOR, G.PULSE, G.GLOBE)[j], label, parts[j], fmt(code), "", None))
            rows.append(("disk", G.APPS, "磁盘", "读取 / 写入", f"{fmt('disk_r')} / {fmt('disk_w')}", "", None))
            bat = d.get("battery")
            rows.append(("power", G.BOLT, "电池", "未检测到电池" if not bat else "已接电源" if bat.power_plugged else "电池供电",
                         f"{bat.percent:.0f}%" if bat else "—", "", None))
            devices = {"mic":"麦克风", "cam":"摄像头", "webcam":"摄像头", "screen":"屏幕共享"}
            usage = [devices.get(item.get("kind"), "设备") + " · " + friendly_app(item.get("app")) for item in self._privacy_items]
            rows.insert(0 if usage else len(rows), ("privacy", G.EYE, "隐私设备", "、".join(usage) or "麦克风 / 摄像头 / 屏幕",
                                                    "使用中" if usage else "未占用", "error" if usage else "", None))
        elif self.sections.index == 1:
            query = self.search.text().strip().casefold()
            field = self.sort.currentData()
            def identity(row):return (row.get('pid'),row.get('name') or '应用')
            def rank(row):
                ident=identity(row)
                return (ident not in self.pins,ident[1].casefold() if field=='name' else -row.get(field,0),ident[0])
            samples = (r for r in self._top_cache if not query or query in str(r.get('pid')) or query in (r.get('name') or '').casefold())
            for row in sorted(samples,key=rank)[:50]:
                ident=identity(row)
                rows.append((ident[0],G.PIN if ident in self.pins else G.APPS,ident[1],f"PID {ident[0]}    ·    {fmt_bytes(row.get('mem'))}",
                             f"CPU  {row.get('cpu', 0):.1f}%", "", None))
        else:
            from .devices import battery_rows
            rows = battery_rows(self.ctx.devices.items)
        self.list.populate(rows, reset=reset)
        if self.sections.index == 0 and key in self.list.keys:
            # 保持当前曲线与列表对应，采样刷新不把用户滚回顶部。
            if self._last_metric != key or reset:
                self.list.setCurrentRow(self.list.keys.index(key))
                self._last_metric = key
        self.list.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        status = '没有匹配的进程' if self._top_cache and self.search.text() else self._sample_status
        self.empty.setText(status if self.sections.index == 1 else "未发现上报电量的设备")

    def on_show(self):
        super().on_show()
        self._privacy_items = list(self.ctx.privacy.items or [])
        self.set_data(self.ctx.perf.state or self._data)

    def on_settled(self):
        self.ctx.devices.wake()
        if self.sections.index == 1:
            self.ttimer.start()
            self._top()

    def on_hide(self):
        super().on_hide()
        self.ttimer.stop()
