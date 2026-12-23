# -*- coding: utf-8 -*-
"""控制中心（音量 / 亮度 / WiFi / 蓝牙 / Clash Verge）、窗口切换、性能监控。"""
from __future__ import annotations

import re
import subprocess

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.bg import run_bg
from ..anim import clamp
from ..theme import G, W, icon_font, theme, ui_font
from ..widgets import (Card, Hoverable, IconButton, Label, PillButton, ScrollArea, Segmented, Slider, Sparkline,
                       Themed, Tile, fmt_bytes, hbox, painter, vbox)
from .base import Page

Qt = QtCore.Qt
MODES = [("rule", "规则"), ("global", "全局"), ("direct", "直连")]


def short_node(name: str) -> str:
    """"JMS-1411881@c51s2.xxx:443" -> "c51s2"（@ 后面 5 个字符）。"""
    if "@" in name:
        return name.split("@", 1)[1][:5]
    return name


def _close_on_outside_click(m: QtWidgets.QMenu):
    """灵动岛不抢焦点，Qt 的"点外面关闭菜单"不会触发；这里轮询鼠标键，点到菜单外就关闭。"""
    import ctypes
    u32 = ctypes.WinDLL("user32")
    st = {"armed": False}
    t = QtCore.QTimer(m)
    t.setInterval(25)

    def down() -> bool:
        return any(u32.GetAsyncKeyState(k) & 0x8000 for k in (0x01, 0x02, 0x04))

    def tick():
        if not m.isVisible():
            t.stop()
            return
        if not st["armed"]:
            st["armed"] = not down()          # 先等打开菜单的那次按键松开
            return
        if down():
            pos = QtGui.QCursor.pos()
            menus = [w for w in QtWidgets.QApplication.topLevelWidgets()
                     if isinstance(w, QtWidgets.QMenu) and w.isVisible()]
            if not any(w.geometry().contains(pos) for w in menus):
                m.close()
                t.stop()
    t.timeout.connect(tick)
    m.aboutToShow.connect(lambda: (st.update(armed=False), t.start()))
    m.aboutToHide.connect(t.stop)


def styled_menu(parent=None) -> QtWidgets.QMenu:
    m = QtWidgets.QMenu(parent)
    _close_on_outside_click(m)
    m.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    m.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    m.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint)
    bg, fg, sel = theme.menu_qss()
    m.setStyleSheet(
        f"QMenu{{background:{bg};border-radius:14px;padding:6px;color:{fg};font-family:'HarmonyOS Sans','Microsoft YaHei UI';font-size:13px}}"
        f"QMenu::item{{padding:6px 22px 6px 14px;border-radius:9px}}"
        f"QMenu::item:selected{{background:{sel}}}"
        f"QMenu::item:disabled{{color:gray}}"
        "QMenu::separator{height:6px;background:transparent}"
        "QMenu::indicator{width:0}")
    return m


