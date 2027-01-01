"""面向首次使用者的模块中心。显示页面与授权后台服务分开管理。"""

from __future__ import annotations
from PySide6 import QtCore, QtWidgets, QtGui
from ...core.config import cfg
from ...core.preferences import OPTIONAL
from ...core.secret import migrate_keys
from ...services.translation_profiles import PROVIDERS, LANGUAGES, profile
from ..theme import G
from ..widgets import Label, LineEdit, Segmented, ToggleSwitch, vbox
from ..horizon import Heading
from ..signal_preview import SignalPreview, SAMPLES
from .portal import button, combo
from .base import Page
from .studio import row, group


class ModulePage(Page):
    key, glyph, title, height = "modules", G.APPS, "模块中心", 485

    def __init__(self, ctx):
        super().__init__(ctx)
        self.fields = {}
        self.tabs = Segmented(["模块", "隐私", "翻译", "性能", "体验"])
        self.tabs.setMinimumWidth(0)
        self.stack = QtWidgets.QStackedWidget()
        self.note = Label("", 11, level=2, wrap=True)
        self.pause = button("暂停可选服务", self.pause_all)
        self.head = Heading("模块中心", "", self.pause)
        for make in (self.services, self.privacy, self.translation, self.performance, self.tour):
            self.stack.addWidget(make())
        self.tabs.changed.connect(self.visit_item)
        self.setLayout(vbox(self.head, self.tabs, (self.stack, 1), self.note, spacing=6))
        self.cycle = QtCore.QTimer(self, interval=3300, timeout=self.next_sample)

    def info(self, s):
        return Label(s, 11, level=2, wrap=True)

    def option(self, path, title, hint=""):
        control = ToggleSwitch(title)
        self.fields[path] = control
        control.clicked.connect(lambda checked: self.toggle(path, bool(checked)))
        if hint:
            control.setToolTip(hint)
        return row(title, control)

    def services(self):
        hints = [
            "读取复制的文字或图片",
            "读取已授权来源的 Windows 通知",
            "只读本地会话与任务状态",
            "监视下载文件夹及选定目录",
            "通过 IMAP 检查未读主题",
            "联网查询你的自选列表",
            "查询系统及代理程序状态",
            "读取支持的无线设备电量",
        ]
        return group(
            self.info("下列开关控制后台服务，关闭后不再主动采集。导航显示在「设置 → 页面」管理。"),
            *(
                self.option("access." + key, label + "   ·   " + hint)
                for (key, label), hint in zip(OPTIONAL.items(), hints)
            ),
            self.option("public.sdk", "本机任务接入 · 读取 data/tasks 下的 JSON"),
            self.info("仅允许本机工具写入任务状态，不执行命令。该目录中的文件由接入工具管理。"),
            row(
                "更多",
                button("自选页面", lambda: self.island.follow("settings", "pages")),
                button("天气城市", lambda: self.island.follow("weather")),
            ),
        )

    def privacy(self):
        self.source = combo(
            [
                (s, s)
                for s in [
                    "微信",
                    "QQ",
                    "邮件",
                    "Telegram",
                    "Discord",
                    "Slack",
                    "Teams",
                    "Outlook",
                    "WhatsApp",
                    "Zoom",
                    "飞书",
                    "钉钉",
                    "Lark",
                    "腾讯会议",
                ]
            ],
            "通知来源",
        )
        self.policy = combo(
            [
                ("default", "默认"),
                ("off", "不接收"),
                ("summary", "隐藏内容"),
                ("dot", "仅计数"),
                ("full", "显示可用摘要"),
            ],
            "通知内容",
        )
        self.sound = ToggleSwitch("允许提示音")
        self.history = ToggleSwitch("保留历史")
        self.fullscreen = ToggleSwitch("全屏时静默")
        self.seconds = combo([(2, "2 秒"), (4, "4 秒"), (6, "6 秒"), (10, "10 秒")], "建议时长")
        for opt in (self.sound, self.history, self.fullscreen):
            opt.clicked.connect(self.save_source)
        self.seconds.activated.connect(self.save_source)
        self.source.currentIndexChanged.connect(self.source_changed)
        self.policy.activated.connect(self.save_policy)
        return group(
            self.info("剪贴板与任务只在本机处理。系统提供的隐私状态并非所有捕获工具均可识别。"),
            self.option("clipboard.session", "剪贴板仅本次 · 只保留文字，不保存图片"),
            self.option("public.sensitive", "跳过疑似验证码、口令和密钥 · 非绝对保证"),
            self.option("hub.capture_prompt", "截图后询问 · 外部截图需要开启剪贴板"),
            self.option("agents.preview", "Agent 提醒显示结果摘要"),
            self.option("signals.hide", "隐藏敏感通知内容"),
            self.option("signals.mask_screen", "屏幕捕获时隐藏内容"),
            self.option("downloads.auto", "跨目录识别下载 · 固定盘临时文件事件"),
            self.option("media.online", "在线歌词匹配 · 会提交曲目信息"),
            self.option("media.netease_log", "网易云兼容 · 读取本地播放日志"),
            row("通知策略", self.source, self.policy),
            row("此来源 · 允许提示音", self.sound),
            row("此来源 · 保留历史", self.history),
            row("此来源 · 全屏时静默", self.fullscreen),
            row("此来源 · 建议时长", self.seconds),
            self.info("按已知 Windows 通知来源识别，取决于应用实际提供的通知。规则只针对未来的系统通知。"),
            row("本机数据", button("保护旧密钥", self.migrate), button("清理历史", self.clear_history)),
        )

    def source_changed(self, *_):
        kind = cfg.get("notify.policies", {}).get(self.source.currentData(), "default")
        self.policy.setCurrentIndex(max(0, self.policy.findData(kind)))
        name = self.source.currentData()
        self.sound.setChecked(name not in cfg.get("notify.muted", []))
        self.history.setChecked(name not in cfg.get("notify.no_history", []))
        self.fullscreen.setChecked(name in cfg.get("notify.fullscreen_muted", []))
        self.seconds.setCurrentIndex(
            max(0, self.seconds.findData(cfg.get("notify.durations", {}).get(name, 4)))
        )

    def save_source(self, *_):
        name = self.source.currentData()
        for key, on in [
            ("muted", not self.sound.isChecked()),
            ("no_history", not self.history.isChecked()),
            ("fullscreen_muted", self.fullscreen.isChecked()),
        ]:
            values = set(cfg.get("notify." + key, []))
            if on:
                values.add(name)
            else:
                values.discard(name)
            cfg.set("notify." + key, sorted(values), False)
        cfg.set("notify.durations", {**cfg.get("notify.durations", {}), name: self.seconds.currentData()})
        self.note.setText("已保存 · " + name)

    def save_policy(self, *_):
        policies = dict(cfg.get("notify.policies", {}))
        name = self.source.currentData()
        if self.policy.currentData() == "default":
            policies.pop(name, None)
        else:
            policies[name] = self.policy.currentData()
        cfg.set("notify.policies", policies)
        self.note.setText("系统通知策略已保存")

    def migrate(self):
        if not self.confirm(
            "保护旧密钥",
            "用当前 Windows 用户的 DPAPI 保护配置中的天气、翻译和邮箱密钥。旧备份可能仍含明文，请妥善保管。",
        ):
            return
        try:
            self.note.setText(f"已保护 {migrate_keys(cfg)} 项本机凭据")
        except (ValueError, OSError):
            self.note.setText("迁移失败，已保留原配置。")

    def clear_history(self):
        if not self.confirm(
            "清理历史", "清除当前未置顶剪贴板条目、翻译历史和回响。不会删除源文件、外部消息或暂存文件。"
        ):
            return
        self.ctx.clipboard.clear()
        self.ctx.translate.clear_history()
        t = self.ctx.hub.timeline
        t.events = []
        t.dirty = True
        t.flush()
        self.note.setText("已清理当前历史")

    def translation(self):
        self.provider = combo(PROVIDERS.items(), "文字翻译服务")
        self.language = combo(LANGUAGES.items(), "目标语言")
        self.base = LineEdit("HTTPS 服务地址，包含版本路径，如 /v1")
        self.model = LineEdit("模型名 · 本地模型需已安装")
        self.secret = LineEdit("新服务的 API Key · 只保存在本机")
        self.secret.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        for widget in (self.base, self.model, self.secret):
            widget.focus_wanted.connect(self.want_focus)
        self.provider.currentIndexChanged.connect(self.provider_changed)
        return group(
            self.info("输入语言自动识别。此处仅控制文字翻译；实时字幕仍使用本地日语识别和原来的翻译配置。"),
            row("服务", self.provider),
            row("目标语言", self.language),
            self.base,
            self.model,
            self.secret,
            button("保存文字翻译设置", self.save_translation, G.CHECK),
            self.info(
                "选择外部服务后，提交的文字将发送给对应服务，可能产生费用。新密钥使用 Windows DPAPI 加密，不随偏好导出。Ollama 仅连接本机 11434 端口。切换服务不会沿用原服务的密钥。"
            ),
        )

    def provider_changed(self, *_):
        p = self.provider.currentData()
        self.secret.clear()
        self.base.setVisible(p == "compat")
        self.model.setVisible(p in ("compat", "gemini", "ollama"))
        self.secret.setVisible(p != "ollama")
        self.secret.setPlaceholderText(
            "可选 · 输入新的 DeepSeek 密钥，留空沿用原配置"
            if p == "legacy"
            else "API Key · 更换服务或地址须重新输入"
        )

    def save_translation(self):
        try:
            new = profile(
                cfg.get("translate.profile", {}),
                self.provider.currentData(),
                self.base.text(),
                self.model.text().strip(),
                self.secret.text().strip(),
                self.language.currentData(),
            )
            if new["provider"] == "legacy" and self.secret.text().strip():
                from ...core.secret import protect, unprotect

                if cfg.get("translate.base_url", "").strip().rstrip("/") not in (
                    "",
                    "https://api.deepseek.com",
                    "https://api.deepseek.com/v1",
                ):
                    raise ValueError("原配置指向其他地址，请使用兼容接口并单独设置密钥。")
                encrypted = protect(self.secret.text().strip())
                if unprotect(encrypted) != self.secret.text().strip():
                    raise ValueError("无法校验本机凭据")
                cfg.set("translate.key_enc", encrypted, False)
                cfg.set("translate.api_key", "", False)
            self.ctx.translate.cancel()
            cfg.set("translate.profile", new)
            self.note.setText("已保存 · 下次文字翻译生效，未发送测试请求。")
        except ValueError as e:
            self.note.setText(str(e))
        except OSError:
            self.note.setText("Windows 凭据保护或写入失败")
        finally:
            self.secret.clear()

    def performance(self):
        self.budget = combo(
            [("quality", "极致"), ("balanced", "均衡"), ("battery", "节能"), ("minimal", "极简")], "性能档位"
        )
        self.budget.activated.connect(self.set_performance)
        self.units = combo([("metric", "摄氏 °C"), ("imperial", "华氏 °F")], "温度单位")
        self.units.activated.connect(self.set_units)
        self.display = combo([("zh", "简体中文"), ("en", "English · Preview")], "导航语言")
        self.display.activated.connect(self.set_language)
        self.target = combo([], "选择显示器")
        self.reset_choice = combo(
            [
                ("home", "主页"),
                ("hotkeys", "快捷键"),
                ("theme", "外观"),
                ("notices", "通知"),
                ("backup", "上次备份"),
            ],
            "配置恢复",
        )
        return group(
            row("活动帧预算", self.budget),
            self.info(
                "按屏幕刷新率调度。极致上限 240，均衡 120，节能 45，极简 30。实际帧率受系统与硬件限制。"
            ),
            self.option("public.intro", "开场与退出 · 双眼苏醒和光线收束"),
            self.option("public.remote", "远控兼容 · 免桌面回读，限制活动帧率"),
            self.option("public.clock12", "12 小时制 · 主页与时钟"),
            self.option("public.solid", "增强不透明度 · 适用于低对比背景"),
            self.option("public.hide_brightness", "隐藏不支持的亮度控制"),
            self.option("island.hide_fullscreen", "全屏时自动隐藏"),
            self.option("signals.fullscreen_quiet", "全屏时静默普通通知"),
            row("温度单位", self.units),
            row("导航语言", self.display),
            row("所在屏幕", self.target, button("移到此屏", self.move_screen)),
            row("恢复配置", self.reset_choice, button("恢复", self.restore_group)),
            row(
                "维护",
                button("找回光屿", self.recenter),
                button("运行诊断", lambda: self.island.follow("health")),
            ),
            self.info("语言预览覆盖导航、模块名与搜索入口。更改模块授权不会删除已有数据。"),
        )

    def restore_group(self):
        choice = self.reset_choice.currentData()
        if not self.confirm(
            "恢复配置", "恢复所选配置：" + self.reset_choice.currentText() + "？将覆盖对应设置。"
        ):
            return
        try:
            if choice == "backup":
                cfg.restore_backup()
            else:
                cfg.reset_group(choice)
            self.ctx.reload_cfg()
            self.ctx.hub.last_scene = None
            self.refresh()
            self.note.setText("已恢复 · 部分启动选项下次启动生效")
        except (ValueError, OSError):
            self.note.setText("配置不可用，请检查备份和目录权限。")

    def recenter(self):
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen:
            self.move_to(screen)

    def move_screen(self):
        screen = next(
            (s for s in QtGui.QGuiApplication.screens() if s.name() == self.target.currentData()), None
        )
        if screen:
            self.move_to(screen)
        else:
            self.note.setText("显示器已断开，请重新进入本页。")

    def move_to(self, screen):
        i = self.island
        i.scr = screen
        i.pos_frac = 0.5
        cfg.set("island.screen_name", screen.name(), False)
        cfg.set("island.screen", QtGui.QGuiApplication.screens().index(screen), False)
        cfg.set("island.pos", 0.5)
        i._work_area_changed()
        self.note.setText("已切换显示器并居中")

    def set_units(self, *_):
        cfg.set("weather.units", self.units.currentData())
        self.ctx.weather.refresh()
        self.note.setText("下一次天气数据更新后生效")

    def set_language(self, *_):
        cfg.set("public.language", self.display.currentData())
        self.island.refresh_pages()

    def set_performance(self, *_):
        cfg.set("public.performance", self.budget.currentData())
        self.ctx.hub.apply(self.ctx.hub.scene.current)
        self.note.setText("已切换性能档位 · 不修改你原来的特效选项")

    def tour(self):
        self.sample = SignalPreview()
        self.sample_list = combo(enumerate(s[0] for s in SAMPLES), "选择示例")
        self.sample_list.currentIndexChanged.connect(self.sample.replay)
        return group(
            row("通知巡览", self.sample_list, button("自动播放 / 暂停", self.toggle_tour)),
            self.sample,
            self.info("隔离示例，不操作真实设备、账户和任务。离开即停止。"),
            row(
                "更多体验",
                button("岛身演示", self.run_demo),
                button("重播开场与引导", lambda: self.island.presence.replay()),
                button("主题工作室", lambda: self.island.follow("studio", 1)),
            ),
        )

    def run_demo(self):
        if not self.island.presence.start_demo():
            self.note.setText("请使用普通单岛模式，并退出常驻、静默或隐私保护后再试。")

    def next_sample(self):
        self.sample_list.setCurrentIndex((self.sample_list.currentIndex() + 1) % len(SAMPLES))

    def toggle_tour(self):
        if self.cycle.isActive():
            self.cycle.stop()
        else:
            self.next_sample()
            self.cycle.start()

    def visit_item(self, key):
        if isinstance(key, int) and 0 <= key < 5:
            self.cycle.stop()
            self.tabs.set_index(key)
            self.stack.setCurrentIndex(key)

    def pause_all(self):
        cfg.set("public.pause", not cfg.get("public.pause"))
        self.ctx.refresh_modules()
        self.refresh()

    def toggle(self, key, on):
        if key == "clipboard.session":
            self.ctx.clipboard.switch_session(on)
        else:
            cfg.set(key, on)
        if key == "access.agents" and on:
            cfg.set("agents.enabled", True)
        if key.startswith("access.") or key == "public.sdk":
            self.ctx.refresh_modules()
        if key == "downloads.auto":
            self.ctx.downloads.reconfigure()
        if key == "public.hide_brightness":
            self.ctx.pages["ctl"].set_brightness(self.ctx.brightness.monitors)
        if key == "media.online":
            self.ctx.hub.reload_local()
        if key == "public.remote":
            self.island.apply_capture_mode()
            self.ctx.hub.apply(self.ctx.hub.scene.current)
        if key == "signals.hide" and on:
            self.island.orbit.redact()
            self.island.nav.feedback.redact()
            self.island._later.clear()
        self.refresh()

    def refresh(self):
        paused = cfg.get("public.pause")
        self.pause.set_text("恢复可选服务" if paused else "暂停可选服务")
        for key, ctrl in self.fields.items():
            ctrl.setChecked(bool(cfg.get(key, False)))
        self.note.setText(
            "可选服务已暂停 · 手动操作和必要更新不受影响" if paused else "选择你需要的功能。权限可随时更改。"
        )
        self.source_changed()

    def on_show(self):
        super().on_show()
        self.refresh()
        self.target.clear()
        for j, screen in enumerate(QtGui.QGuiApplication.screens()):
            self.target.addItem(
                f"{j + 1} · {screen.geometry().width()} × {screen.geometry().height()}", screen.name()
            )
        self.target.setCurrentIndex(max(0, self.target.findData(self.island.scr.name())))
        p = cfg.get("translate.profile", {})
        for combo, key in [
            (self.units, cfg.get("weather.units")),
            (self.budget, cfg.get("public.performance")),
            (self.display, cfg.get("public.language")),
            (self.provider, p.get("provider", "legacy")),
            (self.language, p.get("target", "zh-Hans")),
        ]:
            combo.setCurrentIndex(max(0, combo.findData(key)))
        self.base.setText(p.get("base", ""))
        self.model.setText(p.get("model", ""))
        self.provider_changed()

    def on_hide(self):
        self.cycle.stop()
        self.secret.clear()
        super().on_hide()
