# -*- coding: utf-8 -*-
"""控制中心：音频、亮度、无线设备与电源。"""
from __future__ import annotations

import re
import subprocess

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.bg import run_bg
from ...core.config import cfg
from ..signal_flow import protected
from ..theme import G, theme
from ..widgets import animate_popup, Card, Label, PillButton, Slider, Tile, hbox, vbox
from .base import Page

Qt = QtCore.Qt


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
    animate_popup(m)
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
    key, glyph, title, height = "ctl", G.SLIDERS, "控制", 286
    POWER_PLANS = [
        ("381b4222-f694-41f0-9685-ff5bb260df2e", "平衡"),
        ("8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", "高性能"),
        ("a1841308-3541-4fab-bc81-f71556f20b4a", "省电"),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.vol = Slider(G.VOLUME)
        self.bri = Slider(G.SUN)
        self.bri.setEnabled(False)
        self.bri.label = "检测中"
        self.vol.setAccessibleName("音量")
        self.bri.setAccessibleName("亮度")
        self.vol.moved.connect(self._set_vol)
        self.vol.icon_clicked.connect(lambda: ctx.audio.toggle_mute())
        self._brightness_id=None
        self.bri.moved.connect(lambda v:ctx.brightness.set(self._brightness_id,round(v*100)))
        self.bri.icon_clicked.connect(self._brightness_menu)
        self.wifi = Tile(G.WIFI, "WLAN")
        self.bt = Tile(G.BT, "蓝牙")
        self._radio = {}
        self.wifi.clicked.connect(lambda: self._toggle("wifi"))
        self.bt.clicked.connect(lambda: self._toggle("bt"))
        # 快捷条：截图 / 录屏 / 音频输出切换
        self.btn_shot = PillButton("截图", G.SNIP, height=26)
        self.btn_rec = PillButton("录屏", G.MONITOR, height=26)
        self.btn_rec.setToolTip("切换 Windows 游戏栏录屏 · 实际状态以游戏栏为准")
        self.out_btn = PillButton("输出设备", G.VOLUME, height=26)
        self.out_btn.setMaximumWidth(180)
        self.btn_shot.clicked.connect(self._screenshot)
        self.btn_rec.clicked.connect(self._toggle_record)
        self.out_btn.clicked.connect(self._out_menu)
        # 系统快捷：麦克风静音 / 电源模式 / 电源（全部带明确状态与确认）
        self.mic_btn = PillButton("麦克风：读取中", G.LIVE, height=30)
        self.mic_btn.clicked.connect(self._toggle_mic_mute)
        self.power_mode_btn = PillButton("电源模式：读取中", G.BOLT, height=30)
        self.power_mode_btn.clicked.connect(self._power_mode_menu)
        self.power_btn = PillButton("电源", G.POWER, height=30)
        self.power_btn.clicked.connect(self._power_menu)
        self._power_guid = ""
        self._power_name = "平衡"
        self._mic_muted = False
        sys_row = Card(radius=14)
        self._system_grid = QtWidgets.QGridLayout(sys_row)
        self._system_grid.setContentsMargins(8, 6, 8, 6)
        self._system_grid.setSpacing(6)
        self._system_grid.addWidget(self.mic_btn, 0, 0)
        self._system_grid.addWidget(self.power_mode_btn, 0, 1)
        self._system_grid.addWidget(self.power_btn, 0, 2)
        self._narrow = False
        self.kbd = Label("键盘状态检测中…", 11, level=2)
        self._kbd_timer = QtCore.QTimer(self, interval=500)
        self._kbd_timer.timeout.connect(self._update_kbd)
        # 对称、紧凑的分层布局：滑块双列 → 网络双卡 → 键盘条 → 系统条 → 快捷条
        self.kbd_bg = Card(radius=14)
        self.kbd_bg.setFixedHeight(34)
        self.kbd_bg.setLayout(hbox(self.kbd, spacing=0, margins=(12, 4, 12, 4)))
        quick = hbox((self.btn_shot, 1), (self.btn_rec, 1), None, self.out_btn, spacing=8)
        self._levels = hbox((self.vol, 1), (self.bri, 1), spacing=12)
        self.setLayout(vbox(
            self._levels,
            hbox((self.wifi, 1), (self.bt, 1), spacing=10),
            self.kbd_bg,
            sys_row,
            quick,
            spacing=8
        ))
        self._power_request = 0

    def adapt_width(self, width):
        narrow = width < 430
        if narrow != self._narrow:
            self._narrow = narrow
            self.height = 374 if narrow else 286
            self._levels.setDirection(QtWidgets.QBoxLayout.Direction.TopToBottom if narrow
                                      else QtWidgets.QBoxLayout.Direction.LeftToRight)
            self._system_grid.removeWidget(self.power_btn)
            if narrow:
                self._system_grid.addWidget(self.power_btn, 1, 0, 1, 2)
            else:
                self._system_grid.addWidget(self.power_btn, 0, 2)

    # ---------------- 麦克风 / 电源 ----------------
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
                    "sub": "系统输入设备", "orbit":"mic", "target":"ctl",
                    "body":"系统麦克风已静音" if self._mic_muted else "已解除静音 · 不代表正在采集",
                }, 2.6)
        except Exception:
            self.mic_btn.set_text("麦克风：不可用")
            self.mic_btn.setEnabled(False)

    def _refresh_power_mode(self):
        self._power_request += 1
        request = self._power_request

        def read_plan():
            return subprocess.check_output(["powercfg", "/getactivescheme"], timeout=4,
                                           creationflags=subprocess.CREATE_NO_WINDOW, text=True, errors="ignore")

        def done(out):
            if request == self._power_request:
                self._display_power_mode(out)

        run_bg(read_plan, on_done=done, on_error=lambda _exc: done(""))

    def _display_power_mode(self, out):
        if not out:
            self._power_guid = ""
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
        if not self.power_mode_btn.isEnabled():
            return
        previous = getattr(self,'_power_name','')
        self._power_request += 1
        self.power_mode_btn.setEnabled(False)
        self.power_mode_btn.set_text("正在切换…")

        def finish(ok):
            self.power_mode_btn.setEnabled(True)
            self._refresh_power_mode()
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.BOLT, "title": f"电源模式：{name}" if ok else "电源模式切换失败",
                                          "sub": (f'{previous} → {name}' if previous else '已切换系统电源方案') if ok else '请检查系统权限', "orbit":"power_mode",
                                          "target":"ctl", "tone":"success" if ok else "error"}, 2.6)

        run_bg(lambda: subprocess.check_call(["powercfg", "/setactive", guid], timeout=6,
                                              creationflags=subprocess.CREATE_NO_WINDOW),
               on_done=lambda _: finish(True), on_error=lambda _: finish(False))

    def _popup_control_menu(self, menu: QtWidgets.QMenu, pos=None):
        if self.island:
            self.island.locks.add("menu")
            menu.aboutToHide.connect(lambda m=menu: self.island.locks.discard("menu"))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(pos if pos is not None else QtGui.QCursor.pos())

    def _power_mode_menu(self):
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
        m.aboutToHide.connect(m.deleteLater)
        m.popup(QtGui.QCursor.pos())

    def _set_output(self, dev_id, name):
        ok = self.ctx.audio.set_output(dev_id)
        if ok:
            self.out_btn.set_text(f"输出：{name[:10]}")
        if not ok and self.ctx.island:
            self.ctx.island.activity(dict(glyph=G.VOLUME,title='切换输出失败',body=name,orbit='audio',
                                          target='ctl',tone='error'),3.)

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
            path = os.path.join(folder, time.strftime("Shot_%Y%m%d_%H%M%S")+f'_{time.time_ns()%1000000000:09d}.png')
            if pm.isNull() or not pm.save(path, "PNG"):
                raise OSError('无法保存截图，请检查图片目录')
            if hasattr(self.ctx,'hub'):
                self.ctx.hub.own_shot = time.monotonic()
            QtWidgets.QApplication.clipboard().setPixmap(pm)
            if self.ctx.island:
                preview = cfg.get('signals.thumbnail',False) and not protected(self.ctx.island.compact.privacy)
                image = pm.scaled(180,57,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation) if preview else None
                if cfg.get('hub.capture_prompt',True) and not protected(self.ctx.island.compact.privacy):
                    from ..floaters import image_actions
                    image_actions(self.ctx.island,path,f'截图已保存 · {pm.width()} × {pm.height()}',image)
                    return
                self.ctx.island.activity(dict(glyph=G.IMAGE,title='截图完成',orbit='capture',target='ctl',
                    body=f'{os.path.basename(path)} · {pm.width()} × {pm.height()}',image=image,payload=path,
                    actions=(('复制图片','copy_image'),('打开目录','folder'))), 3.2)
        except Exception as e:
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.IMAGE, "title": "截图失败", "sub": str(e)[:40],"orbit":"error","tone":"error","target":"ctl"}, 3.2)

    def _toggle_record(self):
        try:
            import ctypes
            u = ctypes.windll.user32
            keys = (0x5B, 0x12, 0x52)  # Win + Alt + R（Windows 游戏栏录屏）
            pressed=[]
            try:
                for vk in keys:
                    u.keybd_event(vk,0,0,0)
                    pressed.append(vk)
            finally:
                for vk in reversed(pressed):
                    u.keybd_event(vk,0,2,0)
            # 游戏栏没有向本程序返回成功状态。快捷键发送不是录制成功的证据。
            if self.ctx.island:
                self.ctx.island.activity(dict(glyph=G.MONITOR,title='录屏控制',orbit='record',target='ctl',
                                              body='已发送切换请求，请以游戏栏状态为准'),3.2)
        except Exception:
            if self.ctx.island:
                self.ctx.island.activity(dict(glyph=G.MONITOR,title='无法切换录屏',orbit='error',tone='error',
                                              body='请检查 Windows 游戏栏是否可用。',target='ctl'),4.)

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
        self.ctx.audio.queue_volume(v)

    # --- 数据 ---
    def set_volume(self, v: float, muted: bool):
        self.vol.glyph = G.MUTE if muted else (G.VOLUME_LOW if v < 0.34 else G.VOLUME)
        self.vol.label = "静音" if muted else ""
        self.vol.set_value(v)

    def _brightness_menu(self):
        screens=[m for m in self.ctx.brightness.monitors if m.get('brightness') is not None]
        if not screens:return
        menu=styled_menu(self)
        def choose(key):
            self._brightness_id=key
            self.set_brightness(self.ctx.brightness.monitors)
        for key,name in [(None,'全部显示器')]+[(m['id'],m.get('name') or str(j+1)) for j,m in enumerate(screens)]:
            menu.addAction(('✓  ' if key==self._brightness_id else '')+name).triggered.connect(lambda _,k=key:choose(k))
        self._popup_control_menu(menu)

    def set_brightness(self, mons: list):
        selected=[m for m in (mons or []) if m.get('id')==self._brightness_id and m.get('brightness') is not None]
        if self._brightness_id is not None and selected:mons=selected
        elif not self.bri.dragging:self._brightness_id=None
        self.bri.setEnabled(any(m.get("brightness") is not None for m in mons or []))
        self.bri.setVisible(self.bri.isEnabled() or not cfg.get('public.hide_brightness'))
        label=selected[0].get('name','当前显示器') if selected else '全部显示器'
        self.bri.setToolTip(f'{label} · 点击太阳选择显示器' if self.bri.isEnabled() else '当前显示器没有报告可用的硬件亮度接口')
        if not self.bri.isEnabled():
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

    def on_show(self):
        super().on_show()
        self._update_kbd()
        self._kbd_timer.start()

    def on_settled(self):
        self._refresh_mic_mute(silent=True)
        self._refresh_power_mode()
        self.ctx.brightness.refresh()
        self.ctx.radio.refresh()

    def on_hide(self):
        self._kbd_timer.stop()
        super().on_hide()
