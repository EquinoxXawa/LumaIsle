# -*- coding: utf-8 -*-
"""lumaisle 入口：创建服务、页面、灵动岛，把信号连成"活动"提示。"""
from __future__ import annotations

import os
import sys
import time
import traceback
import winreg
from types import SimpleNamespace

from PySide6 import QtCore, QtGui, QtWidgets

from .core import bg
from .core.config import CONFIG_PATH, DATA_DIR, ROOT, cfg, expand

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class Actions(QtCore.QObject):
    """跨页面的动作（热键 / 快捷按钮共用）。"""

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self._trans_req = -1
        self._trans_show_page = False

    def translate_clipboard(self, show_page: bool = False):
        text = QtGui.QGuiApplication.clipboard().text().strip()
        if not text:
            self.ctx.island.activity({"glyph": _G().TRANSLATE, "title": "剪贴板里没有文字"}, 2.0)
            return
        self.translate_text(text, show_page)

    def translate_text(self, text: str, show_page: bool = False):
        from .ui.theme import G
        text = text.strip()[:4000]
        if not text:
            return
        rid = self.ctx.translate.translate(text)
        self._trans_req = rid
        self._trans_show_page = show_page
        self.ctx.pages["trans"].start(text, rid)
        isl = self.ctx.island
        if show_page:
            isl.expand("trans")
        elif not isl.expanded:
            isl.activity({"glyph": G.TRANSLATE, "title": "翻译中…", "sub": text[:30]}, 20)

    def on_translated(self, rid: int, out: str):
        from .ui.theme import G
        isl = self.ctx.island
        if rid != self._trans_req or isl.expanded:
            return
        first = " ".join(out.split())
        isl.activity({"glyph": G.TRANSLATE, "title": first[:60], "sub": ""}, min(12.0, 3.5 + len(first) * 0.12))

    def on_trans_failed(self, rid: int, err: str):
        from .ui.theme import G
        if rid == self._trans_req and not self.ctx.island.expanded:
            self.ctx.island.activity({"glyph": G.TRANSLATE, "title": "翻译失败", "sub": err}, 4)


def _G():
    from .ui.theme import G
    return G


