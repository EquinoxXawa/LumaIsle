# -*- coding: utf-8 -*-
"""刘海屏内控制中心：替代原来的右键菜单和长列表设置页。"""
from __future__ import annotations

import time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import cfg
from ...core.version import APP_VERSION, RELEASES_URL
from ...services.privacy import friendly_app
from ..compact import LYRIC_SIZE_DEFAULT, LYRIC_SIZE_MAX, LYRIC_SIZE_MIN
from ..theme import G, W, THEME_NAMES, theme
from ..widgets import Card, FlatRow, Label, LineEdit, PillButton, ScrollArea, Slider, hbox, vbox
from .base import Page


class HotkeyDialog(QtWidgets.QDialog):
    """录制新的全局快捷键；必须有修饰键 + 主键。"""

    def __init__(self, parent, title: str, current: str = ""):
        super().__init__(parent)
        self.setWindowTitle("设置快捷键")
        self.setModal(True)
        self.setMinimumWidth(360)
        self.chord = ""
        self.setStyleSheet("QDialog{background:#151a28;color:#e8eefc}QLabel{color:#e8eefc;font-size:13px}")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.addWidget(QtWidgets.QLabel(f"{title} · 当前：{current or '未设置'}"))
        tip = QtWidgets.QLabel("请按下新的快捷键（至少包含 Ctrl / Alt / Shift 之一），按 Esc 取消。")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.preview = QtWidgets.QLabel("等待按键…")
        self.preview.setStyleSheet("font-size:18px;font-weight:600;color:#9ec5ff;padding:8px 0")
        lay.addWidget(self.preview)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        cancel = QtWidgets.QPushButton("取消")
        cancel.clicked.connect(self.reject)
        ok = QtWidgets.QPushButton("确定")
        ok.clicked.connect(self._accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)

    @staticmethod
    def chord_from_event(event) -> str:
        key = event.key()
        mods = event.modifiers()
        key_name = {
            QtCore.Qt.Key.Key_Control: "Ctrl",
            QtCore.Qt.Key.Key_Shift: "Shift",
            QtCore.Qt.Key.Key_Alt: "Alt",
            QtCore.Qt.Key.Key_Meta: "Win",
        }.get(key)
        if key_name:
            return ""
        if key in (QtCore.Qt.Key.Key_Escape,):
            return ""
        parts = []
        if mods & QtCore.Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & QtCore.Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & QtCore.Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if mods & QtCore.Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")
        if not parts:
            return ""
        text = event.text().strip()
        if not text or len(text) > 1:
            text = {
                QtCore.Qt.Key.Key_Space: "Space",
                QtCore.Qt.Key.Key_Return: "Enter",
                QtCore.Qt.Key.Key_Enter: "Enter",
                QtCore.Qt.Key.Key_Tab: "Tab",
                QtCore.Qt.Key.Key_Backspace: "Backspace",
                QtCore.Qt.Key.Key_Delete: "Delete",
                QtCore.Qt.Key.Key_Insert: "Insert",
                QtCore.Qt.Key.Key_Home: "Home",
                QtCore.Qt.Key.Key_End: "End",
                QtCore.Qt.Key.Key_PageUp: "PageUp",
                QtCore.Qt.Key.Key_PageDown: "PageDown",
            }.get(key)
            if not text:
                if QtCore.Qt.Key.Key_F1 <= key <= QtCore.Qt.Key.Key_F24:
                    text = f"F{key - QtCore.Qt.Key.Key_F1 + 1}"
                else:
                    return ""
        parts.append(text.upper() if len(text) == 1 else text)
        return "+".join(parts)

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.reject()
            return
        chord = self.chord_from_event(event)
        if chord:
            self.chord = chord
            self.preview.setText(chord)
        event.accept()

    def _accept(self):
        if not self.chord:
            self.preview.setText("请先按下一个有效的快捷键组合")
            return
        self.accept()


