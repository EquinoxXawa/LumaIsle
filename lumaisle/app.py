# -*- coding: utf-8 -*-
"""lumaisle 入口：创建服务、页面、灵动岛，把信号连成"活动"提示。"""
from __future__ import annotations

import os
import sys
import time
import traceback
import winreg
from _ctypes import COMError
from functools import lru_cache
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
        self._trans_source = ''
        self._trans_partial = ''
        self._trans_at = 0.
        self._trans_show_page = False

    def translate_clipboard(self, show_page: bool = False):
        text = QtGui.QGuiApplication.clipboard().text().strip()
        if not text:
            self.ctx.island.activity({"glyph": _G().TRANSLATE, "title": "剪贴板里没有文字"}, 2.0)
            return
        self.translate_text(text, show_page)

    def translate_text(self, text: str, show_page: bool = False):
        text = text.strip()[:4000]
        if not text:
            return
        rid = self.ctx.translate.translate(text)
        self._trans_req = rid
        self._trans_partial = ''
        self._trans_at = time.monotonic()
        self.ctx.island.orbit.discard('stream')
        self._trans_source = text if not show_page else ''
        self._trans_show_page = show_page
        self.ctx.pages["trans"].start(text, rid)
        isl = self.ctx.island
        if show_page:
            isl.expand("trans")

    def on_delta(self, rid, piece):
        if rid != self._trans_req or self._trans_show_page or self.ctx.island.expanded or self.ctx.island.quiet:
            return
        from .services.session_events import result_excerpt
        self._trans_partial = (self._trans_partial + piece)[:900]
        now = time.monotonic()
        if now - self._trans_at < .4:
            return
        self._trans_at = now
        value = result_excerpt(self._trans_partial)
        if value:
            self.ctx.island.activity(dict(glyph=_G().TRANSLATE,orbit='stream',title='翻译中',body=value,
                                          target='trans',item=rid,passive=True),4.)

    def on_translated(self, rid: int, out: str):
        from .ui.theme import G
        isl = self.ctx.island
        if rid != self._trans_req:
            return
        isl.orbit.discard('stream')
        self._trans_partial = ''
        source, self._trans_source = self._trans_source, ''
        if isl.expanded:
            if isl._page_key!='trans':
                isl.activity(dict(orbit='translate',title='翻译完成',glyph=G.TRANSLATE,target='trans'))
            return
        from .services.session_events import result_excerpt
        first = " ".join(out.split())
        original = result_excerpt(source)
        result = result_excerpt(out) or '译文已就绪，请进入翻译页查看。'
        body = f'译文  {result}' + (f'\n原文  {original}' if original else '')
        isl.activity({"glyph": G.TRANSLATE, "title": first[:60], "sub": "", "target": "trans", "cue": "translate", "body": body,
                      "actions": (("复制译文","copy_translation"),), "payload": out,
                      "item": rid, "passive": True}, min(12.0, 3.5 + len(first) * 0.12))

    def on_trans_failed(self, rid: int, err: str):
        from .ui.theme import G
        if rid != self._trans_req:
            return
        self._trans_source = self._trans_partial = ''
        self.ctx.island.orbit.discard('stream')
        if self.ctx.island.expanded:
            self.ctx.island.activity(dict(orbit='error',title='翻译失败',glyph=G.TRANSLATE,tone='error',target='trans'))
        else:
            from .services.session_events import result_excerpt
            err = result_excerpt(str(err)) or '请检查网络或翻译服务设置。'
            self.ctx.island.activity({"glyph": G.TRANSLATE, "title": "翻译失败", "status": "error", "orbit": "error", "tone": "error", "sub": err,
                                      "body": str(err)+"\n打开翻译页检查服务后重试。", "target": "trans", "item": rid, "passive": True}, 4)


def _G():
    from .ui.theme import G
    return G


def _registered_autostart() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, "LumaIsle")[0]
    except OSError:
        return ""


def _matches_logon_task(definition, user: str, domain: str) -> bool:
    """只接管当前用户为本目录配置的单一、普通权限登录动作。"""
    account = f"{domain}\\{user}".casefold()
    principal = definition.Principal
    if (principal.LogonType != 3 or principal.RunLevel != 0  # InteractiveToken / LUA
            or principal.UserId.casefold() not in (user.casefold(), account)
            or definition.Actions.Count != 1 or definition.Triggers.Count != 1):
        return False
    action = definition.Actions.Item(1)
    trigger = definition.Triggers.Item(1)
    return (trigger.Type == 9 and trigger.Enabled and trigger.UserId.casefold() == account
            and action.Type == 0 and action.WorkingDirectory.casefold() == str(ROOT).casefold()
            and f'"{action.Path}" {action.Arguments}'.casefold() == _autostart_cmd().casefold())