class ControlsPage(Page):
    key, glyph, title, height = "ctl", G.SLIDERS, "控制", 326
    POWER_PLANS = [
        ("381b4222-f694-41f0-9685-ff5bb260df2e", "平衡"),
        ("8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", "高性能"),
        ("a1841308-3541-4fab-bc81-f71556f20b4a", "省电"),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.vol = Slider(G.VOLUME)
        self.bri = Slider(G.SUN)
        self.vol.moved.connect(self._set_vol)
        self.vol.icon_clicked.connect(lambda: ctx.audio.toggle_mute())
        self.bri.moved.connect(lambda v: ctx.brightness.set(None, round(v * 100)))
        self.wifi = Tile(G.WIFI, "WLAN")
        self.bt = Tile(G.BT, "蓝牙")
        self.proxy = Tile(G.GLOBE, "系统代理")
        self.tun = Tile(G.BOLT, "TUN 模式")
        self._radio = {}
        self._clash = {}
        self.wifi.clicked.connect(lambda: self._toggle("wifi"))
        self.bt.clicked.connect(lambda: self._toggle("bt"))
        self.proxy.clicked.connect(lambda: ctx.clash.set_sysproxy(not self._clash.get("sysproxy")))
        self.tun.clicked.connect(lambda: ctx.clash.set_tun(not self._clash.get("tun")))
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(8)
        for i, t in enumerate((self.wifi, self.bt, self.proxy, self.tun)):
            grid.addWidget(t, i // 2, i % 2)

        # Clash 卡片
        self.card = Card(radius=18)
        self.mode = Segmented([n for _, n in MODES])
        self.mode.setFixedWidth(168)
        self.mode.changed.connect(lambda i: ctx.clash.set_mode(MODES[i][0]))
        self.node = PillButton("节点", G.GLOBE, height=28)
        self.node.clicked.connect(self._node_menu)
        self.node.setMaximumWidth(190)
        self.speed = Label("", 11.5, level=2, num=True)
        self.clash_state = Label("Clash Verge", 13, W.DemiBold)
        openv = IconButton(G.OPEN, 28, 12, "打开 Clash Verge")
        openv.clicked.connect(lambda: ctx.clash.open_app())
        # 快捷条：截图 / 录屏 / 音频输出切换
        self.btn_shot = PillButton("截图", G.SNIP, height=26)
        self.btn_rec = PillButton("录屏", G.MONITOR, height=26)
        self.out_btn = PillButton("输出设备", G.VOLUME, height=26)
        self.out_btn.setMaximumWidth(180)
        self.btn_shot.clicked.connect(self._screenshot)
        self.btn_rec.clicked.connect(self._toggle_record)
        self.out_btn.clicked.connect(self._out_menu)
        self._recording = False
        # 系统快捷：麦克风静音 / 电源模式 / 电源（全部带明确状态与确认）
        self.mic_btn = PillButton("麦克风：读取中", G.LIVE, height=30)
        self.mic_btn.clicked.connect(self._toggle_mic_mute)
        self.power_mode_btn = PillButton("电源模式：平衡", G.BOLT, height=30)
        self.power_mode_btn.clicked.connect(self._power_mode_menu)
        self.power_btn = PillButton("电源", G.POWER, height=30)
        self.power_btn.clicked.connect(self._power_menu)
        self._power_guid = ""
        self._power_name = "平衡"
        self._mic_muted = False
        sys_row = Card(radius=14)
        sys_row.setLayout(hbox(self.mic_btn, self.power_mode_btn, None, self.power_btn,
                               spacing=8, margins=(10, 6, 10, 6)))
        self.kbd = Label("键盘状态检测中…", 11, level=2)
        self._kbd_timer = QtCore.QTimer(self, interval=500)
        self._kbd_timer.timeout.connect(self._update_kbd)
        self._kbd_timer.start()
        self.card.setLayout(vbox(hbox(self.clash_state, None, self.speed, openv, spacing=6),
                                 hbox(self.mode, None, self.node, spacing=8), spacing=6, margins=(14, 10, 10, 10)))
        left = vbox(self.vol, self.bri, self.card, None, spacing=8)
        for w in (self.card, self.proxy, self.tun):
            w.hide()
        gw = QtWidgets.QWidget()
        gw.setLayout(grid)
        gw.setFixedWidth(270)
        right = vbox(None, gw, self.kbd, None, spacing=8)
        quick = hbox(Label("快捷", 11, level=3), self.btn_shot, self.btn_rec, None, self.out_btn, spacing=8)
        self.setLayout(vbox(hbox((left, 1), right, spacing=10), sys_row, quick, spacing=8))
        self._refresh_mic_mute(silent=True)
        self._refresh_power_mode()

    # ---------------- 麦克风 / 电源 ----------------
    def on_show(self):
        super().on_show()
        self._refresh_mic_mute(silent=True)
        self._refresh_power_mode()

    @staticmethod
    def _mic_volume():
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        mic = AudioUtilities.GetMicrophone()
        iface = mic.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(iface, POINTER(IAudioEndpointVolume))

    def _refresh_mic_mute(self, silent: bool = False):
        try:
            self._mic_muted = bool(self._mic_volume().GetMute())
            self.mic_btn.setEnabled(True)
            self.mic_btn.set_text("麦克风：已静音" if self._mic_muted else "麦克风：开启")
        except Exception:
            if not silent:
                self.mic_btn.set_text("麦克风：不可用")

    def _toggle_mic_mute(self):
        try:
            vol = self._mic_volume()
            self._mic_muted = not bool(vol.GetMute())
            vol.SetMute(1 if self._mic_muted else 0, None)
            self.mic_btn.set_text("麦克风：已静音" if self._mic_muted else "麦克风：开启")
            if self.ctx.island:
                self.ctx.island.activity({
                    "glyph": G.LIVE,
                    "title": "麦克风已静音" if self._mic_muted else "麦克风已开启",
                    "sub": "系统输入设备",
                }, 2.6)
        except Exception:
            self.mic_btn.set_text("麦克风：不可用")
            self.mic_btn.setEnabled(False)

    def _refresh_power_mode(self):
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            out = subprocess.check_output(["powercfg", "/getactivescheme"],
                                          creationflags=flags, text=True, errors="ignore")
        except Exception:
            self.power_mode_btn.set_text("电源模式：不可用")
            return
        low = out.lower()
        guid, name = "", ""
        for g, n in self.POWER_PLANS:
            if g in low:
                guid, name = g, n
                break
        if not name:
            m = re.search(r"\(([^)]+)\)", out)
            name = m.group(1).strip() if m else "平衡"
        self._power_guid, self._power_name = guid, name
        self.power_mode_btn.set_text(f"电源模式：{name}")

    def _set_power_mode(self, guid: str, name: str):
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.check_call(["powercfg", "/setactive", guid], creationflags=flags)
            self._refresh_power_mode()
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.BOLT, "title": f"电源模式：{name}",
                                          "sub": "已切换系统电源方案"}, 2.6)
        except Exception:
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.BOLT, "title": "电源模式切换失败",
                                          "sub": "请检查系统权限"}, 2.8)

    def _popup_control_menu(self, menu: QtWidgets.QMenu, pos=None):
        if self.island:
            self.island.locks.add("menu")
            menu.aboutToHide.connect(lambda m=menu: self.island.locks.discard("menu"))
        menu.popup(pos if pos is not None else QtGui.QCursor.pos())

    def _power_mode_menu(self):
        self._refresh_power_mode()
        m = styled_menu(self)
        for guid, name in self.POWER_PLANS:
            act = m.addAction(("✓  " if self._power_guid == guid else "    ") + name)
            act.triggered.connect(lambda _=False, g=guid, n=name: self._set_power_mode(g, n))
        self._popup_control_menu(m)

    def _power_menu(self):
        m = styled_menu(self)
        for label, kind in (("睡眠", "sleep"), ("锁定", "lock"), ("重启", "restart"), ("关机", "shutdown")):
            act = m.addAction(label)
            # 等上一级菜单完全关闭后再弹出确认，避免 locks 被 aboutToHide 误清
            act.triggered.connect(lambda _=False, k=kind: QtCore.QTimer.singleShot(0, lambda kk=k: self._confirm_power(kk)))
        self._popup_control_menu(m)

    def _confirm_power(self, kind: str):
        labels = {"sleep": "睡眠", "lock": "锁定", "restart": "重启", "shutdown": "关机"}
        label = labels.get(kind, kind)
        m = styled_menu(self)
        title = m.addAction(f"确认要{label}吗？")
        title.setEnabled(False)
        m.addSeparator()
        ok = m.addAction(f"确认{label}")
        ok.triggered.connect(lambda _=False, k=kind: self._do_power(k))
        cancel = m.addAction("取消")
        cancel.triggered.connect(lambda _=False: m.close())
        self._popup_control_menu(m)

    def _do_power(self, kind: str):
        import ctypes
        try:
            if kind == "sleep":
                ctypes.windll.powrprof.SetSuspendState(False, True, False)
            elif kind == "lock":
                ctypes.windll.user32.LockWorkStation()
            elif kind == "restart":
                subprocess.Popen(["shutdown", "/r", "/t", "0"],
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            elif kind == "shutdown":
                subprocess.Popen(["shutdown", "/s", "/t", "0"],
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.POWER, "title": "电源操作失败",
                                          "sub": "请检查系统权限"}, 2.8)

    def _update_kbd(self):
        try:
            import ctypes
            u = ctypes.windll.user32
            caps = bool(u.GetKeyState(0x14) & 1)
            num = bool(u.GetKeyState(0x90) & 1)
            scr = bool(u.GetKeyState(0x91) & 1)
            self.kbd.setText(f"键盘：Caps {'开' if caps else '关'} · Num {'开' if num else '关'} · Scroll {'开' if scr else '关'}")
        except Exception:
            pass

    def _out_menu(self):
        outs = self.ctx.audio.output_devices()
        m = styled_menu(self)
        if not outs:
            m.addAction("未检测到可切换的输出设备").setEnabled(False)
        for d in outs:
            a = m.addAction(("✓  " if d.get("active") else "    ") + str(d.get("name", ""))[:60])
            a.triggered.connect(lambda _=False, did=d.get("id"), name=str(d.get("name", "")): self._set_output(did, name))
        if self.island:
            self.island.locks.add("menu")
            m.aboutToHide.connect(lambda: self.island.locks.discard("menu"))
        m.popup(QtGui.QCursor.pos())

    def _set_output(self, dev_id, name):
        ok = self.ctx.audio.set_output(dev_id)
        if ok:
            self.out_btn.set_text(f"输出：{name[:10]}")
        if self.ctx.island:
            self.ctx.island.activity({"glyph": G.VOLUME, "title": "已切换音频输出" if ok else "切换输出失败",
                                      "sub": name[:28]}, 3.0)

    def _screenshot(self):
        if self.ctx.island:
            self.ctx.island.collapse()
        QtCore.QTimer.singleShot(380, self._do_screenshot)

    def _do_screenshot(self):
        import os
        import time
        try:
            scr = QtGui.QGuiApplication.primaryScreen()
            pm = scr.grabWindow(0)
            base = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.PicturesLocation) or os.path.expanduser("~")
            folder = os.path.join(base, "LumaIsle")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, time.strftime("Shot_%Y%m%d_%H%M%S.png"))
            pm.save(path, "PNG")
            QtWidgets.QApplication.clipboard().setPixmap(pm)
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.IMAGE, "title": "截图完成", "sub": os.path.basename(path)}, 3.2)
        except Exception as e:
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.IMAGE, "title": "截图失败", "sub": str(e)[:40]}, 3.2)

    def _toggle_record(self):
        try:
            import ctypes
            import time
            u = ctypes.windll.user32
            keys = (0x5B, 0x12, 0x52)  # Win + Alt + R（Windows 游戏栏录屏）
            for vk in keys:
                u.keybd_event(vk, 0, 0, 0)
                time.sleep(0.03)
            for vk in reversed(keys):
                u.keybd_event(vk, 0, 2, 0)
                time.sleep(0.03)
            self._recording = not self._recording
            self.btn_rec.set_text("停止录屏" if self._recording else "录屏")
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.MONITOR,
                                          "title": "录屏已开始" if self._recording else "录屏已停止",
                                          "sub": "Win+Alt+R · Windows 游戏栏"}, 3.2)
        except Exception:
            pass

    def _toggle(self, kind: str):
        """可用就切换开关；检测不到（台式机没蓝牙 / 驱动不支持）时打开对应的系统设置页。"""
        import os
        if not self._radio.get(f"{kind}_available", False):
            os.startfile("ms-settings:" + ("bluetooth" if kind == "bt" else "network-wifi"))  # noqa: S606
            if self.island:
                self.island.collapse()
            return
        if kind == "bt":
            self.ctx.radio.set_bluetooth(not self._radio.get("bt_on"))
        else:
            self.ctx.radio.set_wifi(not self._radio.get("wifi_on"))

    def _set_vol(self, v: float):
        a = self.ctx.audio
        a.set_volume(v)
        if v > 0.001 and a.muted():
            a.set_muted(False)          # 调大音量时顺便取消静音（否则看起来"没反应"）

    # --- 数据 ---
    def set_volume(self, v: float, muted: bool):
        self.vol.glyph = G.MUTE if muted else (G.VOLUME_LOW if v < 0.34 else G.VOLUME)
        self.vol.label = "静音" if muted else ""
        self.vol.set_value(v)

    def set_brightness(self, mons: list):
        if not mons:
            self.bri.label = "不支持"
            self.bri.update()
            return
        vals = [m.get("brightness") for m in mons if m.get("brightness") is not None]
        if vals:
            self.bri.label = ""
            self.bri.set_value(sum(vals) / len(vals) / 100)

    def set_radio(self, d: dict):
        self._radio = d
        self.wifi.set_state(bool(d.get("wifi_on")),
                            (d.get("wifi_ssid") or ("已开启" if d.get("wifi_on") else "已关闭"))
                            + (f" · {d['wifi_signal']}%" if d.get("wifi_signal") and d.get("wifi_ssid") else ""),
                            d.get("wifi_available", True))
        bt_ok = d.get("bt_available", True)
        self.bt.set_state(bool(d.get("bt_on")),
                          ("已开启" if d.get("bt_on") else "已关闭") if bt_ok else "未检测到 · 点击打开设置", bt_ok)

    def set_clash(self, d: dict):
        self._clash = d
        ok = d.get("ok")
        # 只有检测到 Clash Verge 在运行时才显示代理相关的卡片和磁贴（没装的用户看不到无用的面板）
        for w in (self.card, self.proxy, self.tun):
            w.setVisible(bool(ok))
        self.proxy.set_state(bool(d.get("sysproxy")), "127.0.0.1" if d.get("sysproxy") else "已关闭")
        self.tun.set_state(bool(d.get("tun")), "已开启" if d.get("tun") else "已关闭", bool(ok))
        if ok:
            self.clash_state.setText("Clash Verge")
            self.speed.setText(f"↑ {fmt_bytes(d.get('up', 0), True)}   ↓ {fmt_bytes(d.get('down', 0), True)}")
            keys = [k for k, _ in MODES]
            if d.get("mode") in keys:
                self.mode.set_index(keys.index(d["mode"]))
            delay = d.get("delay")
            node = short_node(d.get("node") or "—")
            self.node.set_text(f"{node}" + (f"  {delay}ms" if delay else ""))
        else:
            self.clash_state.setText("Clash 未运行")
            self.speed.setText(d.get("error") or "")
            self.node.set_text("—")

    def _node_menu(self):
        d = self._clash
        nodes = d.get("nodes") or []
        if not nodes:
            return
        m = styled_menu(self)
        group = d.get("group")
        for n in nodes[:60]:
            a = m.addAction(("✓  " if n == d.get("node") else "    ") + short_node(n) + ("" if "@" not in n else f"    {n.split('@')[0]}"))
            a.triggered.connect(lambda _=False, n=n: self.ctx.clash.select(group, n))
        m.addSeparator()
        t = m.addAction("    测试当前节点延迟")
        t.triggered.connect(lambda: self.ctx.clash.test_delay(d.get("node"), lambda ms: self.node.set_text(
            f"{short_node(d.get('node') or '')}  {ms}ms" if ms else f"{short_node(d.get('node') or '')}  超时")))
        if self.island:
            self.island.locks.add("menu")
            m.aboutToHide.connect(lambda: self.island.locks.discard("menu"))
        m.popup(QtGui.QCursor.pos())

    def on_show(self):
        super().on_show()
        self.ctx.brightness.refresh()
        self.ctx.radio.refresh()
        self._update_kbd()