class SettingsPage(Page):
    key, glyph, title, height = "settings", G.GEAR, "设置", 580

    def __init__(self, ctx):
        super().__init__(ctx)
        self._tab = 0
        self._page_btns: dict[str, PillButton] = {}
        self._togglers: dict[str, tuple[PillButton, callable]] = {}
        self._values: dict[str, Label] = {}
        self._tab_buttons: list[PillButton] = []
        self._filter_rows: list[tuple[QtWidgets.QWidget, str]] = []
        self._hotkey_labels: dict[str, Label] = {}
        self._reset_armed_until = 0.0
        self._setting_note_text = ""
        self._stack = QtWidgets.QStackedWidget()
        self._stack.setFixedHeight(460)
        self.search = LineEdit("搜索当前分类的设置项…")
        self.search.textChanged.connect(self._apply_filter)

        self._tabbar = hbox()
        self._tab_names = ["外观", "收起", "歌词", "隐私", "页面", "更新", "高级"]
        for i, name in enumerate(self._tab_names):
            b = PillButton(name, height=28)
            b.clicked.connect(lambda idx=i: self.set_tab(idx))
            self._tab_buttons.append(b)
            self._tabbar.addWidget(b)
        self._tabbar.addStretch(1)
        self._stack.addWidget(self._wrap_scroll(self._build_appearance()))
        self._stack.addWidget(self._wrap_scroll(self._build_compact()))
        self._stack.addWidget(self._wrap_scroll(self._build_lyrics()))
        self._stack.addWidget(self._wrap_scroll(self._build_privacy()))
        self._stack.addWidget(self._wrap_scroll(self._build_pages()))
        self._stack.addWidget(self._wrap_scroll(self._build_update()))
        self._stack.addWidget(self._wrap_scroll(self._build_advanced()))
        self.setLayout(vbox(self.search, self._tabbar, self._stack, spacing=8, margins=(4, 2, 4, 2)))
        for i, b in enumerate(self._tab_buttons):
            b.set_primary(i == 0)

    # ---------------- helpers ----------------
    def _row(self, title: str, right: QtWidgets.QWidget):
        card = FlatRow()
        card.setLayout(hbox(Label(title, 11.5, W.DemiBold), None, right,
                            spacing=8, margins=(14, 6, 12, 6)))
        self._filter_rows.append((card, title))
        return card

    @staticmethod
    def _wrap_scroll(inner: QtWidgets.QWidget) -> ScrollArea:
        sa = ScrollArea()
        inner.setContentsMargins(0, 0, 0, 0)
        sa.inner.setLayout(vbox(inner, None, spacing=0, margins=(0, 0, 2, 0)))
        return sa

    def _apply_filter(self, text: str = ""):
        q = str(text or "").strip().lower()
        for card, title in self._filter_rows:
            try:
                card.setVisible((not q) or (q in title.lower()))
            except RuntimeError:
                pass

    def _note(self, text: str):
        self._setting_note_text = str(text or "")
        if hasattr(self, "setting_note"):
            self.setting_note.setText(self._setting_note_text)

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
        row_glass = FlatRow()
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
        row_size = FlatRow()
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
        self.v_mail_duration = Label("", 10.5, level=2, num=True)
        self.b_mail_duration = self._btn("切换", lambda: self._cycle_notice_duration("mail.notice_duration_ms"))
        rows.append(self._row("邮件提醒时长", hbox(self.v_mail_duration, self.b_mail_duration, spacing=8)))
        self.v_agent_duration = Label("", 10.5, level=2, num=True)
        self.b_agent_duration = self._btn("切换", lambda: self._cycle_notice_duration("agents.notice_duration_ms"))
        rows.append(self._row("Agent 提醒时长", hbox(self.v_agent_duration, self.b_agent_duration, spacing=8)))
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
            if pg.key in ("home", "settings", "privacy_notice", "proxy_notice", "mail_notice", "agent_notice"):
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
        self.b_retry_services = self._btn("重试异常服务", self._retry_services)
        svc = FlatRow()
        svc.setLayout(vbox(Label("后台服务状态", 11.5, W.DemiBold), self.lifecycle_status,
                           hbox(None, self.b_retry_services), spacing=6, margins=(12, 8, 10, 8)))
        self._filter_rows.append((svc, "后台服务状态 服务"))
        hotkeys = []
        for key, title in (("toggle", "显示/隐藏灵动岛"), ("translate", "翻译剪贴板"),
                           ("clipboard", "打开剪贴板页")):
            lbl = Label("读取中…", 10.5, level=2, num=True)
            self._hotkey_labels[key] = lbl
            hotkeys.append(self._row(f"全局快捷键 · {title}",
                                     hbox(lbl, self._btn("设置", lambda k=key, t=title: self._edit_hotkey(k, t)),
                                          spacing=8)))
        self.setting_note = Label("", 10.5, level=2, wrap=True)
        self.b_reset_config = self._btn("恢复默认", self._reset_config)
        rows = [
            svc,
            *hotkeys,
            self._row("导出配置", self._btn("导出…", self._export_config)),
            self._row("导入配置", self._btn("导入…", self._import_config)),
            self._row("恢复默认配置", self.b_reset_config),
            self._row("配置操作状态", self.setting_note),
            self._row("编辑配置文件", self._btn("打开", self._open_config)),
            self._row("重新加载配置", self._btn("重新加载", self._reload)),
            self._row("打开数据目录", self._btn("打开", self._open_data)),
            self._toggle_row("autostart", "开机自启",
                             lambda: bool(getattr(self.ctx, "autostart_enabled", lambda: False)()),
                             lambda v: getattr(self.ctx, "set_autostart", lambda: None)()),
            self._row("退出 LumaIsle", self._btn("退出", self._quit)),
            self._about_block(),
        ]
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    def _about_block(self):
        about = Label(
            "LumaIsle · 光屿桌面控制中心\n"
            "作者：EquinoxX（GitHub：EquinoxXawa）\n"
            "开源协议：Apache-2.0 · 参考 BrimDeck (Apache-2.0) 视觉结构与交互理念",
            10, level=3, wrap=True)
        box = FlatRow()
        box.setLayout(vbox(Label("关于", 11.5, W.DemiBold), about,
                           spacing=6, margins=(12, 8, 10, 8)))
        self._filter_rows.append((box, "关于 作者 版本 协议 Apache"))
        return box

    def _build_update(self):
        """更新设置全部放在刘海屏内；更新时后台静默安装，不再弹出独立窗口。"""
        w = QtWidgets.QWidget()
        self.v_version = Label(f"当前版本 v{APP_VERSION}", 10.5, level=2, num=True)
        self.update_status = Label("尚未检查更新", 10.5, level=2, wrap=True)
        self.update_prog = QtWidgets.QProgressBar()
        self.update_prog.setFixedHeight(4)
        self.update_prog.setTextVisible(False)
        self.update_prog.setRange(0, 100)
        self.update_prog.hide()
        self.update_prog.setStyleSheet(
            "QProgressBar{background:rgba(255,255,255,28);border:none;border-radius:2px}"
            f"QProgressBar::chunk{{background:{theme.qss_color(theme.accent)};border-radius:2px}}")
        self.b_update_check = self._btn("检查更新", self._check_update)
        self.b_update_download = self._btn("下载更新", self._download_update)
        self.b_update_install = self._btn("立即更新", self._install_update)
        self.b_update_skip = self._btn("忽略此版本", self._skip_update)
        for b in (self.b_update_download, self.b_update_install, self.b_update_skip):
            b.hide()
        upd = FlatRow()
        upd.setLayout(vbox(
            hbox(Label("版本与更新", 11.5, W.DemiBold), self.v_version, None, self.b_update_check, spacing=8),
            self.update_status,
            self.update_prog,
            hbox(self.b_update_download, self.b_update_install, self.b_update_skip, None, spacing=8),
            Label("自动检查仅联网读取版本信息，不会自动下载或安装；点击“立即更新”后会在后台静默安装并自动重启，不再弹出独立窗口。", 10, level=3, wrap=True),
            spacing=6, margins=(12, 8, 10, 8)))
        self._filter_rows.append((upd, "版本 更新 自动更新 安装"))
        auto_row = self._toggle_row("update_auto_check", "自动检查更新（不自动下载/安装）",
                                    lambda: bool(cfg.get("update.auto_check", True)),
                                    lambda v: cfg.set("update.auto_check", bool(v)))
        rows = [
            upd,
            auto_row,
            self._row("更新方式", Label("后台静默更新 · 自动重启 LumaIsle · 不弹出独立窗口", 10.5, level=3)),
            self._row("提示", Label("更新会保留 config.json 与 data 数据目录；可在高级设置中继续管理开机自启。", 10, level=3)),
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
            b.set_primary(i == self._tab)
        self._apply_filter(self.search.text() if hasattr(self, "search") else "")
        self.refresh()

    def tab_index(self, name: str) -> int:
        return self._tab_names.index(name) if name in self._tab_names else 0

    def open_update_tab(self, check: bool = False):
        self.set_tab(self.tab_index("更新"))
        if check:
            self._check_update()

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

    def _cycle_notice_duration(self, key: str):
        vals = [1000, 2000, 3000, 4000, 5000, 6000, 8000, 10000]
        try:
            cur = int(cfg.get(key, 3000) or 3000)
        except (TypeError, ValueError):
            cur = 3000
        cfg.set(key, vals[(vals.index(cur) + 1) % len(vals)] if cur in vals else 3000)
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

    # ---------------- update / hotkeys / config tools ----------------
    def bind_update(self, updater):
        self.ctx.update = updater
        updater.checking.connect(self._on_update_checking)
        updater.available.connect(self._on_update_available)
        updater.up_to_date.connect(self._on_update_uptodate)
        updater.failed.connect(self._on_update_failed)
        updater.download_progress.connect(self._on_download_progress)
        updater.downloaded.connect(self._on_update_downloaded)
        updater.download_failed.connect(self._on_update_failed)
        self.refresh()

    def _check_update(self):
        upd = getattr(self.ctx, "update", None)
        if upd is not None:
            upd.check(manual=True)

    def _download_update(self):
        upd = getattr(self.ctx, "update", None)
        if upd is not None:
            self.update_status.setText("开始下载更新…")
            upd.download()

    def _install_update(self):
        upd = getattr(self.ctx, "update", None)
        if upd is None:
            return
        if upd.install():
            self.update_status.setText("正在后台静默更新，LumaIsle 将自动重启…")

    def _skip_update(self):
        upd = getattr(self.ctx, "update", None)
        info = getattr(upd, "latest_info", {}) if upd is not None else {}
        v = str(info.get("version") or "")
        if v:
            cfg.set("update.skipped_version", v)
            self._note(f"已忽略版本 v{v}；后续仍可在检查更新后手动查看。")
            self.refresh()

    def _on_update_checking(self):
        self.b_update_check.setEnabled(False)
        self.b_update_check.set_text("检查中…")
        self.update_status.setText("正在检查 GitHub Releases…")
        self.update_prog.setRange(0, 0)
        self.update_prog.show()

    def _on_update_available(self, info):
        self.b_update_check.setEnabled(True)
        self.b_update_check.set_text("检查更新")
        self.update_prog.hide()
        self._update_info = dict(info or {})
        v = str(info.get("version") or "")
        skipped = str(cfg.get("update.skipped_version", "") or "")
        notes = self._clean_release_notes(info.get("notes") or "")
        status = f"发现新版本 v{v}（当前 v{APP_VERSION}）"
        if notes:
            status += "\n" + notes
        if v and v == skipped:
            status = f"新版本 v{v} 已被忽略"
        self.update_status.setText(status)
        hide = (not v) or (v == skipped)
        self.b_update_download.setVisible(not hide)
        self.b_update_skip.setVisible(not hide)
        self.b_update_install.setVisible(bool(getattr(self.ctx.update, "downloaded_path", "")))

    @staticmethod
    def _clean_release_notes(notes) -> str:
        """把 GitHub Release Markdown 正文整理成适合在设置页展示的纯文本。"""
        import re
        lines = []
        for raw in str(notes or "").replace("\r\n", "\n").split("\n"):
            line = raw.strip()
            if not line or line.startswith(">") or line.startswith("```"):
                continue
            line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
            line = line.replace("`", "").replace("**", "").replace("*", "")
            line = re.sub(r"^#{1,6}\s*", "", line)
            if line.startswith("- ") or line.startswith("* "):
                line = "• " + line[2:].strip()
            lines.append(line)
            if len(lines) >= 14:
                lines.append("…")
                break
        return "\n".join(lines)

    def _on_update_uptodate(self, version):
        self.b_update_check.setEnabled(True)
        self.b_update_check.set_text("检查更新")
        self.update_prog.hide()
        self.update_status.setText(f"当前已是最新版本 v{version}")
        self.b_update_download.hide()
        self.b_update_skip.hide()
        self.b_update_install.hide()

    def _on_update_failed(self, err):
        self.b_update_check.setEnabled(True)
        self.b_update_check.set_text("检查更新")
        self.update_prog.hide()
        self.update_status.setText(f"更新操作失败：{err}")
        upd = getattr(self.ctx, "update", None)
        if upd is not None and getattr(upd, "downloaded_path", ""):
            self.b_update_install.setVisible(True)

    def _on_download_progress(self, received, total):
        self.update_prog.setRange(0, 100)
        self.update_prog.setValue(int(received * 100 / total) if total and total > 0 else 0)
        self.update_prog.show()
        if total and total > 0:
            self.update_status.setText(f"正在下载更新… {int(received * 100 / total)}%（{received // 1024} KB / {total // 1024} KB）")
        else:
            self.update_status.setText(f"正在下载更新… {received // 1024} KB")

    def _on_update_downloaded(self, path):
        self.update_prog.hide()
        name = Path(str(path)).name
        self.update_status.setText(f"更新包已下载：{name}。点击“立即更新”，将在后台静默安装并自动重启。")
        self.b_update_download.hide()
        self.b_update_skip.hide()
        self.b_update_install.setVisible(True)

    def _edit_hotkey(self, key: str, title: str):
        cur = str(cfg.get(f"hotkeys.{key}", "") or "")
        dlg = HotkeyDialog(self, title, cur)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted and dlg.chord:
            cfg.set(f"hotkeys.{key}", dlg.chord)
            fn = getattr(self.ctx, "register_hotkeys", None)
            if fn:
                fn()
            self._note(f"已更新快捷键：{title} → {dlg.chord}（若被占用会自动尝试备用）")
            self.refresh()

    def _export_config(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "导出 LumaIsle 配置", str(Path.home() / "lumaisle-config.json"), "JSON (*.json)")
        if not path:
            return
        try:
            fn = getattr(self.ctx, "export_config", None) or cfg.export_to
            fn(path)
            self._note(f"配置已导出：{path}")
        except Exception as exc:  # noqa: BLE001
            self._note(f"导出失败：{exc}")

    def _import_config(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "导入 LumaIsle 配置", str(Path.home()), "JSON (*.json)")
        if not path:
            return
        try:
            fn = getattr(self.ctx, "import_config", None) or cfg.import_from
            fn(path)
            self._note(f"配置已导入并重新加载：{path}")
            self.refresh()
        except Exception as exc:  # noqa: BLE001
            self._note(f"导入失败：{exc}")

    def _reset_config(self):
        now = time.time()
        if now > self._reset_armed_until:
            self._reset_armed_until = now + 4.0
            self.b_reset_config.set_text("再次点击确认")
            self._note("再次点击“恢复默认”确认；将重置全部设置并重新加载。")
            return
        self._reset_armed_until = 0.0
        self.b_reset_config.set_text("恢复默认")
        try:
            fn = getattr(self.ctx, "reset_config", None) or cfg.reset_to_defaults
            fn()
            self._note("已恢复默认配置并重新加载。")
            self.refresh()
        except Exception as exc:  # noqa: BLE001
            self._note(f"恢复默认失败：{exc}")

    def _retry_services(self):
        mgr = getattr(self.ctx, "lifecycle", None)
        if mgr is None:
            self._note("服务管理器未接入")
            return
        names = mgr.retry_failed()
        self._note(f"已重试 {len(names)} 个异常服务：{'、'.join(names)}" if names else "没有需要重试的异常服务")
        self.refresh()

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
            self.v_mail_duration.setText(f"{int(cfg.get('mail.notice_duration_ms', 3000) or 3000) / 1000:.1f}s")
            self.v_agent_duration.setText(f"{int(cfg.get('agents.notice_duration_ms', 3000) or 3000) / 1000:.1f}s")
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
        for key, lbl in getattr(self, "_hotkey_labels", {}).items():
            lbl.setText(str(cfg.get(f"hotkeys.{key}", "") or "未设置"))
        if hasattr(self, "update_status"):
            upd = getattr(self.ctx, "update", None)
            self.v_version.setText(f"当前版本 v{APP_VERSION}")
            if upd is not None:
                info = getattr(upd, "latest_info", {}) or {}
                v = str(info.get("version") or "")
                path = str(getattr(upd, "downloaded_path", "") or "")
                if not self.update_status.text() or self.update_status.text() in ("尚未检查更新",):
                    self.update_status.setText(
                        f"自动检查仅读取版本信息，不会自动下载或安装。\n最新发布：{v or '尚未检查'}")
                self.b_update_download.setVisible(bool(v) and v != str(cfg.get("update.skipped_version", "") or "") and not path)
                self.b_update_skip.setVisible(bool(v) and v != str(cfg.get("update.skipped_version", "") or "") and not path)
                self.b_update_install.setVisible(bool(path))
            if hasattr(self, "setting_note"):
                self.setting_note.setText(self._setting_note_text)
        # page buttons
        for key, btn in self._page_btns.items():
            enabled = isl is not None and key in isl.nav.keys()
            title = next((pg.title for pg in getattr(self.ctx, "pages", {}).values() if pg.key == key), key)
            btn.set_text(("✓  " if enabled else "○  ") + title)

    def on_show(self):
        super().on_show()
        self.set_tab(self._tab)