def _registered_autostart() -> str:
    for name in ("LumaIsle", "wisland"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            continue
    return ""


def autostart_enabled() -> bool:
    return _registered_autostart().casefold() == _autostart_cmd().casefold()


def _autostart_cmd() -> str:
    pyw = ROOT / "runtime" / "pythonw.exe"
    if pyw.is_file():
        return f'"{pyw}" -B "{ROOT / "run.pyw"}"'
    # 优先直接使用 venv 里的 GUI 版 pythonw.exe，避免经过 wscript/VBS。
    # 某些安全软件会在登录启动阶段拦截脚本宿主（wscript.exe），导致 Run 项存在但实际不启动。
    venv_pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if venv_pyw.is_file():
        return f'"{venv_pyw}" -B "{ROOT / "run.pyw"}"'
    wscript = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wscript.exe")
    return f'"{wscript}" "{ROOT / "lumaisle.vbs"}"'


def _set_startup_approved(on: bool):
    """把 LumaIsle 在任务管理器“启动应用”里的状态同步为启用/移除。"""
    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
            if on:
                winreg.SetValueEx(k, "LumaIsle", 0, winreg.REG_BINARY,
                                  bytes([2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]))
            else:
                try:
                    winreg.DeleteValue(k, "LumaIsle")
                except OSError:
                    pass
    except OSError:
        pass


def fix_autostart():
    """修复旧版启动项：
    - 旧版经过 wscript/VBS 启动，可能被安全软件拦截导致开机不启动；
    - 旧版 wisland 名称残留；
    统一迁移为当前版本的自动启动命令并同步 StartupApproved 状态。"""
    cur_raw = _registered_autostart()
    cur = cur_raw.casefold()
    legacy = False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            for name in ("wisland",):
                try:
                    winreg.QueryValueEx(k, name)
                    legacy = True
                except OSError:
                    pass
    except OSError:
        pass
    ours = str(ROOT).casefold() in cur
    if legacy or (ours and cur != _autostart_cmd().casefold()):
        try:
            set_autostart(True)
        except OSError:
            pass
    elif ours:
        _set_startup_approved(True)


def set_autostart(on: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "LumaIsle", 0, winreg.REG_SZ, _autostart_cmd())
            _set_startup_approved(True)
        else:
            try:
                winreg.DeleteValue(k, "LumaIsle")
            except OSError:
                pass
            _set_startup_approved(False)
        for legacy in ("wisland",):
            try:
                winreg.DeleteValue(k, legacy)
            except OSError:
                pass


def main():
    QtCore.QCoreApplication.setAttribute(QtCore.Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)
    app = QtWidgets.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("LumaIsle")
    bg.init()
    from .core.comsafe import install as _install_com_safety, drain as _drain_com
    _install_com_safety()
    _com_drain_timer = QtCore.QTimer(app)
    _com_drain_timer.setInterval(50)
    _com_drain_timer.timeout.connect(_drain_com)
    _com_drain_timer.start()
    app._com_drain_timer = _com_drain_timer

    lock = QtCore.QLockFile(str(DATA_DIR / "lumaisle.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        print("LumaIsle 已在运行")
        return 0
    fix_autostart()

    from .services.audio import AudioService, BrightnessService
    from .services.clash import ClashService
    from .services.clipboard import ClipboardService
    from .services.mailcheck import MailCheckService
    from .services.agentwatch import AgentWatchService
    from .services.media import MediaService
    from .services.updater import UpdateService
    from .services.hotfix import HotfixService
    from .services.notify import NotifyService
    from .services.stocks import StockService
    from .services.system import RadioService, WindowService
    from .services.system import PerfService
    from .services.privacy import PrivacyService
    from .services.devices import DeviceBatteryService
    from .core.recovery import install_recovery, restore_system_state
    from .services.stash import StashService
    from .services.downloads import DownloadService
    from .services.lyrics import LyricsService
    from .services.translate import TranslateService
    from .services.weather import WeatherService, weather_glyph
    from .ui.island import Island
    from .ui.compact import LYRIC_SIZE_DEFAULT, LYRIC_SIZE_MAX, LYRIC_SIZE_MIN
    from .ui.pages.home import HomePage
    from .ui.pages.info import StocksPage, WeatherPage
    from .ui.pages.system import ControlsPage, styled_menu
    from .ui.pages.insight import PrivacyNoticePage, ProxyNoticePage, ProxyPage, SystemPage
    from .ui.pages.notices import MailNoticePage, AgentNoticePage
    from .ui.pages.agents import AgentPage
    from .ui.pages.mailaccounts import MailAccountsPage
    from .ui.pages.devices import DeviceBatteryPage
    from .ui.pages.settings import SettingsPage
    from .ui.pages.tools import ClipboardPage, TranslatePage
    from .ui.pages.brim import BrimMessagesPage as MessagesPage
    from .ui.pages.lyrics_view import LyricsPage
    from .ui.theme import KIND_COLORS, THEME_NAMES, G, theme
    from .ui.widgets import glyph_pixmap
    from .core.lifecycle import ServiceManager

    install_recovery()
    restore_system_state()
    theme.set_mode(cfg.get("island.theme", "auto"))
    ctx = SimpleNamespace()
    ctx.media = MediaService()
    ctx.update = UpdateService()
    ctx.hotfix = HotfixService()
    ctx.audio = AudioService()
    ctx.brightness = BrightnessService()
    ctx.radio = RadioService()
    ctx.perf = PerfService()
    ctx.privacy = PrivacyService()
    ctx.devices = DeviceBatteryService()
    ctx.stash = StashService()
    ctx.downloads = DownloadService()
    ctx.windows = WindowService()
    ctx.notify = NotifyService()
    ctx.stocks = StockService()
    ctx.weather = WeatherService()
    ctx.clash = ClashService()
    ctx.translate = TranslateService()
    ctx.lyrics = LyricsService()
    ctx.clipboard = ClipboardService()
    ctx.mailcheck = MailCheckService()
    ctx.agents = AgentWatchService()
    from .live.service import LiveService
    ctx.live = LiveService()
    from .learn.service import LearnService
    ctx.learn = LearnService()
    ctx.actions = Actions(ctx)
    ctx.notify.opener = lambda path: ctx.windows.open_or_focus(path)
    ctx.windows.notice.connect(lambda t: ctx.island and ctx.island.activity({"glyph": _G().MESSAGE, "title": t}, 5.0))
    ctx.island = None

    pages = [HomePage(ctx), MessagesPage(ctx), StocksPage(ctx), WeatherPage(ctx), ProxyPage(ctx),
             SystemPage(ctx), DeviceBatteryPage(ctx), ControlsPage(ctx),
             ClipboardPage(ctx), TranslatePage(ctx), LyricsPage(ctx),
             PrivacyNoticePage(ctx), ProxyNoticePage(ctx), MailNoticePage(ctx), AgentNoticePage(ctx),
             AgentPage(ctx), MailAccountsPage(ctx)]
    ctx.pages = {p.key: p for p in pages}
    # SettingsPage 需要读取 ctx.pages 生成“显示页面”按钮，必须等页面字典建立后再创建
    settings_page = SettingsPage(ctx)
    pages.append(settings_page)
    ctx.pages["settings"] = settings_page
    settings_page.bind_update(ctx.update)
    P = ctx.pages

    def peak():
        try:
            return ctx.audio.peak()
        except Exception:  # noqa: BLE001
            return 0.0

    island = Island(pages, peak_fn=peak)
    ctx.island = island
    compact = island.compact
    ctx.lifecycle = ServiceManager(app)
    for _name, _svc, _essential, _group in (
        ("media", ctx.media, True, "core"), ("audio", ctx.audio, True, "core"),
        ("update", ctx.update, False, "background"),
        ("hotfix", ctx.hotfix, True, "background"),
        ("brightness", ctx.brightness, True, "core"), ("radio", ctx.radio, True, "core"),
        ("windows", ctx.windows, True, "core"), ("notify", ctx.notify, True, "core"),
        ("translate", ctx.translate, True, "core"), ("clipboard", ctx.clipboard, True, "core"),
        ("mailcheck", ctx.mailcheck, True, "core"), ("learn", ctx.learn, True, "core"),
        ("agents", ctx.agents, True, "core"),
        ("privacy", ctx.privacy, True, "privacy"), ("stash", ctx.stash, True, "core"),
        ("downloads", ctx.downloads, True, "core"),
        ("weather", ctx.weather, False, "background"),
        # 代理检测必须常驻后台静默轮询：收起/隐藏时也要感知代理启用/关闭并发出提示，
        # 不能随非核心服务一起被生命周期暂停。
        ("clash", ctx.clash, True, "background"),
        ("perf", ctx.perf, False, "background"), ("devices", ctx.devices, False, "background"),
        ("stocks", ctx.stocks, False, "background"),
    ):
        ctx.lifecycle.register(_name, _svc, essential=_essential, group=_group)
    ctx.devices.should_pause = island.is_animating
    # 展开过渡期间临时阻断服务信号，确保“快照揭示→真实页面”切换不出现数据突变

    # ---------------- 歌词字号 ----------------
    def _lyric_px(value: float) -> int:
        value = max(0.0, min(1.0, float(value)))
        return int(round(LYRIC_SIZE_MIN + (LYRIC_SIZE_MAX - LYRIC_SIZE_MIN) * value))

    def set_lyric_size(px, save: bool = True) -> int:
        try:
            px = int(round(float(px)))
        except (TypeError, ValueError):
            px = LYRIC_SIZE_DEFAULT
        px = max(LYRIC_SIZE_MIN, min(LYRIC_SIZE_MAX, px))
        cfg.set("media.lyric_size", px, save=save)
        compact.set_lyric_size(px)
        P["home"].set_lyric_size(px)
        island._kick()
        return px

    home_ui = P["home"]
    home_ui.lyric_slider.moved.connect(lambda v: set_lyric_size(_lyric_px(v), save=False))
    home_ui.lyric_slider.released.connect(lambda v: set_lyric_size(_lyric_px(v), save=True))
    set_lyric_size(cfg.get("media.lyric_size", LYRIC_SIZE_DEFAULT))

    # ---------------- 歌词增强：翻译 / 卡拉OK / 时间偏移 ----------------
    def apply_lyric_options(offset_ms=None, translation=None, karaoke=None, save: bool = True):
        off = cfg.get("media.lyric_offset_ms", 0) if offset_ms is None else offset_ms
        tr = cfg.get("media.lyric_translation", True) if translation is None else translation
        ka = cfg.get("media.lyric_karaoke", True) if karaoke is None else karaoke
        try:
            off = int(round(float(off)))
        except (TypeError, ValueError):
            off = 0
        off = max(-5000, min(5000, off))
        tr, ka = bool(tr), bool(ka)
        cfg.set("media.lyric_offset_ms", off, save=save)
        cfg.set("media.lyric_translation", tr, save=save)
        cfg.set("media.lyric_karaoke", ka, save=save)
        compact.set_lyric_options(off, tr, ka)
        home_ui.set_lyric_options(off, tr, ka)
        island._kick()
    home_ui.btn_trans.clicked.connect(lambda: apply_lyric_options(translation=not compact.lyric_translation))
    home_ui.btn_karaoke.clicked.connect(lambda: apply_lyric_options(karaoke=not compact.lyric_karaoke))
    home_ui.btn_off_minus.clicked.connect(lambda: apply_lyric_options(offset_ms=compact.lyric_offset_ms - 500))
    home_ui.btn_off_plus.clicked.connect(lambda: apply_lyric_options(offset_ms=compact.lyric_offset_ms + 500))
    apply_lyric_options(cfg.get("media.lyric_offset_ms", 0), cfg.get("media.lyric_translation", True),
                        cfg.get("media.lyric_karaoke", True), save=False)

    # ---------------- 媒体 ----------------
    media_st = {"key": None, "lyr": None, "playing": False}

    def update_lyrics(m):
        k = ctx.lyrics.key(m) if m.get("title") else None
        if k is None:
            # 媒体会话短暂缺标题（切换/暂停抖动）时保留旧歌词，不闪回歌名
            return
        if k != media_st["lyr"]:
            media_st["lyr"] = k
            compact.set_lyrics(None)
            compact.set_lyrics_state("loading")
        if k:
            lyr = ctx.lyrics.get(m)
            if lyr is not None:
                if compact.lyrics is not lyr:
                    compact.set_lyrics(lyr)
            elif ctx.lyrics.cached(k):
                compact.set_lyrics_state("none")
            elif compact._lyr_state in ("error", "loading"):
                # 同一首歌等待网络/重试期间保持现有状态，避免 error 又被媒体轮询覆盖回 loading
                pass
            else:
                compact.set_lyrics_state("loading")

    def on_lyrics_ready(k):
        if k == media_st["lyr"]:
            update_lyrics(compact.media)
            island._kick()
    ctx.lyrics.ready.connect(on_lyrics_ready)

    def on_lyrics_failed(k):
        if k == media_st["lyr"]:
            # 网络失败时立即退出“同步中”，避免界面长时间卡住；后台仍会自动重试
            compact.set_lyrics_state("error")
            island._kick()
    ctx.lyrics.failed.connect(on_lyrics_failed)

    def on_media(m):
        compact.set_media(m)
        P["home"].media.set_media(m)
        update_lyrics(m)
        # 自动场景：音乐播放 → 显示歌词；暂停/切歌保留 pause_hold_s 秒后回落空闲场景
        compact.auto_scene_tick()
        media_st["playing"] = bool(m.get("playing") and m.get("title"))
        island._kick()
    ctx.media.changed.connect(on_media)

    def on_cover(img):
        compact.set_cover(img)
        P["home"].media.set_cover(img)
        island._kick()
    ctx.media.cover_changed.connect(on_cover)

    # ---------------- 音量（外部改动也弹出提示，像手机一样） ----------------
    vol_state = {"init": True, "last": None}

    def on_volume(v, muted):
        P["ctl"].set_volume(v, muted)
        P["home"].set_muted(muted)
        key = (round(v, 3), muted)
        if vol_state["init"]:
            vol_state["init"] = False
        elif key != vol_state["last"] and not island.expanded:
            act = {"type": "volume", "glyph": G.MUTE if muted else G.VOLUME, "value": v, "muted": muted}
            if compact.activity and compact.activity.get("type") == "volume":
                compact.update_activity(**act, until=time.monotonic() + 1.8)
            else:
                island.activity(act, 1.8)
            island._kick()
        vol_state["last"] = key
    ctx.audio.volume_changed.connect(on_volume)
    compact.set_view(cfg.get("island.compact_view", "clock"))

    def apply_scene_options(save: bool = False):
        compact.set_scene_options(
            auto_scene=bool(cfg.get("island.auto_scene", True)),
            idle_scene=cfg.get("island.idle_scene", "both"),
            auto_cycle_s=cfg.get("island.auto_cycle_s", 30),
            manual_hold_s=cfg.get("island.manual_hold_s", 30),
            pause_hold_s=cfg.get("island.music_pause_hold_s", 8),
        )
        if compact.auto_scene:
            compact.auto_scene_tick()
        if save:
            cfg.save()
        island._kick()

    ctx.apply_scene_options = apply_scene_options
    apply_scene_options()

    def on_wheel(d):
        v = compact.cycle_view(d)
        if not compact.auto_scene:
            cfg.set("island.compact_view", v)
        island._kick()
    island.wheel_compact.connect(on_wheel)
    ctx.brightness.changed.connect(P["ctl"].set_brightness)
    ctx.radio.changed.connect(P["ctl"].set_radio)

    # ---------------- Clash ----------------
    clash_state = {"mode": None}
    proxy_state = {"seen": False, "last": None, "pending": None, "last_d": {}}

    def _finish_proxy_notice():
        st = proxy_state
        new = st["pending"]
        if new is None or new == st["last"]:
            return
        st["last"] = new
        if cfg.get("proxy.notice", True):
            try:
                island.show_proxy_notice(bool(new), st.get("last_d") or {},
                                         int(cfg.get("proxy.duration_ms", 4600)))
            except Exception:  # noqa: BLE001
                pass

    proxy_notice_timer = QtCore.QTimer(app)
    proxy_notice_timer.setSingleShot(True)
    proxy_notice_timer.setInterval(650)
    proxy_notice_timer.timeout.connect(_finish_proxy_notice)

    def on_clash(d):
        P["ctl"].set_clash(d)
        P["net"].set_clash(d)
        m = d.get("mode")
        if d.get("ok") and clash_state["mode"] and m != clash_state["mode"] and not island.expanded:
            names = {"rule": "规则模式", "global": "全局模式", "direct": "直连模式"}
            island.activity({"glyph": G.GLOBE, "title": "Clash", "sub": names.get(m, m)}, 2.2)
        if d.get("ok"):
            clash_state["mode"] = m
        g = d.get("generic") if isinstance(d.get("generic"), dict) else None
        if g is not None and "active" in g:
            active = bool(g.get("active"))
            st = proxy_state
            st["last_d"] = d
            if not st["seen"]:
                st["seen"] = True
                st["last"] = active
                st["pending"] = active
            elif active != st["pending"]:
                st["pending"] = active
                if active == st["last"]:
                    proxy_notice_timer.stop()
                else:
                    proxy_notice_timer.start()
    ctx.clash.updated.connect(on_clash)

    # ---------------- 系统检测 / 隐私指示灯 ----------------
    ctx.perf.updated.connect(P["sys"].set_data)

    def on_perf_compact(st):
        compact.set_monitor(st)
        if compact.view == "monitor" and not island.expanded:
            island._kick()

    ctx.perf.updated.connect(on_perf_compact)
    compact.set_monitor(getattr(ctx.perf, "state", {}))

    privacy_seen = {(x.get("device"), x.get("app")) for x in ctx.privacy.items}

    def on_privacy(items):
        nonlocal privacy_seen
        compact.set_privacy(items)
        P["sys"].set_privacy(items)
        island._kick()
        now = {(x.get("device"), x.get("app")) for x in items}
        if (now - privacy_seen) and cfg.get("privacy.popup", True):
            try:
                island.show_privacy_notice(items, int(cfg.get("privacy.duration_ms", 5200)))
            except Exception:
                pass
        privacy_seen = now
    ctx.privacy.changed.connect(on_privacy)
    P["sys"].set_privacy(ctx.privacy.items)
    ctx.devices.updated.connect(P["devices"].set_items)
    P["devices"].set_items(ctx.devices.items)

    # ---------------- 文件暂存 / 下载任务 ----------------
    P["msg"].set_downloads(ctx.downloads.active, ctx.downloads.history)
    ctx.downloads.updated.connect(P["msg"].set_downloads)

    def on_download_done(done):
        try:
            island.activity({"glyph": G.CHECK, "title": "下载完成",
                             "sub": (done.get("name") or "")[:30]}, 3.6)
        except Exception:
            pass
    ctx.downloads.finished.connect(on_download_done)


    # ---------------- 消息提醒 ----------------
    def on_notified(n):
        kind = n.get("kind", "other")
        glyph = {"mail": G.MAIL, "qq": G.CHAT, "wechat": G.MESSAGE}.get(kind, G.BELL)
        sub = "新邮件" if kind == "mail" else (n.get("sender") or "新消息")
        compact.pet.react("surprise")
        P["home"].pet.face.react("surprise")
        island.activity({"glyph": glyph, "color": KIND_COLORS.get(kind, KIND_COLORS["other"]),
                         "title": n.get("name", kind), "sub": sub}, 4.0)
        if P["msg"].active:
            P["msg"].refresh()

    def on_counts(c):
        compact.badges = dict(c)
        island.nav.set_badge("msg", sum(c.values()))
        if P["msg"].active:
            P["msg"].refresh()
        island._kick()
    ctx.notify.notified.connect(on_notified)
    ctx.notify.counts_changed.connect(on_counts)
    island.flash.connect(ctx.notify.on_flash)
    ctx.mailcheck.new_mail.connect(lambda user, n: ctx.notify._emit(
        {"kind": "mail", "name": "邮件", "source": "imap", "time": time.time()}))

    def on_mail_detail(item):
        if cfg.get("mail.notice_enabled", True):
            island.show_mail_notice(item, int(cfg.get("mail.notice_duration_ms", 6000)))

    ctx.mailcheck.new_mail_detail.connect(on_mail_detail)
    ctx.agents.changed.connect(P["agents"].set_data)
    ctx.agents.attention.connect(
        lambda info: cfg.get("agents.notice", True) and island.show_agent_notice(
            "need", info, int(cfg.get("agents.notice_duration_ms", 6500))))
    ctx.agents.finished.connect(
        lambda info: cfg.get("agents.notice", True) and island.show_agent_notice(
            "done", info, int(cfg.get("agents.notice_duration_ms", 6500))))

    # ---------------- 股票 ----------------
    ctx.stocks.updated.connect(P["stock"].set_data)

    def on_stock_alert(a):
        pct = a.get("pct") or 0
        col = theme.up() if pct > 0 else theme.down()
        island.activity({"glyph": G.STOCK, "color": col, "title": a.get("name", a.get("code", "")),
                         "sub": a.get("text", ""), "sub_color": col}, 5.0)
    ctx.stocks.alert.connect(on_stock_alert)

    # ---------------- 天气 ----------------
    def on_weather(d):
        P["weather"].set_data(d)
        if d.get("ok") or d.get("temp") is not None:
            g, fam = weather_glyph(d.get("icon"))
            compact.weather = (g, f"{round(d.get('temp', 0))}°", fam)
        island._kick()
    ctx.weather.updated.connect(on_weather)

    # ---------------- 翻译 ----------------
    ctx.translate.finished.connect(ctx.actions.on_translated)
    ctx.translate.failed.connect(ctx.actions.on_trans_failed)

    # ---------------- 实时字幕：收起态显示最新一句 ----------------
    # 收起态两行显示：上面日语、下面中文；有人说话时优先显示，安静几秒后回到原视图（不打断音乐）
    sub_st = {"sid": None}

    def on_partial(jp):
        if jp:
            compact.set_sub(jp=jp)
            island._kick()

    def on_segment(sid, jp):
        if sid != sub_st["sid"]:
            sub_st["sid"] = sid
        compact.set_sub(jp=jp)
        island._kick()

    def on_zh(sid, zh):
        if zh:
            compact.set_sub(zh=zh)
            island._kick()

    def on_running(on):
        compact.set_sub_running(on)
        island._kick()
    ctx.live.partial.connect(on_partial)
    ctx.live.segment.connect(on_segment)
    ctx.live.live_zh.connect(on_zh)
    ctx.live.final_zh.connect(on_zh)
    ctx.live.running_changed.connect(on_running)
    island.play_pause_requested.connect(lambda: ctx.media.play_pause())
    ctx.learn.notice.connect(lambda t: island.activity({"glyph": _G().CHECK, "title": t}, 2.6))
    ctx.live.error.connect(lambda m: island.activity({"glyph": G.LIVE, "title": "实时字幕", "sub": m}, 4))

    # ---------------- 热键 ----------------
    def on_hotkey(name):
        if name == "toggle":
            island.toggle()
        elif name == "translate":
            ctx.actions.translate_clipboard()
        elif name == "clipboard":
            island.toggle("clip")
    island.hotkey.connect(on_hotkey)

    # ---------------- 菜单 / 托盘 ----------------
    def apply_pages():
        island.refresh_pages()
        if "stock" in island.nav.keys():
            ctx.stocks.start()
        else:
            ctx.stocks.stop()

    def set_page_enabled(key, enabled):
        hidden = list(cfg.get("island.hidden_pages") or [])
        if enabled:
            hidden = [k for k in hidden if k != key]
        elif key not in hidden:
            hidden.append(key)
        cfg.set("island.hidden_pages", hidden)
        if key == "stock":
            apply_pages()
        else:
            island.refresh_pages()

    def reload_cfg():
        cfg.load()
        apply_pages()
        theme.set_mode(cfg.get("island.theme", "auto"))
        island.set_shape(cfg.get("island.shape", "notch"), save=False)
        island.register_hotkeys()
        P["home"].build_launcher()
        set_lyric_size(cfg.get("media.lyric_size", LYRIC_SIZE_DEFAULT))
        apply_lyric_options(cfg.get("media.lyric_offset_ms", 0), cfg.get("media.lyric_translation", True),
                            cfg.get("media.lyric_karaoke", True), save=False)
        apply_scene_options()
        ctx.weather.refresh()
        island.activity({"glyph": G.CHECK, "title": "配置已重新加载"}, 1.8)

    def reset_config():
        cfg.reset_to_defaults()
        reload_cfg()

    def import_config(path: str):
        cfg.import_from(path)
        reload_cfg()

    def export_config(path: str):
        cfg.export_to(path)

    def build_menu(menu: QtWidgets.QMenu):
        pm = menu.addMenu("显示页面")
        for page in pages:
            if page.key != "home":
                # styled_menu 把 Qt 自带的 check indicator 宽度设为 0，
                # 这里和主菜单其它已启用项一样，用文字前缀显示勾选状态。
                enabled = page.key in island.nav.keys()
                action = pm.addAction(("✓  " if enabled else "    ") + page.title)
                action.triggered.connect(lambda _=False, k=page.key: set_page_enabled(k, k not in island.nav.keys()))
        menu.addAction("编辑配置 config.json").triggered.connect(lambda: os.startfile(str(CONFIG_PATH)))  # noqa: S606
        menu.addAction("重新加载配置").triggered.connect(reload_cfg)
        lm = menu.addMenu("歌词大小")
        cur_px = compact.lyric_px
        for px in (11, 13, 16, 20, 26):
            a = lm.addAction(("✓  " if cur_px == px else "    ") + f"{px}px")
            a.triggered.connect(lambda _=False, p=px: set_lyric_size(p, True))
        if cur_px not in (11, 13, 16, 20, 26):
            a = lm.addAction(f"当前 · {cur_px}px")
            a.setEnabled(False)
        tm = menu.addMenu("主题")
        for mode, label in THEME_NAMES:
            a = tm.addAction(("✓  " if cfg.get("island.theme") == mode else "    ") + label)
            a.triggered.connect(lambda _=False, m=mode: (cfg.set("island.theme", m), theme.set_mode(m)))
        em = menu.addMenu("展开方式")
        for mode, label in (("hover", "悬停展开"), ("always", "常驻展开"), ("never", "长关")):
            a = em.addAction(("✓  " if island.expand_mode() == mode else "    ") + label)
            a.triggered.connect(lambda _=False, m=mode: island.set_expand_mode(m))
        a = menu.addAction("收起时显示极简细边")
        a.setCheckable(True)
        a.setChecked(island.edge_strip)
        a.triggered.connect(island.set_edge_strip)
        sm = menu.addMenu("收起形态")
        for shape, label in (("notch", "顶部刘海"), ("capsule", "悬浮胶囊"), ("indicator", "极简指示条")):
            a = sm.addAction(("✓  " if island.shape == shape else "    ") + label)
            a.triggered.connect(lambda _=False, s=shape: island.set_shape(s, True))
        a = menu.addAction(("✓  " if island.passthrough() else "    ") + "可穿透")
        a.triggered.connect(lambda: island.set_passthrough(not island.passthrough()))
        a = menu.addAction(("✓  " if island.capture_visible() else "    ") + "参与截图")
        a.triggered.connect(lambda: island.set_capture_visible(not island.capture_visible()))
        a = menu.addAction(("✓  " if autostart_enabled() else "    ") + "开机自启")
        a.triggered.connect(lambda: set_autostart(not autostart_enabled()))
        menu.addAction("打开数据目录").triggered.connect(lambda: os.startfile(str(DATA_DIR)))  # noqa: S606
        # 菜单样式隐藏了 Qt 自带的 check indicator，沿用本菜单的“✓ 前缀”写法显示勾选状态。
        menu.addSeparator()
        menu.addAction("退出 lumaisle").triggered.connect(app.quit)

    def open_settings(_checked=False, *, tab=None):
        """齿轮 / 灵动岛右键 / 托盘菜单统一进入刘海展开面板。"""
        island.set_fullscreen_hidden(False)
        island.showNormal()
        island.show()
        if island.expanded:
            island.show_page("settings")
        else:
            island.expand("settings")
        if tab == "更新":
            settings_page.open_update_tab()
        island.raise_()

    def show_menu(_pos=None):
        open_settings()

    island.menu_requested.connect(show_menu)
    ctx.reload_cfg = reload_cfg
    ctx.reset_config = reset_config
    ctx.import_config = import_config
    ctx.export_config = export_config
    ctx.register_hotkeys = lambda: island.register_hotkeys()
    ctx.set_page_enabled = set_page_enabled
    ctx.set_lyric_size = set_lyric_size
    ctx.lyric_px = lambda: compact.lyric_px
    ctx.apply_lyric_options = apply_lyric_options
    ctx.open_config = lambda: os.startfile(str(CONFIG_PATH))  # noqa: S606
    ctx.open_data_dir = lambda: os.startfile(str(DATA_DIR))  # noqa: S606
    ctx.autostart_enabled = autostart_enabled
    ctx.set_autostart = lambda: set_autostart(not autostart_enabled())
    ctx.quit_app = app.quit
    ctx.open_settings = open_settings
    # 导航：「主页」标签放在播放器封面正上方
    def nav_anchor():
        m = P["home"].media
        if m.width() < 10:
            return None
        g = m.mapToGlobal(QtCore.QPoint(m.width() // 2, 0))
        return island.nav.mapFromGlobal(g).x()
    island.nav.anchor_fn = nav_anchor

    # 主页的「保持展开」「可穿透」按钮
    home = P["home"]
    MODE_UI = {"hover": (G.EYE, "悬停展开"), "always": (G.PIN, "常驻展开"), "never": (G.EYE_OFF, "长关")}
    NEXT = {"hover": "always", "always": "never", "never": "hover"}
    # 按钮只在 常驻展开 ↔ 悬停展开 之间切换；长关用双击灵动岛切换
    home.a_pin.clicked.connect(lambda: island.set_expand_mode("hover" if island.expand_mode() == "always" else "always"))
    home.a_pt.clicked.connect(lambda: island.set_passthrough(not island.passthrough()))

    def on_mode(mode):
        # 按钮只表示 常驻展开 / 悬停展开；长关不在按钮上显示
        if mode == "never":
            mode = "hover"
        g, label = MODE_UI.get(mode, MODE_UI["hover"])
        home.a_pin.set_on(mode == "always", g, label)

    def on_pt(on):
        home.a_pt.set_on(on, None, "可穿透")
    island.mode_changed.connect(on_mode)
    island.passthrough_changed.connect(on_pt)
    on_mode(island.expand_mode())
    home.a_pt.set_on(island.passthrough(), None, "可穿透")
    _tray_icon_file = ROOT / "assets" / "brand" / "lumaisle.ico"
    _tray_icon = QtGui.QIcon(str(_tray_icon_file)) if _tray_icon_file.exists() else QtGui.QIcon(glyph_pixmap(G.APPS, 32, QtGui.QColor("#4f8cff")))
    tray = QtWidgets.QSystemTrayIcon(_tray_icon, app)
    tray.setToolTip("LumaIsle 灵动岛")
    tmenu = QtWidgets.QMenu()
    def foreground_island():
        island.set_fullscreen_hidden(False)
        island.showNormal()
        island.expand()
        island.raise_()
        island.request_focus()

    def build_apps_menu(menu):
        import psutil
        menu.clear()
        windows = ctx.windows.list_windows()
        for window in windows:
            action = menu.addAction(window["title"].replace("&", "&&"))
            action.triggered.connect(lambda _, h=window["hwnd"]: ctx.windows.activate(h))
        visible = {w["exe"].lower() for w in windows}
        running = {(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}
        for exe in cfg.get("apps.restore_hotkey") or {}:
            if exe.lower() in running - visible:
                action = menu.addAction(exe)
                action.triggered.connect(lambda _, e=exe: ctx.windows.restore_running(e))
        if not menu.actions():
            menu.addAction("没有可唤醒的窗口").setEnabled(False)

    def build_tray_menu():
        tmenu.clear()
        act = tmenu.addAction("检查更新")
        act.triggered.connect(check_updates_from_tray)
        label = "取消点击穿透" if island.passthrough() else "开启点击穿透"
        act = tmenu.addAction(label)
        act.triggered.connect(lambda _checked=False: island.set_passthrough(not island.passthrough()))
        tmenu.addSeparator()
        tmenu.addAction("打开 LumaIsle 设置").triggered.connect(lambda _checked=False: open_settings())
        tmenu.addAction("展开 / 收起").triggered.connect(lambda _checked=False: island.toggle())
        tmenu.addSeparator()
        tmenu.addAction("退出 LumaIsle").triggered.connect(lambda _checked=False: app.quit())

    def check_updates_from_tray(_checked=False):
        # 更新设置统一在刘海屏设置面板内展示并执行，不再打开单独窗口。
        open_settings(tab="更新")
        settings_page._check_update()

    def on_tray_activated(reason):
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Context:
            return  # 右键由 QSystemTrayIcon 弹出托盘菜单 tmenu
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick:
            open_settings()
        elif reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            island.toggle()

    tmenu.aboutToShow.connect(build_tray_menu)
    build_tray_menu()
    tray.setContextMenu(tmenu)
    tray.activated.connect(on_tray_activated)
    tray.show()

    # ---------------- 收起态自动场景：音乐歌词 / 空闲时间小脸轮换 / 手动覆盖过期 ----------------
    def scene_tick():
        if island.expanded or island.passthrough():
            return
        if compact.auto_scene_tick():
            island._kick()
    scene_timer = QtCore.QTimer(app, interval=1000, timeout=scene_tick)
    scene_timer.start()

    # ---------------- 全屏时隐藏 ----------------
    _hidden_state = [False]
    def check_fullscreen():
        if not cfg.get("island.hide_fullscreen", True):
            _hidden_state[0] = False
            island.set_fullscreen_hidden(False)
            ctx.lifecycle.set_context(bool(island.expanded), False)
            return
        try:
            _hidden_state[0] = ctx.windows.foreground_is_fullscreen(int(island.winId()))
            island.set_fullscreen_hidden(_hidden_state[0])
            ctx.lifecycle.set_context(bool(island.expanded), _hidden_state[0])
        except Exception:  # noqa: BLE001
            pass
    fs_timer = QtCore.QTimer(app, interval=1000, timeout=check_fullscreen)

    # ---------------- 启动 ----------------
    def _restart_for_hotfix(version):
        """热修复写入 state.json 后延迟重新拉起自己，让新模块在下次启动生效。"""
        try:
            import subprocess
            import sys
            launcher = str(ROOT / "lumaisle.vbs")
            # 不用 cmd /c + 多层引号（Windows 会把空标题误解析成路径并弹出“找不到 \\”）。
            # 让一个独立的小进程等旧进程退出后再通过 wscript 启动 VBS 启动器。
            helper = (
                "import time,subprocess,sys; time.sleep(2.0); "
                "subprocess.Popen(['wscript.exe', sys.argv[1]], "
                "creationflags=0x08000000, close_fds=True)"
            )
            subprocess.Popen(
                [sys.executable, "-c", helper, launcher],
                creationflags=0x00000008,  # DETACHED_PROCESS
                close_fds=True,
            )
        except Exception:
            traceback.print_exc()
        QtCore.QTimer.singleShot(120, app.quit)

    ctx.hotfix.applied.connect(_restart_for_hotfix)
    island.show()
    _names = ["media", "audio", "update", "hotfix", "brightness", "radio", "windows", "notify", "weather", "clash",
              "translate", "clipboard", "mailcheck", "learn", "perf", "privacy", "devices",
              "stash", "downloads", "agents"]
    if "stock" in island.nav.keys():
        _names.append("stocks")
    ctx.lifecycle.start(_names)
    ctx.lifecycle.set_context(bool(island.expanded), False)
    def _on_expanded(expanded):
        ctx.lifecycle.set_context(bool(expanded), _hidden_state[0])
    island.expanded_changed.connect(_on_expanded)
    fs_timer.start()

    def shutdown():
        ctx.live.stop(wait=True)
        try:
            restore_system_state()
        except Exception:
            pass
        ctx.lifecycle.stop()
        cfg.save()
        lock.unlock()
    app.aboutToQuit.connect(shutdown)
    return app.exec()