# ======================================================================== 窗口切换
class WinCard(Hoverable):
    closed = QtCore.Signal()

    def __init__(self, info: dict, parent=None):
        super().__init__(parent)
        self.info = info
        img = info.get("icon")
        self.pm = QtGui.QPixmap.fromImage(img) if isinstance(img, QtGui.QImage) and not img.isNull() else None
        self.setFixedHeight(54)
        self.setToolTip(f"{info.get('title')}\n{info.get('exe')}")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.MiddleButton or (
                e.button() == Qt.MouseButton.LeftButton and self._close_rect().contains(e.position())):
            self.closed.emit()
            return
        super().mouseReleaseEvent(e)

    def _close_rect(self):
        return QtCore.QRectF(self.width() - 26, 6, 20, 20)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        s = self.press_scale()
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.card(1.0 + 0.7 * self._hover.x) if not self.info.get("active") else theme.active_pill())
        p.drawRoundedRect(r, 14, 14)
        ir = QtCore.QRectF(r.x() + 10, r.center().y() - 14, 28, 28)
        if self.pm is not None:
            p.drawPixmap(ir.toRect(), self.pm)
        else:
            p.setFont(icon_font(18))
            p.setPen(theme.text(0.8))
            p.drawText(ir, Qt.AlignmentFlag.AlignCenter, G.APPS)
        tx = ir.right() + 9
        tw = r.right() - tx - (26 if self._hover.x > 0.3 else 8)
        p.setFont(ui_font(12.5, W.Medium))
        p.setPen(theme.text())
        fm = QtGui.QFontMetrics(p.font())
        p.drawText(QtCore.QRectF(tx, r.y() + 8, tw, 20), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(self.info.get("title", ""), Qt.TextElideMode.ElideRight, int(tw)))
        p.setFont(ui_font(10.5))
        p.setPen(theme.text3())
        p.drawText(QtCore.QRectF(tx, r.y() + 27, tw, 18), Qt.AlignmentFlag.AlignVCenter,
                   (self.info.get("exe") or "").removesuffix(".exe"))
        if self._hover.x > 0.05:
            cr = self._close_rect()
            c = theme.text(0.55 * self._hover.x)
            p.setFont(icon_font(10))
            p.setPen(c)
            p.drawText(cr, Qt.AlignmentFlag.AlignCenter, G.CLOSE)


