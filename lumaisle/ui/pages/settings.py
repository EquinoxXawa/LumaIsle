# -*- coding: utf-8 -*-
"""刘海屏内控制中心：替代原来的右键菜单和长列表设置页。"""
from __future__ import annotations

import time
from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import cfg
from ...services.privacy import friendly_app
from ..compact import LYRIC_SIZE_DEFAULT, LYRIC_SIZE_MAX, LYRIC_SIZE_MIN
from ..theme import G, W, THEME_NAMES, theme
from ..widgets import Card, Label, PillButton, Slider, hbox, vbox
from .base import Page


class SettingsPage(Page):
    key, glyph, title, height = "settings", G.GEAR, "设置", 520

    def __init__(self, ctx):
        super().__init__(ctx)
        self._tab = 0
        self._page_btns: dict[str, PillButton] = {}
        self._togglers: dict[str, tuple[PillButton, callable]] = {}
        self._values: dict[str, Label] = {}
        self._tab_buttons: list[PillButton] = []
        self._stack = QtWidgets.QStackedWidget()
        self._stack.setFixedHeight(420)

        self._tabbar = hbox()
        self._tab_names = ["外观", "收起", "歌词", "隐私", "页面", "高级"]
        for i, name in enumerate(self._tab_names):
            b = PillButton(name, height=28)
            b.clicked.connect(lambda idx=i: self.set_tab(idx))
            self._tab_buttons.append(b)
            self._tabbar.addWidget(b)
        self._tabbar.addStretch(1)
        self._stack.addWidget(self._build_appearance())
        self._stack.addWidget(self._build_compact())
        self._stack.addWidget(self._build_lyrics())
        self._stack.addWidget(self._build_privacy())
        self._stack.addWidget(self._build_pages())
        self._stack.addWidget(self._build_advanced())
        self.setLayout(vbox(self._tabbar, self._stack, spacing=8, margins=(4, 2, 4, 2)))

    # ---------------- helpers ----------------
    def _row(self, title: str, right: QtWidgets.QWidget):
        card = Card(radius=14)
        card.setLayout(hbox(Label(title, 11.5, W.DemiBold), None, right,
                            spacing=8, margins=(12, 4, 10, 4)))
        return card

    def _btn(self, text: str, click, height: int = 26) -> PillButton:
        b = PillButton(text, height=height)
        b.clicked.connect(click)
        return b

    def _value(self, key: str) -> Label:
        l = Label("", 10.5, level=2)
        self._values[key] = l
        return l

    def _toggle_row(self, key: str, title: str, getter, setter) -> Card:
        btn = PillButton("关", height=26)
        btn.clicked.connect(lambda k=key, g=getter, s=setter: self._toggle_value(k, g, s))
        self._togglers[key] = (btn, lambda: bool(getter()))
        return self._row(title, btn)

    def _toggle_value(self, key, getter, setter):
        setter(not bool(getter()))
        self.refresh()

    # ---------------- pages ----------------
    def _build_appearance(self):
        w = QtWidgets.QWidget()
        self.b_theme = self._btn("切换", self._cycle_theme)
        self.v_theme = Label("", 10.5, level=2)
        self.glass_slider = Slider(G.EYE, height=28)
        self.glass_val = Label("", 10.5, level=2, num=True)
        self.glass_slider.moved.connect(lambda v: self._set_glass_opacity(v, False))
        self.glass_slider.released.connect(lambda v: self._set_glass_opacity(v, True))
        row_glass = Card(radius=14)
        row_glass.setLayout(hbox(Label("半透明玻璃", 11.5, W.DemiBold), (self.glass_slider, 1),
                                 self.glass_val, spacing=8, margins=(12, 4, 10, 4)))
        self.b_shape = self._btn("切换", self._cycle_shape)
        self.v_shape = Label("", 10.5, level=2)
        self.b_mode = self._btn("切换", self._cycle_mode)
        self.v_mode = Label("", 10.5, level=2)
        self.b_center = self._btn("居中", self._center_now)
        rows = [
            self._row("主题", hbox(self.v_theme, self.b_theme, spacing=8)),
            row_glass,
            self._row("收起形态", hbox(self.v_shape, self.b_shape, spacing=8)),
            self._row("展开方式", hbox(self.v_mode, self.b_mode, spacing=8)),
            self._row("位置", hbox(Label("沿当前吸附边居中", 10.5, level=3), self.b_center, spacing=8)),
            self._toggle_row("lock_drag", "不可拖动",
                             lambda: not bool(self._isl().draggable()) if self._isl() else False,
                             lambda v: self._isl() and self._isl().set_draggable(not v)),
            self._toggle_row("edge_strip", "收起时显示极简细边",
                             lambda: bool(getattr(self._isl(), "edge_strip", False)),
                             lambda v: self._isl() and self._isl().set_edge_strip(v)),
            self._toggle_row("passthrough", "可穿透",
                             lambda: bool(self._isl() and self._isl().passthrough()),
                             lambda v: self._isl() and self._isl().set_passthrough(v)),
            self._toggle_row("capture", "参与截图",
                             lambda: bool(self._isl() and self._isl().capture_visible()),
                             lambda v: self._isl() and self._isl().set_capture_visible(v)),
        ]
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    def _build_lyrics(self):
        w = QtWidgets.QWidget()
        self.lyric_slider = Slider(G.TRANSLATE, height=28)
        self.lyric_val = Label("", 10.5, level=2, num=True)
        self.lyric_slider.moved.connect(lambda v: self._set_lyric_size(v, False))
        self.lyric_slider.released.connect(lambda v: self._set_lyric_size(v, True))
        row_size = Card(radius=14)
        row_size.setLayout(hbox(Label("歌词字号", 11.5, W.DemiBold), (self.lyric_slider, 1), self.lyric_val,
                                spacing=8, margins=(12, 4, 10, 4)))
        btn_minus = self._btn("提前 0.5s", lambda: self._add_lyric_offset(-500))
        btn_plus = self._btn("延后 0.5s", lambda: self._add_lyric_offset(500))
        self.v_offset = Label("", 10.5, level=2, num=True)
        rows = [
            row_size,
            self._toggle_row("lyric_translation", "显示歌词翻译",
                             lambda: bool(cfg.get("media.lyric_translation", True)),
                             lambda v: self._set_lyric_opt("lyric_translation", v)),
            self._toggle_row("lyric_karaoke", "歌词卡拉OK跟随",
                             lambda: bool(cfg.get("media.lyric_karaoke", True)),
                             lambda v: self._set_lyric_opt("lyric_karaoke", v)),
            self._row("歌词时间偏移", hbox(self.v_offset, btn_minus, btn_plus, spacing=6)),
            self._row("提示", Label("当前歌词字号与偏移会实时保存到 config.json", 10.5, level=3)),
        ]
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    def _build_compact(self):
        w = QtWidgets.QWidget()
        self.v_idle = Label("", 10.5, level=2)
        self.b_idle = self._btn("切换", lambda: self._cycle_scene("idle_scene", ["both", "clock", "pet"]))
        self.v_cycle = Label("", 10.5, level=2, num=True)
        self.b_cycle = self._btn("切换", lambda: self._cycle_scene("auto_cycle_s", [15, 30, 60, 120]))
        self.v_manual = Label("", 10.5, level=2, num=True)
        self.b_manual = self._btn("切换", lambda: self._cycle_scene("manual_hold_s", [10, 30, 60, 120]))
        self.v_pause = Label("", 10.5, level=2, num=True)
        self.b_pause = self._btn("切换", lambda: self._cycle_scene("music_pause_hold_s", [0, 3, 5, 8, 15]))
        self.v_scene = Label("", 10.5, level=2)
        rows = [
            self._toggle_row("auto_scene", "自动场景切换",
                             lambda: bool(cfg.get("island.auto_scene", True)),
                             lambda v: self._set_scene_toggle("auto_scene", v)),
            self._row("空闲显示", hbox(self.v_idle, self.b_idle, spacing=8)),
            self._row("空闲轮换间隔", hbox(self.v_cycle, self.b_cycle, spacing=8)),
            self._row("手动覆盖保留", hbox(self.v_manual, self.b_manual, spacing=8)),
            self._row("音乐暂停后保留", hbox(self.v_pause, self.b_pause, spacing=8)),
            self._row("当前收起场景", self.v_scene),
            self._row("提示", Label("优先级：隐私警示 > 音乐歌词 > 临时通知 > 空闲场景", 10, level=3)),
        ]
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    def _set_scene_toggle(self, key: str, val: bool):
        cfg.set(f"island.{key}", bool(val))
        fn = getattr(self.ctx, "apply_scene_options", None)
        if fn:
            fn()
        self.refresh()

    def _cycle_scene(self, key: str, vals: list):
        cur = cfg.get(f"island.{key}", vals[0])
        try:
            cur = type(vals[0])(cur)
        except (TypeError, ValueError):
            pass
        cfg.set(f"island.{key}", vals[(vals.index(cur) + 1) % len(vals)] if cur in vals else vals[0])
        fn = getattr(self.ctx, "apply_scene_options", None)
        if fn:
            fn()
        self.refresh()

    def _build_privacy(self):
        w = QtWidgets.QWidget()
        rows = []
        for key, title in (("sound", "隐私提示音"), ("popup", "隐私警示弹窗"),
                           ("indicator", "胶囊隐私指示灯"), ("flash", "隐私呼吸警示框")):
            rows.append(self._row_priv_toggle(key, title))
        self.b_duration = self._btn("切换", self._cycle_duration)
        self.v_duration = Label("", 10.5, level=2, num=True)
        rows.append(self._row("警示展示时长", hbox(self.v_duration, self.b_duration, spacing=8)))
        self.privacy_status = Label("当前：未占用", 10.5, level=2)
        rows.append(self._row("当前设备状态", self.privacy_status))
        self.privacy_history = Label("近 24 小时：暂无设备访问记录", 10, level=3, wrap=True)
        rows.append(self._row("隐私访问记录", self.privacy_history))
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    def _row_priv_toggle(self, key, title):
        cfg_key = f"privacy.{key}"
        btn = PillButton("开", height=26)
        btn.clicked.connect(lambda k=cfg_key: self._toggle_cfg(k))
        self._togglers[f"privacy_{key}"] = (btn, lambda k=cfg_key: bool(cfg.get(k, True)))
        return self._row(title, btn)

    def _build_pages(self):
        w = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        keys = []
        for pg in getattr(self.ctx, "pages", {}).values():
            if pg.key in ("home", "settings", "privacy_notice"):
                continue
            keys.append((pg.key, pg.title))
        for i, (key, title) in enumerate(keys):
            b = PillButton(title, height=30)
            b.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda k=key: self._toggle_page(k))
            self._page_btns[key] = b
            grid.addWidget(b, i // 2, i % 2)
        holder = QtWidgets.QWidget()
        holder.setLayout(grid)
        w.setLayout(vbox(Label("显示页面", 11.5, W.DemiBold), holder, None,
                         spacing=5, margins=(2, 2, 2, 2)))
        return w

    def _build_advanced(self):
        w = QtWidgets.QWidget()
        self.lifecycle_status = Label("服务状态：读取中…", 10.5, level=2, wrap=True)
        rows = [
            self._row("后台服务状态", self.lifecycle_status),
            self._row("编辑配置文件", self._btn("打开", self._open_config)),
            self._row("重新加载配置", self._btn("重新加载", self._reload)),
            self._row("打开数据目录", self._btn("打开", self._open_data)),
            self._toggle_row("autostart", "开机自启",
                             lambda: bool(getattr(self.ctx, "autostart_enabled", lambda: False)()),
                             lambda v: getattr(self.ctx, "set_autostart", lambda: None)()),
            self._row("退出 LumaIsle", self._btn("退出", self._quit)),
                self._row("关于", Label("LumaIsle · 光屿桌面控制中心\n参考 BrimDeck (Apache-2.0) 视觉结构", 10, level=3)),
        ]
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    # ---------------- callbacks ----------------
    def _isl(self):
        return getattr(self.ctx, "island", None)

    def set_tab(self, idx: int):
        self._tab = max(0, min(len(self._tab_names) - 1, int(idx)))
        self._stack.setCurrentIndex(self._tab)
        for i, b in enumerate(self._tab_buttons):
            b.set_text(("● " if i == self._tab else "  ") + self._tab_names[i])
        self.refresh()

    def _cycle_theme(self):
        modes = [m for m, _ in THEME_NAMES]
        cur = cfg.get("island.theme", "auto")
        nxt = modes[(modes.index(cur) + 1) % len(modes)] if cur in modes else modes[0]
        cfg.set("island.theme", nxt)
        theme.set_mode(nxt)
        self.refresh()

    def _cycle_shape(self):
        isl = self._isl()
        if isl is None:
            return
        shapes = ["notch", "capsule", "indicator"]
        cur = getattr(isl, "shape", "notch")
        isl.set_shape(shapes[(shapes.index(cur) + 1) % 3], True)
        self.refresh()

    def _cycle_mode(self):
        isl = self._isl()
        if isl is None:
            return
        modes = ["hover", "always", "never"]
        cur = isl.expand_mode()
        isl.set_expand_mode(modes[(modes.index(cur) + 1) % 3])
        self.refresh()

    def _center_now(self):
        isl = self._isl()
        if isl is not None:
            isl.center_on_edge()
        self.refresh()

    def _toggle_cfg(self, key: str):
        cfg.set(key, not bool(cfg.get(key, True)))
        self.refresh()

    def _cycle_duration(self):
        vals = [3000, 5200, 8000]
        cur = int(cfg.get("privacy.duration_ms", 5200) or 5200)
        cfg.set("privacy.duration_ms", vals[(vals.index(cur) + 1) % len(vals)] if cur in vals else vals[1])
        self.refresh()

    def _toggle_page(self, key: str):
        isl = self._isl()
        enabled = key in isl.nav.keys() if isl is not None else False
        fn = getattr(self.ctx, "set_page_enabled", None)
        if fn:
            fn(key, not enabled)
        self.refresh()

    def _lyric_px(self, v: float) -> int:
        return int(round(LYRIC_SIZE_MIN + (LYRIC_SIZE_MAX - LYRIC_SIZE_MIN) * max(0.0, min(1.0, float(v)))))

    def _set_lyric_size(self, v: float, save: bool):
        fn = getattr(self.ctx, "set_lyric_size", None)
        if fn:
            fn(self._lyric_px(v), save)
        self.refresh()

    def _set_glass_opacity(self, v: float, save: bool):
        val = round(0.25 + 0.75 * max(0.0, min(1.0, float(v))), 3)
        cfg.set("island.glass_opacity", val, save=save)
        self.glass_val.setText(f"{int(val * 100 + 0.5)}%")
        isl = self._isl()
        if isl is not None:
            isl.update()

    def _set_lyric_opt(self, key: str, val: bool):
        cfg.set(f"media.{key}", bool(val))
        fn = getattr(self.ctx, "apply_lyric_options", None)
        if fn:
            fn(cfg.get("media.lyric_offset_ms", 0), cfg.get("media.lyric_translation", True),
               cfg.get("media.lyric_karaoke", True), save=False)
        self.refresh()

    def _add_lyric_offset(self, delta: int):
        cur = int(cfg.get("media.lyric_offset_ms", 0) or 0)
        cfg.set("media.lyric_offset_ms", cur + delta)
        fn = getattr(self.ctx, "apply_lyric_options", None)
        if fn:
            fn(cfg.get("media.lyric_offset_ms", 0), cfg.get("media.lyric_translation", True),
               cfg.get("media.lyric_karaoke", True), save=False)
        self.refresh()

    def _open_config(self):
        fn = getattr(self.ctx, "open_config", None)
        if fn:
            fn()

    def _open_data(self):
        fn = getattr(self.ctx, "open_data_dir", None)
        if fn:
            fn()

    def _reload(self):
        fn = getattr(self.ctx, "reload_cfg", None)
        if fn:
            fn()
        self.refresh()

    def _quit(self):
        fn = getattr(self.ctx, "quit_app", None)
        if fn:
            fn()

    def refresh(self):
        isl = self._isl()
        # appearance values
        mode_names = dict(THEME_NAMES)
        if hasattr(self, "v_theme"):
            self.v_theme.setText(mode_names.get(cfg.get("island.theme", "auto"), "自动"))
            if hasattr(self, "glass_slider"):
                gv = max(0.25, min(1.0, float(cfg.get("island.glass_opacity", 1.0) or 1.0)))
                if not self.glass_slider.dragging:
                    self.glass_slider.set_value((gv - 0.25) / 0.75, animate=False)
                self.glass_val.setText(f"{int(gv * 100 + 0.5)}%")
            self.v_shape.setText({"notch": "顶部刘海", "capsule": "悬浮胶囊", "indicator": "极简指示条"}.get(getattr(isl, "shape", "notch"), "顶部刘海"))
            self.v_mode.setText({"hover": "悬停展开", "always": "常驻展开", "never": "长关"}.get(isl.expand_mode() if isl else "hover", "悬停展开"))
        # togglers
        for key, (btn, getter) in self._togglers.items():
            try:
                btn.set_text("开" if getter() else "关")
            except Exception:
                pass
        # lyrics
        if hasattr(self, "lyric_slider"):
            px = getattr(self.ctx, "lyric_px", lambda: cfg.get("media.lyric_size", LYRIC_SIZE_DEFAULT))()
            px = max(LYRIC_SIZE_MIN, min(LYRIC_SIZE_MAX, int(px)))
            unit = (px - LYRIC_SIZE_MIN) / max(1, LYRIC_SIZE_MAX - LYRIC_SIZE_MIN)
            if not self.lyric_slider.dragging:
                self.lyric_slider.set_value(unit, animate=False)
            self.lyric_val.setText(f"{px}px")
            off = int(cfg.get("media.lyric_offset_ms", 0) or 0) / 1000.0
            self.v_offset.setText(f"{off:+.1f}s")
        if hasattr(self, "v_duration"):
            ms = int(cfg.get("privacy.duration_ms", 5200) or 5200)
            self.v_duration.setText(f"{ms / 1000:.1f}s")
            items = list(getattr(getattr(self.ctx, "privacy", None), "items", []) or [])
            if items:
                names = "、".join(dict.fromkeys(f"{x.get('device')}（{friendly_app(x.get('app'))}）" for x in items))
                self.privacy_status.setText("正在使用：" + names)
            else:
                self.privacy_status.setText("当前：未占用")
            hist = list(getattr(getattr(self.ctx, "privacy", None), "history", []) or [])
            if hist:
                parts = []
                for x in hist[-4:][::-1]:
                    try:
                        ts = time.strftime("%H:%M:%S", time.localtime(float(x.get("ts") or 0)))
                    except Exception:
                        ts = "--:--:--"
                    ev = "开始" if x.get("event") == "start" else "结束"
                    parts.append(f"{ts} {x.get('device') or x.get('kind')} {ev} {friendly_app(x.get('app'))}")
                self.privacy_history.setText("近 24 小时：" + "；".join(parts))
            else:
                self.privacy_history.setText("近 24 小时：暂无设备访问记录")
        if hasattr(self, "v_idle"):
            idle = cfg.get("island.idle_scene", "both")
            self.v_idle.setText({"both": "自动轮换时间/小脸", "clock": "时钟", "pet": "小脸"}.get(idle, "自动轮换时间/小脸"))
            cyc = int(cfg.get("island.auto_cycle_s", 30) or 0)
            self.v_cycle.setText(f"{cyc} 秒" if cyc > 0 else "不轮换")
            hold = int(cfg.get("island.manual_hold_s", 30) or 0)
            self.v_manual.setText(f"{hold} 秒" if hold > 0 else "仅当前场景")
            pause = int(cfg.get("island.music_pause_hold_s", 8) or 0)
            self.v_pause.setText(f"{pause} 秒" if pause > 0 else "立即回落")
            compact = getattr(isl, "compact", None)
            view = getattr(compact, "view", "clock")
            self.v_scene.setText({"clock": "时间", "pet": "小脸", "music": "歌词", "monitor": "系统监控"}.get(view, view))
        if hasattr(self, "lifecycle_status"):
            mgr = getattr(self.ctx, "lifecycle", None)
            snap = list(mgr.snapshot()) if mgr is not None else []
            if snap:
                bad = [x["name"] for x in snap if x.get("status") in ("failed", "stopped", "degraded")]
                text = " · ".join(
                    f"{x['name']}:{x.get('status')}{'(暂停)' if x.get('paused') else ''}" for x in snap)
                if bad:
                    text = "异常：" + "、".join(bad) + " · " + text
                self.lifecycle_status.setText(text)
            else:
                self.lifecycle_status.setText("服务状态：未接入")
        # page buttons
        for key, btn in self._page_btns.items():
            enabled = isl is not None and key in isl.nav.keys()
            title = next((pg.title for pg in getattr(self.ctx, "pages", {}).values() if pg.key == key), key)
            btn.set_text(("✓  " if enabled else "○  ") + title)

    def on_show(self):
        super().on_show()
        self.set_tab(self._tab)