@lru_cache(maxsize=1)
def _logon_task():
    """仅识别已存在的登录任务，不自动创建。设置页频繁刷新，复用主线程 COM 句柄。"""
    try:
        from comtypes.client import CreateObject
        service = CreateObject("Schedule.Service", dynamic=True)
        service.Connect()
        task = service.GetFolder("\\").GetTask("LumaIsle - 当前用户登录启动")
        if _matches_logon_task(task.Definition, service.ConnectedUser, service.ConnectedDomain):
            return task
    except (ImportError, OSError, COMError, AttributeError):
        pass  # 未配置任务的普通安装仍走 Run。
    return None


def autostart_enabled() -> bool:
    task = _logon_task()
    if task is not None:
        try:
            return bool(task.Enabled)
        except (OSError, COMError):
            _logon_task.cache_clear()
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
    """只维护指向当前工程的光屿启动项，不修改其他应用的注册信息。"""
    if _logon_task() is not None:
        return  # 不要重新启用已停用的旧 Run 项或被用户关闭的登录任务。
    cur = _registered_autostart().casefold()
    ours = (str(ROOT) + os.sep).casefold() in cur
    if ours and cur != _autostart_cmd().casefold():
        try:
            set_autostart(True)
        except OSError:
            pass
    elif ours:
        _set_startup_approved(True)


