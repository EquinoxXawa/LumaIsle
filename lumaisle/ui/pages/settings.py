# -*- coding: utf-8 -*-
"""刘海屏内控制中心：替代原来的右键菜单和长列表设置页。"""
from __future__ import annotations

import time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import cfg
from ...core.version import APP_VERSION, RELEASES_URL
from ...services.privacy import friendly_app
from ...services.downloads import extra_folders
from ..anim import Motion
from ..orbit import MODES
from ..reading import READ_MODES
from ..aurora import COVER_STYLES
from ..gallery import ThemeGallery
from ..hotkeys import chord_from_event, parse_hotkey
from ..compact import LYRIC_SIZE_DEFAULT, LYRIC_SIZE_MAX, LYRIC_SIZE_MIN
from ..theme import G, UI, W, THEME_NAMES, resolve_mode, theme
from ..widgets import (FlatRow, Label, LineEdit, PillButton, ScrollArea, Segmented, Slider,
                       ToggleSwitch, animate_popup, glyph_pixmap, hbox, vbox)
from .base import Page


class HotkeyDialog(QtWidgets.QDialog):
    """录制新的全局快捷键；必须有修饰键 + 主键。"""

    def __init__(self, parent, title: str, current: str = ""):
        super().__init__(parent)
        self.setWindowTitle("设置快捷键")
        animate_popup(self)
        self.setModal(True)
        self.setMinimumWidth(360)
        self.chord = ""
        self.setStyleSheet(theme.dialog_style())
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.addWidget(QtWidgets.QLabel(f"{title} · 当前：{current or '未设置'}"))
        tip = QtWidgets.QLabel("请按下新的快捷键（至少包含 Ctrl / Alt / Shift / Win 之一），按 Esc 取消。")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.preview = QtWidgets.QLabel("等待按键…")
        self.preview.setStyleSheet(f"font-size:18px;font-weight:600;color:{theme.accent_text().name()};padding:8px 0")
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

    chord_from_event = staticmethod(chord_from_event)

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.reject()
            return
        chord = self.chord_from_event(event)
        if chord:
            self.chord = chord
            self.preview.setText(chord)
        elif event.key() not in (QtCore.Qt.Key.Key_Control, QtCore.Qt.Key.Key_Shift,
                                  QtCore.Qt.Key.Key_Alt, QtCore.Qt.Key.Key_Meta):
            self.chord = ""
            self.preview.setText("不支持该组合，请重新按键")
        event.accept()

    def _accept(self):
        if not parse_hotkey(self.chord):
            self.preview.setText("请先按下一个有效的快捷键组合")
            return
        self.accept()


