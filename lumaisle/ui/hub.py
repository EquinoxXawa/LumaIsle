"""场景协调器。所有自动覆盖只留在内存中，离开场景即恢复用户设置。"""
from __future__ import annotations
import ctypes
from pathlib import Path
import os, time
import psutil
from PySide6 import QtCore, QtGui, QtWidgets
from ..core.bg import run_bg
from ..core.config import cfg, DATA_DIR
from ..core.voyage import SceneEngine, Timeline, WIDGETS
from ..services.lyrics import calibration_key, Lyrics
from .theme import G, theme
from .anim import Motion
from .floaters import Floating, image_actions
from .pages.music_room import load_local
from .signal_flow import protected


class Hub(QtCore.QObject):

    def __init__(self, ctx):
        super().__init__(ctx.island)
        self.ctx = ctx
        self.i = ctx.island
        self.i.hub = self
        self.metrics = self.i.metrics
        self.scene = SceneEngine()
        self.widgets = {}
        self.prompt = None
        self.timeline = Timeline(DATA_DIR/'events.json', cfg.get('hub.days', 3))
        self.process = psutil.Process()
        self.process.cpu_percent()
        self.n = 0
        self.active_local = False
        self.local_key = None
        self.local = None
        self.generation = 0
        self.local_error = False
        self.requests = {}
        self.heartbeat = QtCore.QTimer(self, interval=1000, timeout=self.tick)
        self.heartbeat.start()
        self.gap = time.monotonic()
        self.last_day = ''
        self.last_hour = ''
        self.last_scene = None
        self.i.compact.pet.persona = cfg.get('hub.persona')
        ctx.clipboard.image_arrived.connect(self.clip_image)
        ctx.clipboard.session_image.connect(self.clip_image)
        self.i.nav.enable_flow(self.i)
        self.i.refresh_pages()
        self.i.setAcceptDrops(True)
        from . import signal_flow
        signal_flow.meeting = cfg.get('hub.scene') == 'meeting'
        if cfg.first_install:
            if not self.i.property('setupArrival'):
                self.i.presence.guide_after_intro()
        elif cfg.get('hub.overview'):
            QtCore.QTimer.singleShot(4200, self.overview)

    def overview(self):
        today = time.strftime('%Y-%m-%d')
        if self.i.scene_silent or protected(self.i.compact.privacy) or self.i.orbit.current or 'today' not in self.i.nav.keys():
            return
        if cfg.get('hub.last_day') != today and not self.i.expanded and not self.i._fs_hidden and not self.i.quiet:
            cfg.set('hub.last_day', today)
            self.i.follow('today')

    def retention(self, days):
        cfg.set('hub.days', days)
        self.timeline.days = days
        self.timeline.dirty = True
        self.timeline.prune()
        self.timeline.flush()

    def record(self, source, page):
        if source in ('volume', 'brightness', 'stream', 'filecopy', 'quick', 'keyboard', 'transfer'):
            return
        self.timeline.add(source, page if page in self.i.page_by_key else 'home')

    def context(self):
        from ..services.notify import exe_of_hwnd
        i = self.i
        app = ''
        if cfg.get('hub.automatic'):
            app = exe_of_hwnd(ctypes.windll.user32.GetForegroundWindow())
        bat = i.compact.monitor.get('battery')
        output = str(getattr(self.ctx.audio, '_output_name', '')).lower()
        return dict(app=app, playing=i.compact.playing(), sharing=any(d.get('kind') == 'screen' for d in i.compact.privacy),
                    battery=bool(bat and not bat.power_plugged), fullscreen=i.compact.fx.fullscreen,
                    headphones=any(k in output for k in ('耳机', 'headset', 'headphone', 'airpods', 'earbud')))

    def apply(self, mode):
        from . import signal_flow
        self.last_scene = mode
        i = self.i
        c = i.compact
        home = self.ctx.pages['home']
        home.layout_scene = {'work':'work', 'music':'music', 'office':'tools', 'meeting':'tools'}.get(mode, '')
        home.reflow()
        if i.expanded and i._page_key == 'home':
            i.page_size_changed()
        c.fx.reload()
        c.fx.scene = mode
        performance=cfg.get('public.performance','balanced')
        if performance=='battery' or cfg.get('public.remote'):c.fx.level=min(1,c.fx.level)
        if mode in ('battery', 'game', 'cinema') or performance=='minimal':
            c.fx.level = 0
        if mode in ('meeting', 'office', 'night'):
            c.fx.level = min(c.fx.level, 1)
        signal_flow.meeting = mode == 'meeting'
        if signal_flow.meeting:
            i.orbit.redact()
            i.nav.feedback.redact()
            i._later.clear()
        i.scene_silent = mode in ('game', 'cinema', 'meeting')
        i.soft_sound = mode in ('night', 'music', 'office')
        i.cues.soft = i.soft_sound
        theme.set_mode('slate' if mode == 'night' else cfg.get('island.theme', 'auto'))
        i._kick()

    def tick(self):
        self.n += 1
        now = time.monotonic()
        i = self.i
        c = i.compact
        if self.prompt and (protected(c.privacy) or i._fs_hidden):
            self.prompt.close()
        if now-self.gap > 12:
            for fn in (self.ctx.brightness.refresh, self.ctx.radio.refresh, self.ctx.agents.scan, self.ctx.mailcheck.check):
                try:
                    fn()
                except Exception:
                    pass
            c.pet.react('surprise')
        self.gap = now
        if not i.expanded or i._page_key != 'studio':
            rules = cfg.get('hub.rules', []) if cfg.get('hub.automatic', False) else []
            mode = self.scene.resolve(rules, self.context() if rules else {}, cfg.get('hub.scene'))
            if self.last_scene != mode:
                self.apply(mode)
        if os.name == 'nt':
            last = (ctypes.c_uint32*2)(8, 0)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
                c.pet.idle_seconds = ((ctypes.windll.kernel32.GetTickCount()-last[1]) & 0xffffffff)/1000.
        c.pet.persona = cfg.get('hub.persona', 'natural')
        if self.scene.current in ('game', 'work', 'meeting', 'cinema'):
            c.pet.persona = 'focus'
        if c.fx.level == 0 or c.fx.saving():
            interval = 33
        else:
            interval = Motion.FRAME_MS
        home = self.ctx.pages['home']
        if home.pet.timer.interval() != interval:
            home.pet.timer.setInterval(interval)
        if i.nav._t.interval() != interval:
            i.nav._t.setInterval(interval)
        if i.expanded and i._page_key == 'find':
            finder = self.ctx.pages['find']
            if getattr(finder, 'redacted', None) != protected(c.privacy):
                finder.refresh()
        key = time.strftime('%Y-%j-%H')
        if self.last_hour and key != self.last_hour and not i.quiet and c.pet.persona in ('natural', 'lively'):
            c.pet.react('done')
        self.last_hour = key
        if self.n%3 == 1:
            if not i.backdrop.enabled and theme.mode == 'auto':
                # 稳定玻璃不取桌面像素；自动配色改用系统明暗偏好，保留迟滞。
                scheme = QtGui.QGuiApplication.styleHints().colorScheme()
                if scheme != QtCore.Qt.ColorScheme.Unknown:
                    theme.feed_luminance(1. if scheme == QtCore.Qt.ColorScheme.Light else 0.)
            self.metrics.cpu = round(self.process.cpu_percent()/max(1, psutil.cpu_count() or 1), 2)
            self.metrics.memory.append(round(self.process.memory_info().rss/1048576, 1))
            if i.expanded and i._page_key == 'today':
                self.ctx.pages['today'].refresh()
            hz = float(i.scr.refreshRate() or 60)
            mode=cfg.get('public.performance','balanced')
            cap={'minimal':30,'battery':45,'balanced':120,'quality':240}.get(mode,120)
            if c.fx.saving() or cfg.get('public.remote'):cap=min(cap,60)
            Motion.FRAME_MS = max(4,int(1000/min(cap,max(60,hz))))
        if self.n%20 == 0:
            self.timeline.prune()
            try:
                self.timeline.flush()
            except OSError:
                pass
        if i.quiet or i.scene_silent or i._fs_hidden or protected(c.privacy) or i.expanded:
            return
        if self.n%60 == 0 and cfg.get('hub.overview') and not i.orbit.current:
            self.overview()
        if not cfg.get('signals.enabled', True) or not cfg.get('signals.reminder', True):
            return
        for entry in self.timeline.events:
            if entry.remind and time.time() >= entry.remind:
                entry.remind = 0.
                self.timeline.dirty = True
                i.activity(dict(orbit='reminder', title='稍后提醒', body='有一条动态等待你查看。', target='today', glyph=G.BELL), 5.)
                break

    def clip_image(self, path, owner):
        if protected(self.i.compact.privacy) or not cfg.get('hub.capture_prompt', True):
            return
        if self.i.quiet or self.i.scene_silent or not cfg.get('signals.enabled', True) or not cfg.get('signals.controls', True):
            return
        known = owner in ('snippingtool.exe', 'screensketch.exe', 'snipaste.exe', 'sharex.exe', 'greenshot.exe', 'pixpin.exe', 'screenclippinghost.exe')
        if not known and not cfg.get('hub.image_prompt', False):
            return
        if time.monotonic()-getattr(self, 'own_shot', -100.) < 2:
            return
        image_actions(self.i, path, '检测到新截图 · 要如何处理？' if known else '剪贴板出现新图片 · 要如何处理？')

    def detach(self, key, point=None):
        if key not in WIDGETS:
            return
        if key in self.widgets:
            self.widgets[key].close()
            return
        w = Floating(self, key)
        self.widgets[key] = w
        screen = QtGui.QGuiApplication.screenAt(point) if point else self.i.scr
        area = (screen or self.i.scr).availableGeometry()
        pos = point or area.center()+QtCore.QPoint(18*len(self.widgets), 75*len(self.widgets)-155)
        x = max(area.left(), min(area.right()-w.width(), pos.x()-w.width()//2))
        y = max(area.top(), min(area.bottom()-w.height(), pos.y()-40))
        w.move(x, y)
        w.show()
        w.raise_()
        if point and not self.i.pinned():
            self.i.collapse()

    def close_widgets(self):
        for w in list(self.widgets.values()):
            w.close()

    def attach_lyrics(self, path, kind):
        key = calibration_key(self.i.compact.media)
        if not key:
            return
        request = object()
        self.requests[kind] = request

        def done(lyric):
            if self.requests.get(kind) is not request or key != calibration_key(self.i.compact.media):
                return
            groups = dict(cfg.get('hub.local_lrc', {}))
            entry = dict(groups.get(key, {}))
            entry[kind] = str(Path(path).absolute())
            groups[key] = entry
            if kind == 'roman':
                cfg.set('hub.roman', True, False)
            if kind == 'trans':
                cfg.set('hub.roman', False, False)
            cfg.set('hub.local_lrc', groups)
            self.reload_local()
        run_bg(load_local, path, on_done=done, on_error=lambda _:self.i.activity(dict(orbit='error', title='歌词未导入', body='请选择带时间轴的本地歌词。', target='music')))

    def unbind(self):
        self.requests.clear()
        groups = dict(cfg.get('hub.local_lrc', {}))
        groups.pop(calibration_key(self.i.compact.media), None)
        cfg.set('hub.local_lrc', groups)
        self.reload_local()

    def toggle_roman(self):
        cfg.set('hub.roman', not cfg.get('hub.roman', False))
        self.reload_local()

    def reload_local(self):
        self.ctx.lyrics.reset()
        self.i.compact.set_lyrics(None)
        self.local_key = None
        self.local = None
        self.generation += 1
        self.ctx.update_lyrics(self.i.compact.media)
        self.i._kick()

    def local_lyrics(self, m):
        key = calibration_key(m)
        pair = cfg.get('hub.local_lrc', {}).get(key) or {}
        library=cfg.get('media.library','') if key and m.get('kind','music')=='music' else ''
        if not pair and not library:
            self.active_local = False
            self.local_key = None
            self.local = None
            self.local_error = False
            return None
        if self.local_key != key:
            self.local_key = key
            self.local = None
            self.local_error = False
            self.generation += 1
            ticket = self.generation

            def load():
                loaded = {}
                from ..services.media_profile import nearby
                matches=pair if 'main' in pair or not library else {**nearby(library,m),**pair}
                for kind, path in matches.items():
                    if kind not in ('main', 'trans', 'roman'):
                        continue
                    try:
                        track=load_local(path)
                        if isinstance(track,Lyrics):loaded[kind]=track
                    except (ValueError, OSError):
                        continue
                return loaded

            def done(data):
                if ticket != self.generation or self.local_key != key:
                    return
                self.local_error = data is None or bool(set(pair)-set(data))
                self.local = data or {}
                self.ctx.update_lyrics(self.i.compact.media)
                self.ctx.pages['lyrics'].refresh()
                self.i._kick()
            run_bg(load, on_done=done, on_error=lambda _:done(None))
        self.active_local = bool(self.local)
        return {'pending':True} if self.local is None else self.local

    def decorate(self, original, tracks):
        if not tracks or not original:
            return original
        second = tracks.get('roman') if cfg.get('hub.roman') else tracks.get('trans')
        if not second:
            return original
        if getattr(self, '_merged_key', None) != (original, second):
            self._merged_key = original, second
            self._merged = Lyrics(list(zip(original.times, original.lines)), list(zip(second.times, second.lines)), original.words)
        return self._merged

    def stop(self):
        self.generation += 1
        self.requests.clear()
        self.heartbeat.stop()
        self.ctx.inbox.timer.stop()
        self.ctx.inbox.generation+=1
        self.close_widgets()
        if self.prompt:
            self.prompt.close()
        try:
            self.timeline.flush()
        except OSError:
            pass