def set_autostart(on: bool):
    # 写入前重新核对任务归属，避免修改运行期间被替换的同名任务。
    _logon_task.cache_clear()
    task = _logon_task()
    if task is not None:
        task.Enabled = bool(on)
        return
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
    from .services.lyrics import LyricsService, track_offset, calibration_key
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
    from .ui.pages.messages import MessagesPage
    from .ui.pages.lyrics_view import LyricsPage
    from .ui.anim import Motion
    from .ui.theme import KIND_COLORS, THEME_NAMES, G, resolve_mode, theme
    from .ui.widgets import animate_popup, glyph_pixmap
    from .core.lifecycle import ServiceManager

    install_recovery()
    restore_system_state()
    Motion.configure(cfg.get("island.reduce_motion"))
    theme.set_mode(cfg.get("island.theme", "auto"))
    from .ui.hub import Hub
    from .ui.pages.portal import Finder, Today, Diagnostics
    from .ui.pages.onboarding import Welcome
    from .ui.pages.music_room import MusicPage
    from .ui.pages.modules import ModulePage
    from .ui.pages.studio import Studio, install_skin
    from .core.start_guard import healthy
    if cfg.get('hub.custom_theme'):
        try:
            install_skin(cfg.get('hub.custom_theme'))
            theme.set_mode(cfg.get('island.theme'))
        except ValueError:
            pass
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
    ctx.windows.notice.connect(lambda t: ctx.island and ctx.island.activity({"glyph": _G().MESSAGE, "title": "应用唤醒失败", "body":t, "orbit":"error", "tone":"error", "target":"settings", "item":"advanced"}, 5.0))
    ctx.island = None

    pages = [HomePage(ctx), MessagesPage(ctx), StocksPage(ctx), WeatherPage(ctx), ProxyPage(ctx),
             SystemPage(ctx), DeviceBatteryPage(ctx), ControlsPage(ctx),
             ClipboardPage(ctx), TranslatePage(ctx), LyricsPage(ctx),
             PrivacyNoticePage(ctx), ProxyNoticePage(ctx), MailNoticePage(ctx), AgentNoticePage(ctx),
             AgentPage(ctx), MailAccountsPage(ctx), MusicPage(ctx), Finder(ctx), Today(ctx),
             Studio(ctx), ModulePage(ctx), Diagnostics(ctx), Welcome(ctx)]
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
    from .services.desktop_events import DesktopEvents
    from .ui.signal_flow import protected
    from .ui.widgets import fmt_bytes
    ctx.desktop = DesktopEvents(app)
    compact = island.compact
    from .services.spectrum import Spectrum
    compact.spectrum = Spectrum()
    # 同一张小脸在两种形态之间延续表情；紧凑按压形变只在对应绘制时生效。
    P["home"].pet.face = P["welcome"].pet.face = compact.pet
    island.work.changed.connect(P["home"].update_work)
    P["trans"].progress.connect(island.work.translation)
    island.quiet_changed.connect(settings_page.update_quiet)
    ctx.lifecycle = ServiceManager(app)
    for _name, _svc, _essential, _group in (
        ("media", ctx.media, True, "core"), ("audio", ctx.audio, True, "core"),
        ("update", ctx.update, True, "background"),
        ("hotfix", ctx.hotfix, True, "background"),
        ("brightness", ctx.brightness, True, "core"), ("radio", ctx.radio, True, "core"),
        ("windows", ctx.windows, True, "core"), ("notify", ctx.notify, True, "core"),
        ("translate", ctx.translate, True, "core"), ("clipboard", ctx.clipboard, True, "core"),
        ("mailcheck", ctx.mailcheck, True, "core"), ("learn", ctx.learn, True, "core"),
        ("agents", ctx.agents, True, "core"),
        ("privacy", ctx.privacy, True, "privacy"), ("stash", ctx.stash, True, "core"),
        ("downloads", ctx.downloads, True, "core"),
        ("desktop", ctx.desktop, True, "core"),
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
    def sync_offset():
        single = track_offset(compact.media)
        global_ms = int(cfg.get("media.lyric_offset_ms", 0))
        compact.lyric_offset_ms = global_ms + single
        compact.lyric_offset_ms += cfg.get('hub.player_offsets', {}).get(compact.media.get('app_id') or 'default', 0)
        home_ui.set_lyric_options(single, compact.lyric_translation, compact.lyric_karaoke)
        home_ui.btn_off_minus.setEnabled(bool(compact.media.get("title")))
        home_ui.btn_off_plus.setEnabled(bool(compact.media.get("title")))
        settings_page.show_track_offset(single, bool(compact.media.get("title")))

    def adjust_track(delta):
        track_offset(compact.media, delta, reset=not delta)
        sync_offset()
        P["lyrics"].refresh()
        island._kick()

    ctx.adjust_track = adjust_track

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
        if tr and cfg.get('media.online', True) and compact.lyrics and compact.lyrics.retry_translation:
            ctx.lyrics.get(compact.media)
        sync_offset()
        P["lyrics"].refresh()
        island._kick()
    home_ui.btn_trans.clicked.connect(lambda: apply_lyric_options(translation=not compact.lyric_translation))
    home_ui.btn_karaoke.clicked.connect(lambda: apply_lyric_options(karaoke=not compact.lyric_karaoke))
    home_ui.btn_off_minus.clicked.connect(lambda: adjust_track(100))
    home_ui.btn_off_plus.clicked.connect(lambda: adjust_track(-100))
    apply_lyric_options(cfg.get("media.lyric_offset_ms", 0), cfg.get("media.lyric_translation", True),
                        cfg.get("media.lyric_karaoke", True), save=False)

    # ---------------- 媒体 ----------------
    media_st = {"key": None, "lyr": None, "playing": False}

    def update_lyrics(m):
        k = ctx.lyrics.key(m) if m.get("title") else None
        if k is None:
            # 短暂缺标题时保留画面，真正结束会话时停止重试。
            if not m.get("has_session"):
                ctx.lyrics.reset()
                media_st["lyr"] = None
                compact.set_lyrics(None)
            return
        if not cfg.get("media.lyrics", True):
            ctx.lyrics.reset()
            media_st["lyr"] = None
            compact.set_lyrics_state("none")
            return
        if k != media_st["lyr"]:
            media_st["lyr"] = k
            compact.set_lyrics(None)
            compact.set_lyrics_state("loading")
        tracks = ctx.hub.local_lyrics(m)
        if tracks and tracks.get('pending'):
            compact.set_lyrics_state('loading')
            return
        lyr = (tracks or {}).get('main')
        if not lyr and (m.get('kind','music')!='music' or not cfg.get('media.online',True)):
            ctx.lyrics.reset()
            compact.set_lyrics_state('none')
            return
        if lyr:ctx.lyrics.reset()
        else:lyr=ctx.lyrics.get(m)
        lyr = ctx.hub.decorate(lyr, tracks)
        if lyr is not None:
            if compact.lyrics is not lyr:
                compact.set_lyrics(lyr)
        elif ctx.lyrics.cached(k) or ctx.lyrics.waiting_for_metadata():
            compact.set_lyrics_state("none")
        elif compact._lyr_state != "error":
            compact.set_lyrics_state("loading")

    def on_lyrics_ready(k):
        if k == media_st["lyr"]:
            if compact._lyr_state == "error":
                island.react("done")
            update_lyrics(compact.media)
            P["lyrics"].refresh()
            island._kick()
    ctx.lyrics.ready.connect(on_lyrics_ready)

    def on_lyrics_failed(k):
        if not cfg.get('media.online',True) or compact.media.get('kind','music')!='music':return
        if (getattr(ctx.hub,'local',None) or {}).get('main'):
            return
        if k == media_st["lyr"]:
            if media_st.get('warned') != k and compact.playing():
                media_st['warned'] = k
                island.activity(dict(orbit='lyrics',title='歌词暂时不可用',body='后台会继续重试。',glyph=G.MUSIC,
                                     target='lyrics',actions=(('立即重试','retry_lyrics'),),payload=k),4.)
            # 连续失败时提供手动入口；后台仍按退避间隔重试。
            compact.set_lyrics_state("error")
            P["lyrics"].refresh()
            island._kick()
    ctx.lyrics.failed.connect(on_lyrics_failed)

    def retry_lyrics():
        if ctx.lyrics.retry_now(media_st["lyr"]):
            compact.set_lyrics_state("loading")
            P["lyrics"].refresh()
            island._kick()
            return True
        return False
    P["lyrics"].retry.clicked.connect(retry_lyrics)

    def on_media(m):
        present = bool(compact.media.get('title'))
        player = compact.media.get('app_id')
        compact.set_media(m)
        key = calibration_key(m)
        if media_st["key"] != key:
            if key and media_st['key'] and m.get('title') and m.get('playing') and cfg.get('signals.track',False):
                island.activity(dict(orbit='track',title='正在播放',glyph=G.MUSIC,target='lyrics',
                                     body=' · '.join(filter(None,(m.get('title'),m.get('artist'))))),3.)
            media_st["key"] = key
            sync_offset()
        P["home"].media.set_media(m)
        if player != m.get('app_id'):
            sync_offset()
        if present != bool(m.get('title')):
            P['home'].reflow()
            if island.expanded and island._page_key == 'home':
                island.page_size_changed()
        update_lyrics(m)
        P["lyrics"].refresh()
        # 自动场景：音乐播放 → 显示歌词；暂停/切歌保留 pause_hold_s 秒后回落空闲场景
        compact.auto_scene_tick()
        media_st["playing"] = bool(m.get("playing") and m.get("title"))
        island._kick()
    ctx.media.changed.connect(on_media)

    def on_cover(img):
        compact.set_cover(img)
        compact.large_art = QtGui.QPixmap.fromImage(img) if isinstance(img, QtGui.QImage) else img
        P["home"].media.set_cover(img)
        P["lyrics"].refresh()
        island._kick()
    ctx.media.cover_changed.connect(on_cover)

    # ---------------- 音量（外部改动也弹出提示，像手机一样） ----------------
    vol_state = {"init": True, "last": None}

    def on_volume(v, muted):
        P["ctl"].set_volume(v, muted)
        P["music"].set_volume(v, muted)
        if vol_state['last'] is None or muted != vol_state['last'][1]:
            P["home"].set_muted(muted)
        key = (round(v, 3), muted)
        if vol_state["init"]:
            vol_state["init"] = False
        elif key != vol_state["last"]:
            act = {"type": "volume", "glyph": G.MUTE if muted else G.VOLUME, "value": v, "muted": muted}
            if not island.expanded and compact.activity and compact.activity.get("type") == "volume":
                compact.update_activity(**act, until=time.monotonic() + 1.8)
            else:
                island.activity(act, 1.8)
        vol_state["last"] = key
    ctx.audio.volume_changed.connect(on_volume)
    compact.set_view(cfg.get("island.compact_view", "clock"))

    def apply_scene_options(save: bool = False):
        compact.fx.reload()
        compact.load_modules()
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
    brightness_cache = {}

    def on_brightness(monitors):
        P["ctl"].set_brightness(monitors)
        levels = {m['id']: m['brightness'] for m in monitors if m.get('brightness') is not None}
        ids = [k for k,v in levels.items() if k in brightness_cache and brightness_cache[k] != v]
        changed = [levels[k] for k in ids]
        brightness_cache.clear()
        brightness_cache.update(levels)
        if not changed:
            return
        value = sum(changed)/len(changed)/100.
        if not island.expanded and compact.activity and compact.activity.get('type') == 'brightness':
            compact.update_activity(value=value, until=time.monotonic()+1.8)
        else:
            device = ids[0] if len(ids)==1 else None
            label = next((m.get('name') for m in monitors if m['id']==device),'全部显示器')
            island.activity({'type':'brightness','glyph':G.SUN,'value':value,'device':device,
                             'name':label if len(monitors)>1 else ''},1.8)
    ctx.brightness.changed.connect(on_brightness)
    ctx.radio.changed.connect(P["ctl"].set_radio)

    # ---------------- Clash ----------------
    clash_state = {"mode": None, "node": None, "broken":None}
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
        P["net"].set_clash(d)
        m = d.get("mode")
        if d.get("ok") and clash_state["mode"] and m != clash_state["mode"]:
            names = {"rule": "规则模式", "global": "全局模式", "direct": "直连模式"}
            if cfg.get('proxy.notice',True):
                island.activity(dict(glyph=G.GLOBE,title='代理模式',sub=names.get(m,m),orbit='proxy',target='net'),2.2)
        if d.get("ok"):
            old, node = clash_state['node'], d.get('node')
            if old and node and old!=node and cfg.get('proxy.notice',True):
                delay=d.get('delay')
                body=f'{old}  →  {node}' + (f'  ·  {delay} ms' if isinstance(delay,(int,float)) and delay>0 else '')
                island.activity(dict(glyph=G.GLOBE,title='节点切换',body=body,orbit='proxy',target='net'),3.)
            clash_state.update(mode=m,node=node)
        g = d.get("generic") if isinstance(d.get("generic"), dict) else None
        if g is not None and "active" in g:
            active = bool(g.get("active"))
            broken = bool(g.get('system_proxy') and g.get('proxy_listening') is False)
            if broken and clash_state['broken'] is False and cfg.get('proxy.notice',True):
                island.show_proxy_notice(active,d)
            clash_state['broken']=broken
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
        if not island.expanded and (compact.view == "monitor" or {"cpu", "net"}.intersection(compact.visible_modules())):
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
        if protected(items):
            island.orbit.redact()
            island.nav.feedback.redact()
            island._later.clear()
            island._notice_queue.clear()
            if island._notice_key and island._notice_key != 'privacy_notice':
                island._finish_notice()
            if compact.activity and compact.activity.get('passive'):
                compact.activity=None
        if not items:
            island.orbit.discard('privacy')
        if items and now!=privacy_seen and cfg.get("privacy.popup", True) and (now-privacy_seen or
                island.orbit.current and island.orbit.current.source=='privacy'):
            try:
                island.show_privacy_notice(items, int(cfg.get("privacy.duration_ms", 5200)))
            except Exception:
                pass
        elif island._notice_key == "privacy_notice":
            if items:
                P["privacy_notice"].set_items(items)
            else:
                island._finish_notice("privacy_notice")
        privacy_seen = now
    ctx.privacy.changed.connect(on_privacy)
    P["sys"].set_privacy(ctx.privacy.items)
    known_devices = None
    low_devices = set()

    def on_devices(items):
        nonlocal known_devices
        P["devices"].set_items(items)
        current = {(v.get('kind'), v.get('name')) for v in items}
        if known_devices is not None and 'devices' in island.nav.keys():
            added=current-known_devices
            for item in items:
                if (item.get('kind'),item.get('name')) not in added:
                    continue
                level=item.get('level')
                battery=f'电量 {level}%' if level is not None else '设备已连接'
                island.activity(dict(glyph=G.BT,title=item.get('name') or '无线设备',sub=battery,
                                     gauge=level/100. if level is not None else None,
                                     tone='warning' if level is not None and level<=20 else 'info',
                                     cue='device',target='devices',passive=True),2.6)
        # 20% 以下只提醒一次，充至 25% 才重新布防，避免临界值抖动。
        for item in items:
            key = item.get('kind'), item.get('name')
            level = item.get('level')
            if level is None:
                continue
            if level >= 25:
                low_devices.discard(key)
            if level <= 20 and key not in low_devices:
                low_devices.add(key)
                if (known_devices is not None and key in known_devices
                        and 'devices' in island.nav.keys() and cfg.get('orbit.device', True)):
                    island.activity({'glyph': G.BOLT, 'title': item.get('name') or '无线设备',
                                     'sub': f'低电量 {level}%', 'gauge':level/100., 'cue': 'device', 'target': 'devices',
                                     'passive': True, 'tone': 'warning'}, 4.)
        if known_devices and known_devices-current and 'devices' in island.nav.keys():
            names = '、'.join(str(name) for _, name in known_devices-current)
            island.activity(dict(glyph=G.BT,title=names,sub='设备不再上报',orbit='device',target='devices'),3.)
        known_devices = current
    ctx.devices.updated.connect(on_devices)
    P["devices"].set_items(ctx.devices.items)

    # ---------------- 文件暂存 / 下载任务 ----------------
    P["msg"].set_downloads(ctx.downloads.active, ctx.downloads.history)
    ctx.downloads.updated.connect(P["msg"].set_downloads)
    ctx.downloads.updated.connect(island.work.downloads)
    seen_downloads = None
    def download_start(active,history):
        nonlocal seen_downloads
        current={item.get('path') for item in active}
        for item in active:
            path=item.get('path')
            if path and not item.get('settling') and path not in (seen_downloads or set()):
                island.activity(dict(glyph=G.DOWN,title='正在下载',body=item.get('name') or '新文件',
                                     orbit='transfer',target='msg',item=('download',path)),2.5)
        seen_downloads = current
        if not active or not any(not d.get('settling') for d in active):
            island.orbit.discard('transfer')
            island._later.pop('transfer',None)
    ctx.downloads.updated.connect(download_start)
    island.work.downloads(ctx.downloads.active, ctx.downloads.history)

    def on_download_done(done):
        island.react("done")
        try:
            island.activity({"glyph": G.CHECK, "title": "下载完成", "cue": "download", "target": "msg", "passive": True,
                             "item": ("download", done.get("path") or done.get("name")),
                             "sub": (done.get("name") or "")[:30], "body": done.get("name") or "",
                             "payload":done.get('path'),"actions":(('打开目录','folder'),('下载记录','details')),
                             "size":fmt_bytes(done.get('size',0))}, 3.6)
        except Exception:
            pass
    ctx.downloads.finished.connect(on_download_done)
    # 只有明确的下载失败信号才触发疑惑；临时文件消失也可能是用户取消。
    ctx.update.download_failed.connect(lambda _: island.react('failed'))


    # ---------------- 消息提醒 ----------------
    def on_notified(n):
        if n.get('source') == 'imap' and cfg.get('mail.notice_enabled', True):
            return  # IMAP 详情已直接弹出，不在收起后重复显示通用邮件条
        kind = n.get("kind", "other")
        glyph = {"mail": G.MAIL, "qq": G.CHAT, "wechat": G.MESSAGE}.get(kind, G.BELL)
        from .services.session_events import result_excerpt
        sub = "新邮件" if kind == "mail" else (n.get("sender") or "新消息")
        sender = n.get('sender') or n.get('from') or ''
        body = '\n'.join(filter(None, (str(sender), result_excerpt(n.get('text') or n.get('subject')))))
        island.react("mail" if kind == 'mail' else "surprise")
        source='mail' if kind=='mail' else 'message'
        name=n.get('name')
        seconds=cfg.get('notify.durations',{}).get(name,4.)
        if island.compact.fx.fullscreen and name in cfg.get('notify.fullscreen_muted',[]):return
        island.activity({"glyph":glyph,"orbit":source,"cue":None if name in cfg.get('notify.muted',[]) else source,
                         "_logged":not ctx.notify.keep(n),"color": KIND_COLORS.get(kind, KIND_COLORS["other"]),
                         "title": n.get("name", kind), "sub": sub, "body": body, "target": "msg", "payload":kind,
                         "actions":(('打开应用','source'),) if kind in ('qq','wechat') else (), "item": n.get("event_id"), "passive": True}, seconds)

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
    from .services.task_inbox import Inbox
    ctx.inbox=Inbox(ctx)
    ctx.agents.changed.connect(ctx.inbox.accept)
    ctx.agents.attention.connect(lambda _: cfg.get("agents.notice", True) and island.react("need"))
    ctx.agents.finished.connect(lambda _: cfg.get("agents.notice", True) and island.react("done"))
    def agent_notice(kind, info):
        if not cfg.get("agents.notice", True):
            return
        result = ctx.agents.result_for(info) if cfg.get('agents.preview', True) else ''
        island.show_agent_notice(kind, dict(info, result=result), int(cfg.get("agents.notice_duration_ms", 3000)))
    ctx.agents.attention.connect(lambda info: agent_notice('need', info))
    ctx.agents.finished.connect(lambda info: agent_notice('done', info))

    # ---------------- 股票 ----------------
    ctx.stocks.updated.connect(P["stock"].set_data)

    def on_stock_alert(a):
        pct = a.get("pct") or 0
        col = theme.up() if pct > 0 else theme.down()
        island.activity({"glyph": G.STOCK, "color": col, "title": a.get("name", a.get("code", "")), "passive": True, "orbit":"stock", "target":"stock",
                         "body": (a.get('text') or '')+(f" · 现价 {a['price']:g}" if a.get('price') is not None else ''),
                         "sub": a.get("text", ""), "sub_color": col}, 5.0)
    ctx.stocks.alert.connect(on_stock_alert)

    # ---------------- 天气 ----------------
    weather_status = {"failed": False}

    def on_weather(d):
        P["weather"].set_data(d)
        P["home"].set_weather(d)
        if d.get("ok") or d.get("temp") is not None:
            if weather_status["failed"]:
                island.react("done")
            weather_status["failed"] = False
            g, fam = weather_glyph(d.get("icon"))
            compact.weather_code = str(d.get("icon") or "")
            compact.sunrise = d.get('sunrise') or 0.
            compact.sunset = d.get('sunset') or 0.
            compact.weather = (g, f"{round(d.get('temp', 0))}°", fam)
        elif d.get("error"):
            weather_status["failed"] = True
        island._kick()
    ctx.weather.updated.connect(on_weather)

    # ---------------- 翻译 ----------------
    ctx.translate.delta.connect(ctx.actions.on_delta)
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
    ctx.learn.notice.connect(lambda t: island.activity(dict(glyph=G.CHECK,title='学习动态',orbit='learn',
                                     target='trans',item='book',body=t,tone='error' if '失败' in t else 'info'),2.6))
    def on_live_error(message):
        from .services.session_events import result_excerpt
        reason = result_excerpt(str(message)) or '字幕服务暂时不可用。'
        island.activity({'glyph': G.LIVE, 'title': '实时字幕', 'status': 'error', 'sub': reason,
                         'body': reason+'\n打开实时字幕检查设备和模型。', 'target':'trans', 'item':'live',
                         'orbit':'error', 'tone':'error', 'passive':True}, 4)
    ctx.live.error.connect(on_live_error)

    # ---------------- 热键 ----------------
    def on_hotkey(name):
        if getattr(ctx.update,'required',False) is True:
            ctx.upgrade_gate.raise_()
            return
        if name == 'find':
            island.toggle('find')
            return
        if name == "toggle":
            island.toggle()
            if island.expanded:
                island.focus_navigation()
        elif name == "translate":
            ctx.actions.translate_clipboard()
        elif name == "clipboard":
            island.toggle("clip")
    island.hotkey.connect(on_hotkey)

    # ---------------- 菜单 / 托盘 ----------------
    def apply_pages():
        island.refresh_pages()
        if hasattr(ctx,'refresh_modules'):ctx.refresh_modules()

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
        ctx.downloads.reconfigure()
        apply_pages()
        Motion.configure(cfg.get("island.reduce_motion"))
        theme.set_mode(cfg.get("island.theme", "auto"))
        island.set_shape(cfg.get("island.shape", "notch"), save=False)
        island.register_hotkeys()
        island.apply_capture_mode()
        P["home"].build_launcher()
        set_lyric_size(cfg.get("media.lyric_size", LYRIC_SIZE_DEFAULT))
        apply_lyric_options(cfg.get("media.lyric_offset_ms", 0), cfg.get("media.lyric_translation", True),
                            cfg.get("media.lyric_karaoke", True), save=False)
        apply_scene_options()
        ctx.weather.refresh()
        island.activity({"glyph": G.CHECK, "title": "配置已重新加载", "orbit":"quick"}, 1.8)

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
            a = tm.addAction(("✓  " if resolve_mode(cfg.get("island.theme")) == mode else "    ") + label)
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
        menu.addAction("退出 LumaIsle").triggered.connect(lambda _:island.presence.quit())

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
    ctx.quit_app = island.presence.quit
    ctx.open_settings = open_settings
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
    _tray_icon_file = ROOT / "assets" / "brand" / "lumaisle_tray.ico"
    if not _tray_icon_file.is_file():
        _tray_icon_file = _tray_icon_file.with_name("lumaisle.ico")
    _tray_icon = QtGui.QIcon(str(_tray_icon_file)) if _tray_icon_file.exists() else QtGui.QIcon(glyph_pixmap(G.APPS, 32, QtGui.QColor("#4f8cff")))
    tray = QtWidgets.QSystemTrayIcon(_tray_icon, app)
    tray.setToolTip("LumaIsle 灵动岛")
    tmenu = QtWidgets.QMenu()
    animate_popup(tmenu)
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

    island.work.elapsed.connect(lambda: island.activity({
        'glyph': G.CHECK, 'title': '倒计时结束', 'cue': 'done', 'orbit': 'timer',
        'target': 'home', 'passive': True, 'payload':island.work.serial,
        'body':'倒计时结束 · %02d:%02d' % divmod(island.work.duration,60),
        'actions':(('休息 5 分钟','rest'),('再来一次','again'))}, 5.))

    def build_tray_menu():
        tmenu.clear()
        act = tmenu.addAction("检查更新")
        act.triggered.connect(check_updates_from_tray)
        label = "取消点击穿透" if island.passthrough() else "开启点击穿透"
        act = tmenu.addAction(label)
        act.triggered.connect(lambda _checked=False: island.set_passthrough(not island.passthrough()))
        tmenu.addSeparator()
        if island.orbit.inline.controls():
            tmenu.addAction('键盘操作当前通知').triggered.connect(lambda _:QtCore.QTimer.singleShot(0,island.focus_signal))
        tmenu.addAction("打开 LumaIsle 设置").triggered.connect(lambda _checked=False: open_settings())
        tmenu.addAction('找回光屿 · 主屏居中').triggered.connect(lambda _:P['modules'].recenter())
        tmenu.addAction('模块中心与隐私').triggered.connect(lambda _:island.follow('modules'))
        countdown = tmenu.addMenu('倒计时')
        if island.work.deadline:
            countdown.addAction('继续' if island.work.paused else '暂停').triggered.connect(island.work.pause)
            countdown.addAction('取消倒计时').triggered.connect(lambda _: island.work.countdown(0))
        else:
            for mins in (1, 5, 10, 15, 25, 45, 60):
                countdown.addAction(f'{mins} 分钟').triggered.connect(lambda _, m=mins: island.work.countdown(m*60))
        quiet_label = "结束专注" if island.quiet else "专注 30 分钟（保留隐私警示）"
        tmenu.addAction(quiet_label).triggered.connect(lambda _: island.set_quiet(not island.quiet))
        tmenu.addAction("展开 / 收起").triggered.connect(lambda _checked=False: island.toggle())
        tmenu.addSeparator()
        tmenu.addAction("退出 LumaIsle").triggered.connect(lambda _checked=False: island.presence.quit())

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
    def spectrum_tick():
        compact.spectrum.enable(bool(not island.expanded and not island.edge_strip and island.isVisible()
                                     and not island._fs_hidden and compact.fx.on("spectrum")
                                     and compact.playing() and compact.mode() == 'media'
                                     and ('bars' in compact.music_modules or compact.fx.on('music')
                                          or compact.fx.on('lyric_scene'))))
    spectrum_timer = QtCore.QTimer(app, interval=300, timeout=spectrum_tick)
    spectrum_timer.start()

    def scene_tick():
        if island.expanded or island.passthrough():
            return
        if compact.auto_scene_tick():
            island._kick()
    scene_timer = QtCore.QTimer(app, interval=1000, timeout=scene_tick)
    scene_timer.start()

    # ---------------- 全屏时隐藏 ----------------
    _hidden_state = [False]
    _fullscreen_candidate = [False]
    def check_fullscreen():
        try:
            fullscreen = bool(ctx.windows.foreground_is_fullscreen(int(island.winId())))
        except Exception:  # 检测不可用时不能沿用上一次的隐藏状态。
            fullscreen = False
        compact.fx.fullscreen = fullscreen
        # 远控工具条/系统音量条可能短暂成为前台；连续两次一致再改变窗口可见性。
        hide = bool(cfg.get("island.hide_fullscreen", False))
        if not hide or _fullscreen_candidate[0] == fullscreen:
            _hidden_state[0] = hide and fullscreen
        _fullscreen_candidate[0] = fullscreen
        island.set_fullscreen_hidden(_hidden_state[0])
        ctx.lifecycle.set_context(bool(island.expanded), _hidden_state[0])
        if not island.expanded:
            modules = set(compact.visible_modules())
            demand = {'devices'} if 'devices' in island.nav.keys() else set()
            if 'weather' in modules or (cfg.get('signals.enabled',True) and cfg.get('signals.weather',True) and 'weather' in island.nav.keys()):
                demand.add('weather')
            if compact.view == 'monitor' or modules.intersection(('net','cpu')) or (cfg.get('signals.resource',True) and cfg.get('signals.enabled',True)):
                demand.add('perf')
            if 'sys' in ctx.hub.widgets or cfg.get('hub.automatic'):demand.add('perf')
            if 'weather' in ctx.hub.widgets:demand.add('weather')
            ctx.lifecycle.set_compact_demand(demand)
    fs_timer = QtCore.QTimer(app, interval=1000, timeout=check_fullscreen)

    # ---------------- 启动 ----------------
    def _restart_for_hotfix():
        """只在用户确认后重启。辅助进程未创建时保留当前实例。"""
        if not ctx.hotfix.pending_version or not (ROOT / "lumaisle.vbs").is_file():
            return False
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
        except OSError:
            traceback.print_exc()
            return False
        QtCore.QTimer.singleShot(120, app.quit)
        return True

    ctx.restart_for_hotfix = _restart_for_hotfix
    ctx.hotfix.applied.connect(settings_page.on_hotfix_ready)
    from .ui.signal_bindings import bind as bind_signals
    bind_signals(ctx,retry_lyrics,lambda: media_st['lyr'])
    from .ui.arrival import present
    present(island)
    if app.platformName()=='windows':
        island.power_events.register(int(island.winId()))
    _names = ["media", "audio", "update", "hotfix", "brightness", "radio", "windows", "notify", "weather", "clash",
              "translate", "clipboard", "mailcheck", "learn", "perf", "privacy", "devices",
              "stash", "downloads", "agents", "desktop"]
    if "stock" in island.nav.keys():
        _names.append("stocks")
    ctx.sync_offset = sync_offset
    ctx.update_lyrics = update_lyrics
    ctx.hub = Hub(ctx)
    from .ui.upgrade_gate import UpgradeGate
    ctx.upgrade_gate = UpgradeGate(ctx)
    ctx.update.installing.connect(lambda: QtCore.QTimer.singleShot(100, app.quit) if ctx.update.installed else None)
    QtCore.QTimer.singleShot(15000, healthy)
    from .core.preferences import OPTIONAL, permit
    def refresh_modules():
        for key in OPTIONAL:
            enabled=permit(cfg,key) and (key!='stocks' or 'stock' in island.nav.keys())
            if key=='agents':enabled=enabled and cfg.get('agents.enabled',True)
            ctx.lifecycle.set_enabled(key,enabled)
            if not enabled and key in ('agents','mailcheck'):
                getattr(ctx,key).stop()
        if not permit(cfg,'devices'):
            P['devices'].set_items([])
        if not permit(cfg,'downloads'):
            island.work.downloads([],[])
            P['msg'].set_downloads([],[])
        if not permit(cfg,'notify'):
            ctx.notify.history.clear()
            ctx.notify.counts.clear()
            on_counts({})
        ctx.inbox.apply()
        if cfg.get('public.pause'):
            island.orbit.redact()
            island.nav.feedback.redact()
            island._later.clear()
        island._kick()
    ctx.refresh_modules=refresh_modules
    ctx.lifecycle.start([name for name in _names if name not in OPTIONAL])
    refresh_modules()
    ctx.lifecycle.set_context(bool(island.expanded), False)
    def _on_expanded(expanded):
        ctx.audio.set_interactive(expanded)
        ctx.lifecycle.set_context(bool(expanded), _hidden_state[0])
    island.expanded_changed.connect(_on_expanded)
    fs_timer.start()

    def shutdown():
        healthy()
        ctx.hub.stop()
        island.power_events.stop()
        spectrum_timer.stop()
        compact.spectrum.close()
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