class TasksPage(Page):
    key, glyph, title, height = "tasks", G.WINDOWS, "窗口", 300

    def __init__(self, ctx):
        super().__init__(ctx)
        self.sc = ScrollArea()
        self.grid = QtWidgets.QGridLayout(self.sc.inner)
        self.grid.setContentsMargins(0, 0, 4, 0)
        self.grid.setSpacing(8)
        self.count = Label("", 12, level=3)
        self.setLayout(vbox(hbox(Label("点击切换 · 中键或 × 关闭", 12, level=2), None, self.count), (self.sc, 1), spacing=8))
        self.timer = QtCore.QTimer(self, interval=2000, timeout=self.refresh)
        self._sig = None

    def refresh(self):
        wins = self.ctx.windows.list_windows()
        sig = tuple((w["hwnd"], w["title"], w.get("active")) for w in wins)
        if sig == self._sig:
            return
        self._sig = sig
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        cols = 3
        for i, w in enumerate(wins):
            c = WinCard(w)
            c.clicked.connect(lambda h=w["hwnd"]: self._activate(h))
            c.closed.connect(lambda h=w["hwnd"]: self._close(h))
            self.grid.addWidget(c, i // cols, i % cols)
        for k in range(cols):
            self.grid.setColumnStretch(k, 1)
        self.grid.setRowStretch(len(wins) // cols + 1, 1)
        self.count.setText(f"{len(wins)} 个窗口")
        rows = (len(wins) + cols - 1) // cols
        self.set_height(int(clamp(30 + rows * 62, 120, 330)))

    def _activate(self, hwnd):
        if self.island:
            self.island.collapse()
        QtCore.QTimer.singleShot(60, lambda: self.ctx.windows.activate(hwnd))

    def _close(self, hwnd):
        self.ctx.windows.close(hwnd)
        QtCore.QTimer.singleShot(400, self.refresh)

    def on_show(self):
        super().on_show()
        self._sig = None
        self.refresh()
        self.timer.start()

    def on_hide(self):
        super().on_hide()
        self.timer.stop()


# ======================================================================== 性能
class Meter(Card):
    def __init__(self, title: str, color: str, parent=None):
        super().__init__(parent, 18)
        self.t = Label(title, 12, W.DemiBold, level=2)
        self.v = Label("--", 22, W.DemiBold, num=True)
        self.v.setFixedHeight(30)
        self.sub = Label("", 10.5, level=3)
        self.spark = Sparkline(color=QtGui.QColor(color), fixed_max=100)
        self.spark.setFixedHeight(40)
        self.setLayout(vbox(hbox(self.t, None, self.sub), self.v, self.spark, spacing=0, margins=(12, 8, 12, 8)))


class PerfPage(Page):
    key, glyph, title, height = "perf", G.PULSE, "性能", 296
    # 展开形变约 420ms；让首屏数据在动画基本结束后再加载，避免阻塞动画。
    defer_show_ms = 0

    def __init__(self, ctx):
        super().__init__(ctx)
        self.cpu = Meter("CPU", "#4f8cff")
        self.gpu = Meter("GPU", "#bf5af2")
        self.mem = Meter("内存", "#30d158")
        self.net = Card(radius=18)
        self.net_up = Label("", 12, W.Medium, num=True)
        self.net_dn = Label("", 12, W.Medium, num=True)
        self.disk = Label("", 11, level=3, num=True)
        self.sp_up = Sparkline(color=QtGui.QColor("#ff9f0a"))
        self.sp_dn = Sparkline(color=QtGui.QColor("#64d2ff"))
        for s in (self.sp_up, self.sp_dn):
            s.setFixedHeight(28)
        self.net.setLayout(vbox(hbox(Label("网络", 12, W.DemiBold, level=2), None, self.disk),
                                hbox(self.net_up, (self.sp_up, 1), spacing=6),
                                hbox(self.net_dn, (self.sp_dn, 1), spacing=6), spacing=2, margins=(12, 8, 12, 8)))
        self.top = Label("", 11.5, level=2, wrap=True)
        self.top.setFixedHeight(84)
        topcard = Card(radius=18)
        topcard.setLayout(vbox(Label("占用最高", 12, W.DemiBold, level=2), self.top, spacing=2, margins=(12, 8, 12, 8)))
        self.setLayout(vbox(hbox(self.cpu, self.gpu, self.mem, spacing=8),
                            hbox((self.net, 3), (topcard, 2), spacing=8), spacing=8))
        self.ttimer = QtCore.QTimer(self, interval=3000, timeout=self._top)
        self._top_cache: list[dict] = []
        self._top_busy = False
        for l in (self.net_up, self.net_dn):
            l.setFixedWidth(84)

    def set_data(self, d: dict):
        if not self.active:
            return
        h = d.get("history") or {}
        self.cpu.v.setText(f"{d.get('cpu', 0):.0f}%")
        self.cpu.spark.set_values(h.get("cpu") or [])
        cores = d.get("cpu_per_core") or []
        self.cpu.sub.setText(f"{len(cores)} 线程" if cores else "")
        g = d.get("gpu")
        self.gpu.v.setText("--" if g is None else f"{g:.0f}%")
        self.gpu.spark.set_values([x for x in (h.get("gpu") or []) if x is not None])
        gm = d.get("gpu_mem")
        self.gpu.sub.setText(f"显存 {fmt_bytes(gm)}" if gm else "")
        self.mem.v.setText(f"{d.get('mem_pct', 0):.0f}%")
        self.mem.spark.set_values(h.get("mem") or [])
        self.mem.sub.setText(f"{fmt_bytes(d.get('mem_used', 0))} / {fmt_bytes(d.get('mem_total', 0))}")
        self.net_up.setText(f"↑ {fmt_bytes(d.get('net_up', 0), True)}")
        self.net_dn.setText(f"↓ {fmt_bytes(d.get('net_down', 0), True)}")
        self.sp_up.set_values(h.get("net_up") or [])
        self.sp_dn.set_values(h.get("net_down") or [])
        self.disk.setText(f"磁盘 读 {fmt_bytes(d.get('disk_r', 0), True)} · 写 {fmt_bytes(d.get('disk_w', 0), True)}")

    def _render_top(self, rows):
        if rows:
            self.top.setText("\n".join(
                f"{r['name'].removesuffix('.exe')[:18]:<18}  {r['cpu']:.1f}%  {fmt_bytes(r['mem'])}"
                for r in rows[:4]))
        elif not self.top.text():
            self.top.setText("正在后台采样…")

    def _top(self):
        if not self.active or self._top_busy:
            return
        self._top_busy = True

        def done(rows):
            self._top_busy = False
            if rows:
                self._top_cache = rows
                if self.active:
                    self._render_top(rows)

        def failed(_exc):
            self._top_busy = False

        run_bg(self.ctx.perf.top_processes, 4, on_done=done, on_error=failed)

    def on_show(self):
        super().on_show()
        self._render_top(self._top_cache)
        st = getattr(self.ctx.perf, "state", None)
        if st:
            self.set_data(st)
        self.ttimer.start()
        # 占用进程枚举较吃 GIL，等展开动画和内容渐显完成后再跑，首屏先用缓存。
        QtCore.QTimer.singleShot(600, lambda: self._top() if self.active else None)

    def on_hide(self):
        super().on_hide()
        self.ttimer.stop()