class SettingsPage(Page):
    key, glyph, title, height = "settings", G.GEAR, "设置", 580

    def __init__(self, ctx):
        super().__init__(ctx)
        self._tab = 0
        self._page_btns: dict[str, PillButton] = {}
        self._togglers: dict[str, tuple[ToggleSwitch, callable]] = {}
        self._values: dict[str, Label] = {}
        self._filter_rows: list[tuple[QtWidgets.QWidget, str]] = []
        self._hotkey_labels: dict[str, Label] = {}
        self._reset_armed_until = 0.0
        self._setting_note_text = ""
        self._stack = QtWidgets.QStackedWidget()
        self._stack.setMinimumHeight(80)
        self.search = LineEdit("搜索全部设置…")
        self.search.textChanged.connect(self._apply_filter)

        self.search.focus_wanted.connect(self.want_focus)
        self._search_icon = self.search.addAction(QtGui.QIcon(), QtWidgets.QLineEdit.ActionPosition.LeadingPosition)
        self._tab_names = ["外观", "收起", "歌词", "隐私", "页面", "更新", "高级", "通知"]
        self._tabbar = Segmented(self._tab_names, height=34)
        self._tabbar.setMinimumWidth(0)
        self._tabbar.setAccessibleName("设置分类")
        self._tabbar.changed.connect(self.set_tab)
        self._stack.addWidget(self._wrap_scroll(self._build_appearance()))
        self._stack.addWidget(self._wrap_scroll(self._build_compact()))
        self._stack.addWidget(self._wrap_scroll(self._build_lyrics()))
        self._stack.addWidget(self._wrap_scroll(self._build_privacy()))
        self._stack.addWidget(self._wrap_scroll(self._build_pages()))
        self._stack.addWidget(self._wrap_scroll(self._build_update()))
        self._stack.addWidget(self._wrap_scroll(self._build_advanced()))
        self._stack.addWidget(self._wrap_scroll(self._build_signals()))
        self._empty = Label("当前分类没有匹配项，清空搜索或切换分类试试。", 12, level=2,
                            align=QtCore.Qt.AlignmentFlag.AlignCenter)
        self._empty.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self._empty.hide()
        self.search.setClearButtonEnabled(True)
        self._results = QtWidgets.QComboBox()
        self._results.setAccessibleName("匹配的设置分类")
        self._results.setFixedHeight(30)
        self._results.hide()
        self._results.activated.connect(self._jump_result)
        self._main = QtWidgets.QWidget()
        self._main.setLayout(vbox(self.search, self._tabbar, self._results, (self._stack, 1), (self._empty, 1),
                                  spacing=10, margins=(4, 2, 4, 2)))
        self._views = QtWidgets.QStackedLayout(self)
        self._views.addWidget(self._main)
        self.gallery = self.deck_editor = self.sound_editor = None
        theme.changed.connect(self._restyle)
        self._restyle()

    def _restyle(self):
        bg, fg, sel = theme.menu_qss()
        self._results.setStyleSheet(f"QComboBox{{color:{fg};background:{theme.qss_color(theme.card())};border-radius:9px;padding:0 12px}}"
                                    f"QAbstractItemView{{color:{fg};background:{bg};selection-color:{fg};selection-background-color:{sel}}}")
        for box in (self.sample_list,self.remind_delay,self.download_folders):
            box.setFont(self.search.font())
            box.setFixedHeight(28)
            box.setStyleSheet(self._results.styleSheet())
        self._search_icon.setIcon(QtGui.QIcon(glyph_pixmap(G.SEARCH, 16, theme.text2())))
        self.update_prog.setStyleSheet(
            f"QProgressBar{{background:{theme.qss_color(theme.track())};border:none;border-radius:2px}}"
            f"QProgressBar::chunk{{background:{theme.accent.name()};border-radius:2px}}")

    # ---------------- helpers ----------------
    def _row(self, title: str, right: QtWidgets.QWidget, *, keywords=""):
        card = FlatRow()
        card.setLayout(hbox(Label(title, 12, W.Medium), None, right,
                            spacing=UI.GAP, margins=(UI.INSET, 5, UI.INSET, 5)))
        self._filter_rows.append((card, f"{title} {keywords}"))
        return card

    @staticmethod
    def _wrap_scroll(inner: QtWidgets.QWidget) -> ScrollArea:
        sa = ScrollArea()
        inner.setContentsMargins(0, 0, 0, 0)
        sa.inner.setLayout(vbox(inner, None, spacing=0, margins=(0, 0, 2, 0)))
        return sa

    def _apply_filter(self, text: str = ""):
        from ...core.preferences import ALIASES
        q = str(text or "").strip().lower()
        q=ALIASES.get(q,q)
        hits = {}
        for card, title in self._filter_rows:
            visible = not q or q in title.casefold()
            card.setVisible(visible)
            if visible:
                for j in range(self._stack.count()):
                    if self._stack.widget(j).isAncestorOf(card):
                        hits[j] = hits.get(j, 0) + 1
                        break
        self._results.clear()
        if q and hits:
            for j, count in hits.items():
                self._results.addItem(f"{self._tab_names[j]}   /   {count} 个匹配项", j)
            self._results.setCurrentIndex(max(0, self._results.findData(self._tab)))
            if self._tab not in hits:
                self._jump_result(0)
        self._results.setVisible(bool(q and len(hits) > 1))
        self._stack.setVisible(not q or bool(hits))
        self._empty.setText("没有匹配的设置，按 Esc 清空搜索")
        self._empty.setVisible(bool(q and not hits))
        if q:
            self._stack.currentWidget().verticalScrollBar().setValue(0)

    def _jump_result(self, index):
        tab = self._results.itemData(index)
        if tab is not None:
            self._tab = tab
            self._stack.setCurrentIndex(tab)
            self._tabbar.set_index(tab)
            self._stack.currentWidget().verticalScrollBar().setValue(0)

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

    def _toggle_row(self, key: str, title: str, getter, setter) -> FlatRow:
        btn = ToggleSwitch(title)
        btn.clicked.connect(lambda checked: self._toggle_value(setter, checked))
        self._togglers[key] = (btn, lambda: bool(getter()))
        return self._row(title, btn)

    def _toggle_value(self, setter, checked):
        setter(checked)
        self.refresh()

    # ---------------- pages ----------------
    def _build_appearance(self):
        w = QtWidgets.QWidget()
        self.b_theme = self._btn("选择主题", self._open_gallery, 30)
        self.v_theme = Label("", 10.5, level=2)
        self.glass_slider = Slider(G.EYE, height=28)
        self.glass_val = Label("", 10.5, level=2, num=True)
        self.glass_slider.moved.connect(lambda v: self._set_glass_opacity(v, False))
        self.glass_slider.released.connect(lambda v: self._set_glass_opacity(v, True))
        self.glass_slider.show_value = False
        self.glass_slider.setAccessibleName("玻璃不透明度")
        row_glass = FlatRow()
        self._filter_rows.append((row_glass, "半透明玻璃 透明度 不透明度"))
        row_glass.setLayout(hbox(Label("半透明玻璃", 11.5, W.DemiBold), (self.glass_slider, 1),
                                 self.glass_val, spacing=8, margins=(12, 4, 10, 4)))
        self.b_shape = self._btn("切换", self._cycle_shape)
        self.v_shape = Label("", 10.5, level=2)
        self.b_mode = self._btn("切换", self._cycle_mode)
        self.v_mode = Label("", 10.5, level=2)
        self.b_center = self._btn("居中", self._center_now)
        rows = [
            self._row("模块与隐私", self._btn('模块中心',lambda:self.island.follow('modules'),30),keywords='性能 节能 语言 服务授权 远控'),
            self._row("主题", hbox(self.v_theme, self.b_theme, spacing=8)),
            row_glass,
            self._row("收起形态", hbox(self.v_shape, self.b_shape, spacing=8)),
            self._row("展开方式", hbox(self.v_mode, self.b_mode, spacing=8)),
            self._row("位置", hbox(Label("沿当前吸附边居中", 10.5, level=3), self.b_center, spacing=8)),
            self._toggle_row("motion", "减少动态效果", lambda: Motion.reduced, self._set_motion),
            self._toggle_row("lock_drag", "不可拖动",
                             lambda: not bool(self._isl().draggable()) if self._isl() else False,
                             lambda v: self._isl() and self._isl().set_draggable(not v)),
            self._toggle_row("edge_strip", "收起时显示极简细边",
                             lambda: bool(getattr(self._isl(), "edge_strip", False)),
                             lambda v: self._isl() and self._isl().set_edge_strip(v)),
            self._toggle_row("passthrough", "可穿透",
                             lambda: bool(self._isl() and self._isl().passthrough()),
                             lambda v: self._isl() and self._isl().set_passthrough(v)),
            self._toggle_row("capture", "参与截图与远控 · 稳定玻璃",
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
        self.lyric_slider.show_value = False
        self.lyric_slider.keyboard_step = 1 / (LYRIC_SIZE_MAX - LYRIC_SIZE_MIN)
        self.lyric_slider.setAccessibleName("歌词字号")
        row_size = FlatRow()
        self._filter_rows.append((row_size, "歌词字号 歌词大小"))
        row_size.setLayout(hbox(Label("歌词字号", 11.5, W.DemiBold), (self.lyric_slider, 1), self.lyric_val,
                                spacing=8, margins=(12, 4, 10, 4)))
        btn_minus = self._btn("提前 0.5s", lambda: self._add_lyric_offset(500))
        btn_plus = self._btn("延后 0.5s", lambda: self._add_lyric_offset(-500))
        self.song_off = Label("未播放", 11, level=2, num=True)
        self.song_btns = [self._btn(title, lambda d=d: self.ctx.adjust_track(d))
                          for title, d in (("提前", 100), ("延后", -100), ("重置", 0))]
        self.show_track_offset(0, False)
        self.v_offset = Label("", 10.5, level=2, num=True)
        rows = [
            row_size,
            self._toggle_row("lyric_translation", "显示歌词翻译",
                             lambda: bool(cfg.get("media.lyric_translation", True)),
                             lambda v: self._set_lyric_opt("lyric_translation", v)),
            self._toggle_row("lyric_karaoke", "歌词卡拉OK跟随",
                             lambda: bool(cfg.get("media.lyric_karaoke", True)),
                             lambda v: self._set_lyric_opt("lyric_karaoke", v)),
            self._row("本曲 · 0.1s", hbox(self.song_off, *self.song_btns, spacing=3), keywords="单曲 校准 进度 时间"),
            self._row("全局偏移", hbox(self.v_offset, btn_minus, btn_plus, spacing=6)),
            self._row("提示", Label("正值提前，负值延后。本曲修正叠加全局偏移。", 10.5, level=3)),
        ]
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    def show_track_offset(self, value, enabled):
        self.song_off.setText(f"{value/1000:+.1f}s" if enabled else "未播放")
        for btn in self.song_btns:
            btn.setEnabled(enabled)

    def _effect(self, key, value):
        cfg.set("effects."+key, value)
        isl = self._isl()
        if isl:
            isl.compact.fx.reload()
            isl.poke.snap(0.)
            isl._kick()
        self.refresh()

    def _build_compact(self):
        w = QtWidgets.QWidget()
        from ...core.config import EFFECTS
        self.effect_level = Segmented(["静谧", "灵动", "沉浸"], height=28)
        self.effect_level.setMinimumWidth(158)
        self.effect_level.setAccessibleName("浮光强度")
        self.effect_level.changed.connect(lambda j: self._effect("level", j))
        self.cover_style = Segmented(list(COVER_STYLES.values()), height=28)
        self.cover_style.setMinimumWidth(178)
        self.cover_style.setAccessibleName("封面光效")
        self.cover_style.changed.connect(lambda j: self._effect('cover_style', list(COVER_STYLES)[j]))

        def effect_switch(key, title):
            return self._toggle_row("fx_"+key, title, lambda: cfg.get("effects."+key, True),
                                    lambda v: self._effect(key, v))

        self.v_idle = Label("", 10.5, level=2)
        self.b_idle = self._btn("切换", lambda: self._cycle_scene("idle_scene", ["both", "clock", "pet"]))
        self.v_cycle = Label("", 10.5, level=2, num=True)
        self.b_cycle = self._btn("切换", lambda: self._cycle_scene("auto_cycle_s", [15, 30, 60, 120]))
        self.v_manual = Label("", 10.5, level=2, num=True)
        self.b_manual = self._btn("切换", lambda: self._cycle_scene("manual_hold_s", [10, 30, 60, 120]))
        self.v_pause = Label("", 10.5, level=2, num=True)
        self.b_pause = self._btn("切换", lambda: self._cycle_scene("music_pause_hold_s", [0, 3, 5, 8, 15]))
        self.v_scene = Label("", 10.5, level=2)
        self.orbit_mode = Segmented(['共生', '单岛', '星伴', '双岛', '卫星'], height=28)
        self.orbit_mode.setAccessibleName('任务显示模式')
        self.orbit_mode.setMinimumWidth(265)
        self.orbit_mode.changed.connect(lambda n: self._orbit_option('mode', MODES[n]))

        def orbit_toggle(key, title):
            return self._toggle_row('orbit_'+key, title, lambda: cfg.get('orbit.'+key, True),
                                    lambda value: self._orbit_option(key, value))

        self.b_layout = self._btn('编排与预览',lambda:self._editor('layout'))
        self.b_sounds = self._btn('管理与试听',lambda:self._editor('sounds'))
        rows = [
            self._row('岛身自由组合', self.b_layout, keywords='布局 预览 排序 陪伴 小脸 天气 任务台 纯歌词'),
            self._row('事件提示音', self.b_sounds, keywords='声音 试听 提醒 音效 静音 磁扣 澄滴 音量 音色'),
            effect_switch("enabled", "浮光特效 · 总开关"),
            self._row("观赏强度", self.effect_level, keywords="浮光特效 静谧 灵动 沉浸"),
            self._row("封面光效", self.cover_style, keywords="音乐 歌词 光晕 柔雾 潮汐 极光 素净"),
            self._toggle_row("auto_scene", "自动场景切换",
                             lambda: bool(cfg.get("island.auto_scene", True)),
                             lambda v: self._set_scene_toggle("auto_scene", v)),
            self._row("空闲显示", hbox(self.v_idle, self.b_idle, spacing=8)),
            self._row("空闲轮换间隔", hbox(self.v_cycle, self.b_cycle, spacing=8)),
            self._row("手动覆盖保留", hbox(self.v_manual, self.b_manual, spacing=8)),
            self._row("音乐暂停后保留", hbox(self.v_pause, self.b_pause, spacing=8)),
            self._row("当前收起场景", self.v_scene),
            self._row('任务显示', self.orbit_mode, keywords='Orbit 共生 星伴 复合岛 双岛 卫星 单岛 智能 借位'),
            self._row('共生', Label('任务借用频谱位 · 悬停展开任务签 · 点击进入详情', 10, level=2)),
            *(orbit_toggle(key, title) for key, title in (
                ('motion', '任务图标与过渡动效'), ('hover', '悬停看任务详情'), ('glow', '任务环境光'),
                ('rail', '共生 · 任务光轨'), ('depth', '共生 · 玻璃景深'), ('pet', '共生 · 小脸任务互动'),
                ('download', '任务 · 下载'), ('agents', '任务 · Agent'), ('privacy', '星伴 · 隐私设备副岛'),
                ('mail', '任务 · 邮件'), ('device', '任务 · 设备电量'), ('translate', '任务 · 翻译'),
                ('message', '任务 · 消息'), ('timer', '任务 · 倒计时'))),
            self._row("分项特效", Label("沉浸开放全部效果，关闭总开关保留选择", 10, level=3)),
            *(effect_switch(key, name) for key, name in EFFECTS.items()),
            self._row("频谱", Label("仅播放时分析系统输出，不用麦克风、不保存音频", 10, level=3)),
        ]
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    def _orbit_option(self, key, value):
        cfg.set('orbit.'+key, value)
        if self.island:
            self.island.orbit.clear()
            self.island.update()
            self.island._kick()
        self.refresh()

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

    def update_quiet(self, quiet):
        self.b_quiet.set_text("结束专注" if quiet else "专注 30 分钟")
        self.b_quiet.set_primary(quiet)

    def _toggle_quiet(self):
        if self.island:
            self.island.set_quiet(not self.island.quiet)

    def _build_privacy(self):
        w = QtWidgets.QWidget()
        self.b_quiet = self._btn("专注 30 分钟", self._toggle_quiet)
        rows = [self._row("普通提醒静音 · 保留隐私警示", self.b_quiet, keywords="专注")]
        for key, title in (("sound", "隐私提示音"), ("popup", "隐私警示弹窗"),
                           ("indicator", "胶囊隐私指示灯"), ("flash", "隐私状态呼吸动效")):
            rows.append(self._row_priv_toggle(key, title))
        self.alert_styles=('halo','edge','ring','strong')
        self.alert_style=Segmented(['柔光','边缘','光环','强提示'],height=28)
        self.alert_style.setMinimumWidth(238)
        self.alert_style.setAccessibleName('隐私警示外观')
        self.alert_style.changed.connect(lambda j:cfg.set('privacy.style',self.alert_styles[j]))
        rows.append(self._row('隐私警示外观',self.alert_style,keywords='摄像头 麦克风 红框 光环 强提示'))
        self.b_duration = self._btn("切换", self._cycle_duration)
        self.v_duration = Label("", 10.5, level=2, num=True)
        rows.append(self._row("警示展示时长", hbox(self.v_duration, self.b_duration, spacing=8)))
        rows.append(self._toggle_row("agent_notice", "Agent 完成与介入提醒",
                                     lambda: cfg.get("agents.notice", True),
                                     lambda enabled: cfg.set("agents.notice", enabled)))
        rows.append(self._toggle_row("agent_preview", "弹窗显示 Agent 结果摘要",
                                     lambda: cfg.get("agents.preview", True),
                                     lambda enabled: cfg.set("agents.preview", enabled)))
        rows.append(self._row('通知停留与合并',self._btn('通知设置',lambda:self.set_tab(self.tab_index('通知')))))
        self.privacy_status = Label("当前：未占用", 10.5, level=2)
        rows.append(self._row("当前设备状态", self.privacy_status))
        self.privacy_history = Label("近 24 小时：暂无设备访问记录", 10, level=3, wrap=True)
        rows.append(self._row("隐私访问记录", self.privacy_history))
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    def _build_signals(self):
        from ..signal_flow import GROUPS
        from ..signal_preview import SignalPreview,SAMPLES
        w=QtWidgets.QWidget()
        self.preview=SignalPreview()
        self.sample_list=QtWidgets.QComboBox()
        self.sample_list.addItems([x[0] for x in SAMPLES])
        self.sample_list.setAccessibleName('模拟通知来源')
        self.sample_list.setMinimumWidth(128)
        self.sample_list.currentIndexChanged.connect(self.preview.replay)
        self._filter_rows.append((self.preview,'动效实验室 模拟通知预览 试播'))
        def option(key,name,default=True):
            return self._toggle_row('signals_'+key,name,lambda:cfg.get('signals.'+key,default),
                                    lambda v:cfg.set('signals.'+key,bool(v)))
        self.lab_width = Segmented(['紧凑','标准','宽屏'],height=28)
        self.lab_width.setMinimumWidth(174);self.lab_width.set_index(1)
        self.lab_width.setAccessibleName('实验室布局')
        self.lab_speed = Segmented(['0.5×','1×','1.5×'],height=28)
        self.lab_speed.setMinimumWidth(162);self.lab_speed.set_index(1)
        self.lab_speed.setAccessibleName('实验室速度')
        self.lab_level = Segmented(['克制','灵动','沉浸'],height=28)
        self.lab_level.setMinimumWidth(174);self.lab_level.set_index(1)
        self.lab_level.setAccessibleName('实验室强度')
        def lab(_):
            self.preview.layout_index=self.lab_width.index
            self.preview.speed=(.5,1.,1.5)[self.lab_speed.index]
            self.preview.intensity=self.lab_level.index
            self.preview.replay()
        for selector in (self.lab_width,self.lab_speed,self.lab_level):
            selector.changed.connect(lab)
        def demo(label,key):
            return self._btn(label,lambda:self.preview.replay(action=key))
        rows=[self._row('动效实验室',hbox(self.sample_list,demo('重播','enter'),spacing=6),keywords='模拟通知 预览'),
              self.preview,
              self._row('布局与速度',hbox(self.lab_width,self.lab_speed,spacing=8),keywords='动效实验室 预览 宽屏'),
              self._row('预览强度',hbox(self.lab_level,demo('退出','exit'),demo('连续通知','series'),spacing=6),keywords='动效实验室'),
              self._row('模拟交互',hbox(*(demo(a,k) for a,k in [('悬停','hover'),('按下','press'),('成功','success'),('失败','failure')]),spacing=6),keywords='动效实验室 预览'),
              self._row('操作提示',Label('预览不执行真实动作 · 实际通知上按鼠标中键进入键盘操作',10,level=2)),
              option('enabled','普通通知 · 不影响隐私警示'),option('merge','合并同类消息'),
              option('summary','结束专注后汇总'),option('fullscreen_quiet','全屏时静默普通通知',False),
              option('hide','始终隐藏敏感通知正文',False),option('mask_screen','检测到屏幕捕获时隐藏敏感内容'),
              option('thumbnail','截图缩略图预览',False)]
        self.signal_motion=Segmented(['轻快','标准','无动态'],height=28)
        self.signal_motion.setMinimumWidth(212)
        self.signal_motion.setAccessibleName('通知动效')
        self.signal_motion.changed.connect(lambda j:cfg.set('signals.motion',j))
        rows.append(self._toggle_row('signal_hold','悬停暂停阅读倒计时',lambda:cfg.get('signals.hold',True),
                                     lambda v:cfg.set('signals.hold',v)))
        rows.append(self._row('通知动效',self.signal_motion))
        self.reading_mode = Segmented(['智能阅读', '固定时长', '手动关闭'], height=28)
        self.reading_mode.setMinimumWidth(240)
        self.reading_mode.setAccessibleName('通知停留方式')
        self.reading_mode.changed.connect(self._set_reading_mode)
        rows.append(self._row('通知停留方式',self.reading_mode, keywords='舒展 阅读时间 自动关闭 提醒时长'))
        self.reading_hint = Label('',10,level=2)
        rows.append(self._row('阅读说明', self.reading_hint))
        rows.append(self._toggle_row('reading_progress','任务签剩余阅读时间线',
                                     lambda: cfg.get('reading.progress',True), lambda v: cfg.set('reading.progress',v)))
        self.fixed_duration = Label('',10.5,level=2,num=True)
        self.b_fixed_duration = self._btn('切换',lambda: self._cycle_notice_duration('reading.fixed_ms'))
        rows.append(self._row('其他任务签固定时长', hbox(self.fixed_duration,self.b_fixed_duration, spacing=8)))
        self.v_mail_duration = Label("", 10.5, level=2, num=True)
        self.b_mail_duration = self._btn("切换", lambda: self._cycle_notice_duration("mail.notice_duration_ms"))
        rows.append(self._row("邮件提醒时长", hbox(self.v_mail_duration, self.b_mail_duration, spacing=8)))
        self.v_agent_duration = Label("", 10.5, level=2, num=True)
        self.b_agent_duration = self._btn("切换", lambda: self._cycle_notice_duration("agents.notice_duration_ms"))
        rows.append(self._row("Agent 提醒时长", hbox(self.v_agent_duration, self.b_agent_duration, spacing=8)))
        rows.append(self._row('提示音与音量',self._btn('管理与试听',lambda:self._editor('sounds'))))
        rows.append(self._row('隐私警示与摘要',self._btn('隐私设置',lambda:self.set_tab(self.tab_index('隐私')))))
        self.vip=LineEdit('发件人关键词，以英文分号分隔')
        self.vip.setMaximumWidth(275);self.vip.setMaxLength(500)
        self.vip.setText(str(cfg.get('signals.vip','')))
        self.vip.setEchoMode(QtWidgets.QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.vip.focus_wanted.connect(self.want_focus)
        self.vip.editingFinished.connect(self._save_vip)
        rows.append(self._row('重要邮件 · 仅本机',self.vip))
        self.remind=LineEdit('本次运行内有效');self.remind.setMaxLength(120);self.remind.setMaximumWidth(196)
        self.remind.focus_wanted.connect(self.want_focus)
        self.remind_delay=QtWidgets.QComboBox();self.remind_delay.setMinimumWidth(98);self.remind_delay.addItems(['1 分钟','5 分钟','15 分钟','30 分钟','60 分钟'])
        rows.append(self._row('本地提醒',hbox(self.remind,self.remind_delay,self._btn('设置',self._schedule),spacing=5)))
        self.remind_status=Label('尚无提醒',11,level=2)
        rows.append(self._row('本次提醒',hbox(self.remind_status,self._btn('取消',self._cancel_reminder),spacing=5)))
        rows.append(self._row('通知来源',Label('只管理提醒，不改变后台服务或更新下载',10,level=2)))
        rows.extend(option(k,v,k not in ('keyboard','track')) for k,v in GROUPS.items())
        w.setLayout(vbox(*rows,spacing=4,margins=(0,0,0,0)))
        return w

    def _save_vip(self):
        if self.vip.isModified():
            cfg.set('signals.vip',self.vip.text().strip().replace('；',';'))
            self.vip.setModified(False)

    def _schedule(self):
        if not self.remind.text().strip():
            self.remind_status.setText('请先输入提醒内容')
            return
        if not cfg.get('signals.enabled',True) or not cfg.get('signals.reminder',True):
            self.remind_status.setText('请先开启普通通知和本地提醒')
            return
        minutes=(1,5,15,30,60)[self.remind_delay.currentIndex()]
        text = self.remind.text().strip()
        previous = self.ctx.desktop.due

        def schedule():
            if self.ctx.desktop.due not in (None,previous):
                self.remind_status.setText('提醒已变更，请重新操作')
                return
            self.ctx.desktop.due=(time.time()+minutes*60,text)
            self.remind.clear()
            self.refresh()

        if previous:
            when = time.strftime('%H:%M', time.localtime(previous[0]))
            self.confirm_time('替换本地提醒？',lambda:('原提醒 '+when,1.),f'{minutes} 分钟后',schedule)
        else:
            schedule()

    def _cancel_reminder(self):
        self.ctx.desktop.due=None
        self.refresh()

    def _row_priv_toggle(self, key, title):
        cfg_key = f"privacy.{key}"
        return self._toggle_row(f"privacy_{key}", title, lambda: cfg.get(cfg_key, True),
                                lambda value: cfg.set(cfg_key, value))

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
            self._filter_rows.append((b, "显示页面 " + title))
            grid.addWidget(b, i // 2, i % 2)
        holder = QtWidgets.QWidget()
        holder.setLayout(grid)
        w.setLayout(vbox(Label("显示页面", 11.5, W.DemiBold), holder, None,
                         spacing=5, margins=(2, 2, 2, 2)))
        return w

    def _set_download_option(self, key, value):
        cfg.set('downloads.'+key, value)
        service = getattr(self.ctx, 'downloads', None)
        if service:
            service.reconfigure()
        self.refresh()

    def _add_folder(self):
        folders = extra_folders()
        if len(folders) >= 12:
            self._note('最多设置 12 个附加下载目录。')
            return
        if self.island:
            self.island.locks.add('dialog')
        try:
            name = QtWidgets.QFileDialog.getExistingDirectory(self, '选择专用下载目录')
        finally:
            if self.island:
                self.island.locks.discard('dialog')
        if name:
            path = Path(name)
            if path == path.parent or path in map(Path, folders) or path == self.ctx.downloads.dir:
                self._note('请选择尚未添加的下载文件夹，不要选择整个磁盘。')
                return
            self._set_download_option('folders', [*folders, str(path)])

    def _remove_folder(self):
        folders = extra_folders()
        index = self.download_folders.currentIndex()
        if 0 <= index < len(folders):
            folders.pop(index)
            self._set_download_option('folders', folders)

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
                           ("clipboard", "打开剪贴板页"), ("find", "光寻")):
            lbl = Label("读取中…", 10.5, level=2, num=True)
            self._hotkey_labels[key] = lbl
            hotkeys.append(self._row(f"全局快捷键 · {title}",
                                     hbox(lbl, self._btn("设置", lambda k=key, t=title: self._edit_hotkey(k, t)),
                                          spacing=8)))
        self.download_folders = QtWidgets.QComboBox()
        self.download_folders.setAccessibleName('附加下载目录')
        self.download_folders.setFixedSize(218, 28)
        self.download_folders.currentTextChanged.connect(self.download_folders.setToolTip)
        self.b_remove_folder = self._btn('移除', self._remove_folder)
        self.drive_status = Label('正在检测…', 10, level=2)
        self.setting_note = Label("", 10.5, level=2, wrap=True)
        self.b_reset_config = self._btn("恢复默认", self._reset_config)
        rows = [
            svc,
            self._toggle_row('downloads_auto', '自动识别跨目录下载', lambda: cfg.get('downloads.auto', True),
                             lambda value: self._set_download_option('auto', value)),
            self._row('下载范围', Label('本地固定盘临时文件名事件 · 不读取浏览历史或文件内容', 10, level=2)),
            self._row('下载监听状态', self.drive_status),
            self._row('附加下载目录', hbox(self.download_folders, self._btn('添加', self._add_folder),
                                         self.b_remove_folder, spacing=6)),
            self._row('兼容监听', Label('系统下载目录和附加目录中新建的普通文件也会提醒', 10, level=2)),
            *hotkeys,
            self._row("导出配置（脱敏偏好）", self._btn("导出…", self._export_config)),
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
            "Apache-2.0   ·   第三方许可见随附声明",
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
            Label("普通版本手动下载。必要升级和热修复始终检查并自动下载；完整版需确认安装。", 10, level=3, wrap=True),
            spacing=6, margins=(12, 8, 10, 8)))
        self._filter_rows.append((upd, "版本 更新 自动更新 安装 必要升级 强制更新"))
        auto_row = self._toggle_row("update_auto_check", "普通版本更新提醒",
                                    lambda: bool(cfg.get("update.auto_check", True)),
                                    lambda v: cfg.set("update.auto_check", bool(v)))
        self.hotfix_status = Label("", 11, level=2)
        self.hotfix_restart = self._btn("现在重启", self._restart_hotfix)
        self.hotfix_restart.hide()
        rows = [
            upd,
            auto_row,
            self._row("热修复策略", Label("自动下载并校验 · 下次启动生效", 11, level=2)),
            self._row("热修复状态", hbox(self.hotfix_status, self.hotfix_restart, spacing=8)),
            self._row("提示", Label("更新会保留 config.json 与 data 数据目录；可在高级设置中继续管理开机自启。", 10, level=3)),
        ]
        w.setLayout(vbox(*rows, spacing=4, margins=(0, 0, 0, 0)))
        return w

    # ---------------- callbacks ----------------
    def _isl(self):
        return getattr(self.ctx, "island", None)

    def set_tab(self, idx: int):
        if self._views.currentWidget() is self.gallery:
            self._finish_gallery(False)
        elif self._views.currentWidget() is not self._main:
            self._close_editor(False)
        self.search.clear()
        self._tab = max(0, min(len(self._tab_names) - 1, int(idx)))
        self._stack.setCurrentIndex(self._tab)
        self._tabbar.set_index(self._tab)
        self._apply_filter(self.search.text() if hasattr(self, "search") else "")
        self.refresh()

    def tab_index(self, name: str) -> int:
        return self._tab_names.index(name) if name in self._tab_names else 0

    def open_update_tab(self, check: bool = False):
        self.set_tab(self.tab_index("更新"))
        if check:
            self._check_update()

    def _set_motion(self, reduced):
        cfg.set("island.reduce_motion", bool(reduced))
        Motion.reduced = bool(reduced)
        if self.island:
            self.island._kick()

    def _editor(self, kind):
        from ..deck_editor import DeckEditor, SoundEditor
        if kind == 'layout':
            if self.deck_editor is None:
                self.deck_editor = DeckEditor()
                self._views.addWidget(self.deck_editor)
                self.deck_editor.finished.connect(self._close_editor)
            panel = self.deck_editor
        else:
            if self.sound_editor is None:
                self.sound_editor = SoundEditor()
                self._views.addWidget(self.sound_editor)
                self.sound_editor.finished.connect(lambda: self._close_editor(False))
            panel = self.sound_editor
        self._editor_focus = bool(self.island and 'focus' not in self.island.locks)
        panel.begin()
        self._views.setCurrentWidget(panel)
        self.want_focus()
        panel.setFocus(QtCore.Qt.FocusReason.ShortcutFocusReason)

    def _close_editor(self, apply):
        panel = self._views.currentWidget()
        if apply and panel is self.deck_editor:
            idle_changed = panel.draft['idle'] != panel.original['idle']
            if idle_changed and cfg.get('island.idle_scene') == 'pet':
                cfg.set('island.idle_scene', 'clock', save=False)
            for scene, order in panel.draft.items():
                cfg.set('island.'+scene+'_modules',list(order),save=False)
            cfg.save()
            self.ctx.apply_scene_options()
            if idle_changed and self.island and not self.island.compact.playing():
                self.island.compact.set_view('clock')
                if not self.island.compact.auto_scene:
                    cfg.set('island.compact_view', 'clock')
                self.island.compact._idle_cur = 'clock'
                self.island.compact._idle_last_t = time.monotonic()
        self._views.setCurrentWidget(self._main)
        self.refresh()
        if self._editor_focus and self.island:
            self.island.release_focus()

    def _open_gallery(self):
        if self.gallery is not None and set(self.gallery.samples)!=set(dict(THEME_NAMES)):
            self._views.removeWidget(self.gallery)
            self.gallery.deleteLater()
            self.gallery=None
        if self.gallery is None:
            self.gallery = ThemeGallery()
            self.gallery.finished.connect(self._finish_gallery)
            self._views.addWidget(self.gallery)
        self._gallery_focus = bool(self.island and "focus" not in self.island.locks)
        self._views.setCurrentWidget(self.gallery)
        self.gallery.preview(resolve_mode(cfg.get("island.theme", "auto")))
        self.want_focus()
        self.gallery.samples[self.gallery.choice].setFocus(QtCore.Qt.FocusReason.ShortcutFocusReason)

    def _finish_gallery(self, apply):
        if self._views.currentWidget() is not self.gallery:
            return
        if apply:
            cfg.set("island.theme", self.gallery.choice)
        theme.set_mode(cfg.get("island.theme", "auto"))
        self._views.setCurrentWidget(self._main)
        self.refresh()
        if self._gallery_focus and self.island:
            self.island.release_focus()
        else:
            self.b_theme.setFocus(QtCore.Qt.FocusReason.ShortcutFocusReason)

    def on_hide(self):
        if self._views.currentWidget() is self.gallery:
            self._finish_gallery(False)
        elif self._views.currentWidget() is not self._main:
            self._close_editor(False)
        super().on_hide()

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Escape and self._views.currentWidget() in (self.deck_editor, self.sound_editor):
            self._close_editor(False)
            return
        if event.key() == QtCore.Qt.Key.Key_Escape and self.search.text():
            self.search.clear()
            return
        super().keyPressEvent(event)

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

    def _cycle_duration(self):
        vals = [3000, 5200, 8000]
        cur = int(cfg.get("privacy.duration_ms", 5200) or 5200)
        cfg.set("privacy.duration_ms", vals[(vals.index(cur) + 1) % len(vals)] if cur in vals else vals[1])
        self.refresh()

    def _set_reading_mode(self, index):
        cfg.set('reading.mode', READ_MODES[index])
        self.refresh()

    def visit_item(self, key):
        if key in ('pages','lyrics','appearance'):
            self.set_tab({'pages':4,'lyrics':2,'appearance':0}[key])
            return
        if key == 'update':
            self.open_update_tab()
        elif key in ('privacy','advanced','signals'):
            self.set_tab(self.tab_index({'privacy':'隐私','advanced':'高级','signals':'通知'}[key]))
            if key=='privacy':
                QtCore.QTimer.singleShot(0,lambda:self._stack.currentWidget().ensureWidgetVisible(self.privacy_history))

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
        cfg.set("media.lyric_offset_ms", max(-5000, min(5000, cur + delta)))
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

    def on_hotfix_ready(self, version):
        self._refresh_hotfix()
        isl = self._isl()
        if isl is not None and not isl.expanded:
            isl.activity({"glyph": G.CHECK, "title": f"热修复 v{version} 已就绪",
                          "sub": "下次启动生效 · 可在设置 → 更新中重启", "orbit":"hotfix", "target":"settings", "item":"update"}, 4)

    def _refresh_hotfix(self):
        service = getattr(self.ctx, "hotfix", None)
        if service is None:
            return
        running = service.running_version
        pending = service.pending_version
        current = f"运行中 v{running}" if running else ("源码版" if service.source_checkout else "基础版")
        if pending:
            current += f" · v{pending} 待重启"
        else:
            current += " · 不会自动重启"
        self.hotfix_status.setText(current)
        self.hotfix_restart.setVisible(bool(pending))

    def _restart_hotfix(self):
        if self.ctx.hotfix.pending_version and self.confirm("现在重启", "重启光屿以加载热修复？正在进行的任务将中断。取消可留到下次启动。"):
            if self.ctx.restart_for_hotfix():
                self.hotfix_restart.setEnabled(False)
            else:
                self.hotfix_status.setText("未能启动重启程序，请稍后手动重启")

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
            self.update_status.setText("正在复核安装器…安装版将重启，源码版会打开安装向导。")

    def _skip_update(self):
        upd = getattr(self.ctx, "update", None)
        info = getattr(upd, "latest_info", {}) if upd is not None else {}
        v = str(info.get("version") or "")
        if v and not info.get("required"):
            self._update_info={}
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
        self._update_error_shown = False
        self._update_info = dict(info or {})
        v = str(info.get("version") or "")
        skipped = str(cfg.get("update.skipped_version", "") or "")
        notes = self._clean_release_notes(info.get("notes") or "")
        status = f"发现新版本 v{v}（当前 v{APP_VERSION}）"
        if notes:
            status += "\n" + notes
        required = bool(info.get('required'))
        if required:
            status = f"必要升级至 v{v} · {info.get('reason','')}"
        elif v and v == skipped and not info.get('manual'):
            status = f"新版本 v{v} 已被忽略"
        self.update_status.setText(status)
        hide = required or not v or (v == skipped and not info.get('manual'))
        self.b_update_download.setVisible(not hide)
        self.b_update_skip.setVisible(not hide)
        if (not hide and self.island and not self.island.expanded and v != getattr(self,'_notified_version',None)):
            self._notified_version = v
            self.island.activity(dict(glyph=G.REFRESH,title=f'v{v}', sub='查看版本说明',
                                      body=notes or status, target='settings',item='update',orbit='update',passive=True),6.)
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
        if self.island and not self.island.expanded and not getattr(self,'_update_error_shown', False):
            self._update_error_shown = True
            from ...services.session_events import result_excerpt
            reason = result_excerpt(str(err)) or '更新服务暂时不可用。'
            self.island.activity(dict(glyph=G.REFRESH,title='更新失败',sub='请稍后重试',tone='error',
                                      body=reason+'\n请检查网络后在更新页重试。',target='settings',item='update',
                                      orbit='error',passive=True),5.)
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
        self.update_status.setText(f"更新包已下载：{name}。点击“立即更新”后复核安装器，源码版只打开向导。")
        self.b_update_download.hide()
        self.b_update_skip.hide()
        self.b_update_install.setVisible(True)

    def _edit_hotkey(self, key: str, title: str):
        cur = str(cfg.get(f"hotkeys.{key}", "") or "")
        dlg = HotkeyDialog(self, title, cur)
        try:
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return
            chord = dlg.chord
        finally:
            dlg.deleteLater()
        hk = parse_hotkey(chord)
        if not hk or any(name != key and parse_hotkey(value) == hk
                         for name, value in (cfg.get("hotkeys") or {}).items()):
            self._note("快捷键无效或已分配给其他操作，原快捷键未改变。")
            return
        cfg.set(f"hotkeys.{key}", chord, save=False)
        effective = self.ctx.register_hotkeys().get(key)
        if not effective:
            cfg.set(f"hotkeys.{key}", cur, save=False)
            self.ctx.register_hotkeys()
            self._note("注册失败，已恢复原快捷键设置。")
        else:
            cfg.save()
            prefix = "首选键被占用，实际启用备用键" if effective != chord else "已更新快捷键"
            self._note(f"{prefix}：{title} → {effective}")
        self.refresh()

    def _export_config(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "导出偏好（不含账号、密钥及本机路径）", str(Path.home() / "lumaisle-config.json"), "JSON (*.json)")
        if not path:
            return
        try:
            fn = getattr(self.ctx, "export_config", None) or cfg.export_to
            fn(path)
            self._note(f"偏好已导出（不含账号、密钥或本机路径）：{path}")
        except Exception as exc:  # noqa: BLE001
            self._note(f"导出失败：{exc}")

    def _import_config(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "导入 LumaIsle 配置", str(Path.home()), "JSON (*.json)")
        if not path:
            return
        try:
            import json
            source=json.loads(Path(path).read_text(encoding='utf-8-sig'))
            if source.get('_format')!='lumaisle.preferences.v1':
                self._note('只接受导出的偏好文件；外观主题请使用主题工作室。')
                return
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
            self.v_theme.setText(mode_names[resolve_mode(cfg.get("island.theme", "auto"))])
            if hasattr(self, "glass_slider"):
                gv = max(0.25, min(1.0, float(cfg.get("island.glass_opacity", 1.0) or 1.0)))
                if not self.glass_slider.dragging:
                    self.glass_slider.set_value((gv - 0.25) / 0.75, animate=False)
                self.glass_val.setText(f"{int(gv * 100 + 0.5)}%")
            self.v_shape.setText({"notch": "顶部刘海", "capsule": "悬浮胶囊", "indicator": "极简指示条"}.get(getattr(isl, "shape", "notch"), "顶部刘海"))
            self.v_mode.setText({"hover": "悬停展开", "always": "常驻展开", "never": "长关"}.get(isl.expand_mode() if isl else "hover", "悬停展开"))
        level = cfg.get("effects.level", 2)
        self.effect_level.set_index(level if level in (0, 1, 2) else 2)
        enabled = bool(cfg.get("effects.enabled", True))
        self.effect_level.setEnabled(enabled)
        style = str(cfg.get('effects.cover_style', 'mist'))
        self.cover_style.set_index(list(COVER_STYLES).index(style) if style in COVER_STYLES else 0)
        self.cover_style.setEnabled(enabled and bool(cfg.get('effects.art', True)))
        mode = cfg.get('orbit.mode', 'auto')
        self.orbit_mode.set_index(MODES.index(mode) if mode in MODES else 0)
        status = getattr(getattr(self.ctx, 'downloads', None), 'status', None)
        self.drive_status.setText(status if isinstance(status, str) else '等待启动')
        folders = extra_folders()
        if folders != getattr(self, '_last_folders', None):
            self._last_folders = list(folders)
            self.download_folders.clear()
            self.download_folders.addItems(folders or ['未添加额外目录'])
            self.b_remove_folder.setEnabled(bool(folders))
            self.download_folders.setEnabled(bool(folders))
        # togglers
        for key, (btn, getter) in self._togglers.items():
            try:
                btn.setChecked(bool(getter()))
                if key.startswith('orbit_'):
                    if key in ('orbit_rail','orbit_depth','orbit_pet'):
                        btn.setEnabled(mode == 'auto')
                    elif key == 'orbit_privacy':
                        btn.setEnabled(mode in ('orbit','satellite'))
                    else:
                        btn.setEnabled(mode != 'single')
                if key.startswith("fx_") and key != "fx_enabled":
                    btn.setEnabled(enabled)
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
        due = getattr(getattr(self.ctx,'desktop',None),'due',None)
        self.remind_status.setText(time.strftime('%H:%M:%S 提醒',time.localtime(due[0])) if isinstance(due,tuple) else '尚无提醒')
        level = cfg.get('signals.motion',1)
        self.signal_motion.set_index(level if level in (0,1,2) else 1)
        if not self.vip.hasFocus() and not self.vip.isModified():
            self.vip.setText(str(cfg.get('signals.vip','')))
        reading = cfg.get('reading.mode','smart')
        idx = READ_MODES.index(reading) if reading in READ_MODES else 0
        self.reading_mode.set_index(idx)
        self.reading_hint.setText(('按字数停留 3–12 秒，阅读时暂停，移出后保留 1.5 秒',
                                   '使用下方时长，阅读时暂停；移出后保留 1.5 秒',
                                   '点 × 收起；穿透、不可关闭的提醒仍会自动结束')[idx])
        self.fixed_duration.setText(f"{int(cfg.get('reading.fixed_ms',5000))/1000:.1f}s")
        for btn in (self.b_fixed_duration,self.b_duration,self.b_mail_duration,self.b_agent_duration):
            btn.setEnabled(reading == 'fixed')
        style=cfg.get('privacy.style','halo')
        self.alert_style.set_index(self.alert_styles.index(style) if style in self.alert_styles else 0)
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
            self.v_idle.setText({"both": "组合与小脸轮换", "clock": "自定义组合", "pet": "小脸"}.get(idle, "自动轮换时间/小脸"))
            cyc = int(cfg.get("island.auto_cycle_s", 30) or 0)
            self.v_cycle.setText(f"{cyc} 秒" if cyc > 0 else "不轮换")
            hold = int(cfg.get("island.manual_hold_s", 30) or 0)
            self.v_manual.setText(f"{hold} 秒" if hold > 0 else "仅当前场景")
            pause = int(cfg.get("island.music_pause_hold_s", 8) or 0)
            self.v_pause.setText(f"{pause} 秒" if pause > 0 else "立即回落")
            compact = getattr(isl, "compact", None)
            view = getattr(compact, "view", "clock")
            self.v_scene.setText({"clock": "自定义组合", "pet": "小脸", "music": "歌词", "monitor": "系统监控"}.get(view, view))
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
            spec = str(cfg.get(f"hotkeys.{key}", "") or "未设置")
            actual = getattr(isl, "effective_hotkeys", {}).get(key, spec)
            lbl.setText(spec if actual == spec else (f"备用：{actual}" if actual else "未注册"))
        if hasattr(self, "update_status"):
            self._refresh_hotfix()
            upd = getattr(self.ctx, "update", None)
            self.v_version.setText(f"当前版本 v{APP_VERSION}")
            if upd is not None:
                info = getattr(upd, "latest_info", {}) or {}
                v = str(info.get("version") or "")
                path = str(getattr(upd, "downloaded_path", "") or "")
                if not self.update_status.text() or self.update_status.text() in ("尚未检查更新",):
                    self.update_status.setText(
                        f"完整版仅自动检查版本信息。\n最新发布：{v or '尚未检查'}")
                previous=getattr(self,'_update_info',{}) or {}
                manual=previous.get('manual') and previous.get('version')==v
                self.b_update_download.setVisible(bool(v) and not info.get('required') and (manual or v!=cfg.get('update.skipped_version')) and not path)
                self.b_update_skip.setVisible(bool(v) and not info.get("required") and v != str(cfg.get("update.skipped_version", "") or "") and not path)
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
        self.refresh()
