# -*- coding: utf-8 -*-
"""光屿首页：海岬、播放台与快捷操作。"""
from __future__ import annotations

import os
import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.bg import launch
from ...core.config import cfg, expand
from ..anim import Motion, clamp
from ..compact import LYRIC_SIZE_MAX, LYRIC_SIZE_MIN
from ..theme import G, W, theme, ui_font
from ..widgets import (Card, Hoverable, IconButton, Label, PillButton, Slider, Focusable, Tile, fmt_time, hbox,
                       painter, rounded_pixmap, vbox)
from ..horizon import Cape, Stream
from ..atmosphere import TileView
from ...core.voyage import HOME, CARDS, ordered
from .base import Page

Qt = QtCore.Qt


_icon_provider = None


def file_icon(path: str, size: int = 64) -> QtGui.QPixmap | None:
    global _icon_provider
    if _icon_provider is None:
        _icon_provider = QtWidgets.QFileIconProvider()
    if not path or not os.path.exists(path):
        return None
    ic = _icon_provider.icon(QtCore.QFileInfo(path))
    pm = ic.pixmap(size, size)
    return None if pm.isNull() else pm


_appx_cache: dict[str, str] = {}


def resolve_appx(spec: str, cb):
    """"appx:包名/相对路径" -> 安装目录下的文件路径（后台查询，结果缓存）。"""
    from ...core.bg import run_bg, run_hidden
    name, _, rel = spec[5:].partition("/")
    if name in _appx_cache:
        cb(os.path.join(_appx_cache[name], rel))
        return

    def q():
        r = run_hidden(["powershell", "-NoProfile", "-Command", f"(Get-AppxPackage -Name '{name}').InstallLocation"])
        return (r.stdout or b"").decode("utf-8", "ignore").strip().splitlines()[0] if r.stdout else ""

    def done(loc):
        if loc:
            _appx_cache[name] = loc
            cb(os.path.join(loc, rel))
    run_bg(q, on_done=done)


class LaunchIcon(Hoverable):
    def __init__(self, item: dict, opener=None, parent=None):
        super().__init__(parent)
        self.item = item
        self.opener = opener
        self.path = expand(item.get("path", ""))
        icon_spec = item.get("icon", "")
        self.pm = None
        if str(icon_spec).startswith("appx:"):
            resolve_appx(icon_spec, self._set_icon)
        else:
            self.pm = file_icon(expand(icon_spec) or self.path)
        self.setFixedSize(44, 44)
        self.setToolTip(item.get("name", os.path.basename(self.path)))
        self.setAccessibleName(self.toolTip())
        self.clicked.connect(self.run)

    def _set_icon(self, path):
        self.pm = file_icon(path)
        self.update()

    def run(self):
        args = self.item.get("args") or []
        if isinstance(args, str):
            args = args.split()
        if self.opener is not None:
            self.opener(self.path, self.item.get("exe"), args)
        else:
            launch(self.path, args)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        s = self.press_scale() * (1 + 0.06 * self._hover.x)
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        if self._hover.x > 0.01:
            c = theme.hover()
            c.setAlphaF(c.alphaF() * self._hover.x)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r, 12, 12)
        if self.pm is not None:
            ir = QtCore.QRectF(r.center().x() - 14, r.center().y() - 14, 28, 28)
            p.drawPixmap(ir.toRect(), self.pm)
        else:
            p.setFont(ui_font(15, W.Bold))
            p.setPen(theme.text(0.8))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, (self.item.get("name") or "?")[:1])


class LaunchStrip(QtWidgets.QScrollArea):
    """启动器横条：应用多到放不下时，滚轮横向平滑滚动（不显示滚动条）。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setFixedHeight(46)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QScrollArea{background:transparent;border:none}")
        self.viewport().setStyleSheet("background:transparent")
        self.inner = QtWidgets.QWidget()
        self.inner.setObjectName("stripInner")
        self.inner.setStyleSheet("#stripInner{background:transparent}")
        self.setWidget(self.inner)
        self.inner.setAutoFillBackground(False)
        self.row = QtWidgets.QHBoxLayout(self.inner)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(2)
        self._anim = QtCore.QPropertyAnimation(self.horizontalScrollBar(), b"value", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)

    def wheelEvent(self, e):
        bar = self.horizontalScrollBar()
        if bar.maximum() <= 0:
            e.ignore()
            return
        d = e.angleDelta().y() or e.angleDelta().x()
        start = self._anim.endValue() if self._anim.state() == QtCore.QAbstractAnimation.State.Running else bar.value()
        target = max(0, min(bar.maximum(), int(start) - d))
        self._anim.stop()
        if Motion.reduced:
            bar.setValue(target)
            e.accept()
            return
        self._anim.setStartValue(bar.value())
        self._anim.setEndValue(target)
        self._anim.start()
        e.accept()


class Pilot(QtWidgets.QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        from ..compact import PetFace
        self.face = PetFace()
        self.in_transit = False
        self.setFixedSize(146, 102)
        self.timer = QtCore.QTimer(self, interval=Motion.FRAME_MS, timeout=self.update)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)

    def on_settled(self):
        if self.isVisible() and not Motion.reduced:
            self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()

    def paintEvent(self, event):
        if not self.in_transit:
            center = QtCore.QRectF(self.rect()).center() - QtCore.QPointF(0, 2)
            self.draw_face(painter(self), center, self.width() / 64, self)

    def draw_face(self, p, center, scale, parent):
        look = QtCore.QPointF(parent.mapFromGlobal(QtGui.QCursor.pos())) - center
        self.face.spread = self.face.tilt = 0.0
        near = abs(look.x()) < 38*scale and abs(look.y()) < 28*scale
        self.face.paint(p, center.x(), center.y(), scale, 1., look, near)


class SeekLine(Focusable):
    seek = QtCore.Signal(float)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("播放进度，左右键跳转五秒")
        self.setFixedHeight(24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.track = {}
        self.duration = 0.
        self.preview = None
        theme.changed.connect(self.update)

    def current(self):
        pos = self.track.get("position") or 0.
        if self.track.get("playing") and self.track.get("stamp"):
            pos += (time.monotonic() - self.track["stamp"]) * self.track.get("rate", 1.)
        return clamp(pos, 0, self.duration)

    def mouseMoveEvent(self, event):
        self.preview = self.duration * clamp((event.position().x()-43) / max(1, self.width()-86), 0, 1)
        self.update()

    def leaveEvent(self, event):
        self.preview = None
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.mouseMoveEvent(event)
            self.seek.emit(self.preview)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.seek.emit(clamp(self.current() + (5 if event.key() == Qt.Key.Key_Right else -5), 0, self.duration))
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = painter(self)
        p.setFont(ui_font(11, num=True))
        p.setPen(theme.text2())
        pos = self.current() if self.preview is None else self.preview
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, fmt_time(pos))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, fmt_time(self.duration))
        length = max(1, self.width() - 86)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.track())
        p.drawRoundedRect(QtCore.QRectF(43, 10, length, 4), 2, 2)
        p.setBrush(theme.accent)
        x = length * pos / max(.01, self.duration)
        p.drawRoundedRect(QtCore.QRectF(43, 10, x, 4), 2, 2)
        if self.preview is not None or self.hasFocus():
            p.drawEllipse(QtCore.QPointF(43+x, 12), 4, 4)


class Player(Card):
    def __init__(self, ctx):
        super().__init__()
        self.cover = IconButton(G.MUSIC, 44, 20, "打开音乐播放台", filled=True)
        self.cover.clicked.connect(self._lyrics)
        self.ctx = ctx
        self.title = Label("未在播放", 15, W.DemiBold)
        self.artist = Label("使用系统媒体键控制播放器", 11, level=2)
        self.prev = IconButton(G.PREV, 32, 14, "上一首")
        self.play = IconButton(G.PLAY, 40, 17, "播放或暂停")
        self.play.set_active(True)
        self.next = IconButton(G.NEXT, 32, 14, "下一首")
        self.prev.clicked.connect(lambda: ctx.media.prev())
        self.next.clicked.connect(lambda: ctx.media.next())
        self.play.clicked.connect(lambda: ctx.media.play_pause())
        self.prog = SeekLine()
        self.prog.seek.connect(lambda seconds: ctx.media.seek(seconds))
        self.prog.hide()
        self._tick = QtCore.QTimer(self, interval=500, timeout=self.prog.update)
        self.art = QtWidgets.QLabel(self.cover)
        self.art.setGeometry(self.cover.rect())
        self.art.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.art.hide()
        for control in (self.prev,self.next,self.play):control.setEnabled(False)
        self.setLayout(vbox(hbox(self.cover, (vbox(self.title, self.artist, spacing=1), 1), self.prev, self.play,
                                  self.next, spacing=6), self.prog, spacing=2, margins=(12, 9, 10, 9)))

    def _lyrics(self):
        isl = self.ctx.island
        if isl and 'music' in isl.nav.keys():
            isl.follow('music')
        elif isl and 'lyrics' in isl.nav.keys():
            isl.follow('lyrics')

    def set_cover(self, img):
        pm = rounded_pixmap(img, 44, 11)
        self.art.setVisible(pm is not None)
        if pm is not None:
            self.art.setPixmap(pm)

    def set_media(self, m):
        title = m.get("title") or ""
        if title != self.prog.track.get("title"):
            self.prog.preview = None
        self.title.setText(title or "未在播放")
        self.artist.setText(" · ".join(filter(None, (m.get("artist"), m.get("app_name")))) or
                            ("正在播放" if m.get("playing") else "使用系统媒体键控制播放器"))
        self.title.setToolTip(title)
        self.play.set_glyph(G.PAUSE if m.get("playing") else G.PLAY)
        available=bool(title or m.get('has_session'))
        self.play.setEnabled(available and m.get('can_toggle',True))
        self.prev.setEnabled(available and m.get('can_prev',True))
        self.next.setEnabled(available and m.get('can_next',True))
        self.prog.track = m
        self.prog.duration = float(m.get("duration") or 0) if title else 0
        if not title:
            self.set_cover(None)
        self.prog.setVisible(self.prog.duration > 0)
        self.prog.setEnabled(bool(m.get('can_seek',self.prog.duration>0)))
        self.prog.update()
        self._clock()

    def _clock(self):
        if self.prog.track.get("playing") and self.prog.isVisible():
            if not self._tick.isActive():
                self._tick.start()
        else:
            self._tick.stop()

    def showEvent(self, event):
        self.cover.setEnabled(bool(self.ctx.island and {'music','lyrics'}.intersection(self.ctx.island.nav.keys())))
        self._clock()

    def hideEvent(self, event):
        self._tick.stop()


class Action(Tile):
    def __init__(self, glyph, title):
        super().__init__(glyph, title, height=46)
        self.setMinimumWidth(0)

    def set_on(self, on, glyph=None, title=None):
        self.glyph = glyph or self.glyph
        self.title = title or self.title
        self.setAccessibleName(self.title)
        self.set_state(on)
        self.update()


class HomePage(Page):
    key, glyph, title = "home", G.HOME, "主页"

    def __init__(self, ctx):
        super().__init__(ctx)
        self._narrow = None
        self.hero = Cape()
        self.pet = Pilot(self.hero)
        self.clock = Label("", 36, W.DemiBold, num=True)
        self.date = Label("", 12, W.Medium, level=2)
        self.weather = PillButton("天气", G.CLOUD, height=26)
        self.weather.clicked.connect(lambda: self.island and self.island.follow("weather"))
        self.hero.setLayout(hbox(vbox(self.date, self.clock, hbox(self.weather, None), spacing=1), None,
                                  margins=(18, 6, 8, 6)))
        self.hero.installEventFilter(self)
        self._minute = QtCore.QTimer(self, singleShot=True, timeout=self._time)
        self._time()
        self.media = Player(ctx)
        self.a_pin = Action(G.UNPIN, "保持展开")
        self.a_pt = Action(G.POINTER, "可穿透")
        self.a_mute = Action(G.VOLUME, "静音")
        self.a_live = Action(G.LIVE, "实时字幕")
        self.a_mute.clicked.connect(lambda: ctx.audio.toggle_mute())
        self.a_live.clicked.connect(self._toggle_live)
        ctx.live.running_changed.connect(lambda on: self.a_live.set_on(on, None, "聆听中" if on else "实时字幕"))
        self.grid = QtWidgets.QGridLayout()
        self.grid.setSpacing(6)
        self.strip = LaunchStrip()
        self.launch_row = self.strip.row
        self.build_launcher()
        self.tune = PillButton("歌词调节", G.SLIDERS, height=30)
        self.tune.clicked.connect(self._toggle_options)
        self.tune.setFixedWidth(108)
        self.inbox = PillButton("消息", G.MESSAGE, height=30)
        self.inbox.clicked.connect(lambda: self.island.follow("msg"))
        ctx.notify.counts_changed.connect(self._unread)
        self.lyric_slider = Slider(G.TRANSLATE, height=28)
        self.lyric_slider.setAccessibleName("歌词字号")
        self.lyric_slider.keyboard_step = 1 / (LYRIC_SIZE_MAX - LYRIC_SIZE_MIN)
        self.btn_trans = PillButton("翻译 开", G.TRANSLATE, height=28)
        self.btn_karaoke = PillButton("歌词跟随 开", G.MUSIC, height=28)
        self.btn_off_minus = PillButton("提前 0.1s", height=28)
        self.btn_off_plus = PillButton("延后 0.1s", height=28)
        self.lyric_offset_label = Label("偏移 0.0s", 12, level=2, num=True, align=Qt.AlignmentFlag.AlignCenter)
        self._options = hbox(hbox(self.btn_trans, self.btn_karaoke, None, spacing=6),
                              hbox(self.btn_off_minus, self.lyric_offset_label, self.btn_off_plus, spacing=6))
        self.panel = Card()
        self.panel.setLayout(vbox(hbox(Label("歌词字号", 12), (self.lyric_slider, 1)), self._options,
                                  spacing=6, margins=(10, 6, 10, 6)))
        self.panel.hide()
        self.work = PillButton("任务", G.PULSE, height=30)
        self.work.clicked.connect(self._toggle_work)
        self.work.setToolTip("查看正在进行的下载、翻译和本机任务")
        self.work.hide()
        self.jobs = Stream("进行中的任务，点击或回车查看")
        self.jobs.itemClicked.connect(self._open_job)
        self.jobs.itemActivated.connect(self._open_job)
        self.jobs.hide()
        self.dock = hbox(self.inbox, (self.strip, 1), None, self.work, self.tune, spacing=6)
        self.action_box=QtWidgets.QWidget();self.action_box.setLayout(self.grid)
        self.grid.setContentsMargins(0,0,0,0)
        self.launch=QtWidgets.QWidget();self.launch.setLayout(self.dock)
        self.dock.setContentsMargins(0,0,0,0)
        self.tiles=dict(hero=self.hero,player=self.media,actions=self.action_box,launcher=self.launch,
                        pulse=TileView(ctx,'pulse'),today=TileView(ctx,'today'))
        # 隐藏卡片也必须归属主页；在加入网格前 show() 会短暂创建独立桌面窗口。
        for tile in self.tiles.values():
            tile.setParent(self)
        self.cards=QtWidgets.QGridLayout();self.cards.setContentsMargins(0,0,0,0);self.cards.setSpacing(8)
        self.setLayout(vbox(self.cards,self.panel,self.jobs,spacing=8,margins=(2,2,2,2)))
        self.layout_scene=''
        self._base_height=318
        self.reflow()
        self.adapt_width(616)

    def reflow(self):
        profile=self.layout_scene or cfg.get('hub.layout','companion')
        preset=HOME.get(profile,HOME['companion'])
        order=ordered(cfg.get('hub.order') if not self.layout_scene else [],preset)
        hidden=set(cfg.get('hub.hidden') or ())
        large=cfg.get('hub.large') or []
        cols=1 if self._narrow or cfg.get('hub.columns')==1 else 2
        if profile=='music' and not self.layout_scene:large=[*large,'hero']
        for tile in self.tiles.values():self.cards.removeWidget(tile)
        row=col=height=prev=0
        for key in order:
            widget=self.tiles[key]
            visible=key not in hidden or key=='hero'
            if key=='player' and profile!='music' and not self.media.prog.track.get('title'):
                visible=False
            widget.setVisible(visible)
            if not visible:continue
            span=cols if key not in ('pulse','today') or key in large else 1
            if col+span>cols:
                height+=prev+8;row+=1;col=prev=0
            h={'hero':148 if key in large else 124,'player':110 if key in large else 90,
               'actions':98 if self._narrow else 46,'launcher':32 if self.strip.isHidden() else 46}.get(key,86 if key in large else 80)
            widget.setFixedHeight(h);self.cards.addWidget(widget,row,col,1,span);prev=max(prev,h);col+=span
        self.cards.setColumnStretch(0,1);self.cards.setColumnStretch(1,1 if cols==2 else 0)
        self._base_height=height+prev+4
        self.height=self._height()
        self.updateGeometry()

    def eventFilter(self, obj, event):
        if obj is self.hero and event.type() == QtCore.QEvent.Type.Resize:
            w = obj.width()
            if w < 475:
                self.pet.setFixedSize(78, 56)
                self.pet.move(max(137,round(w*.54)-39), 32)
            else:
                self.pet.setFixedSize(146, 102)
                self.pet.move(w - 312, 11)
        return super().eventFilter(obj, event)

    def _time(self):
        t = time.localtime()
        greeting = '早上好' if 5<=t.tm_hour<11 else '午安' if 11<=t.tm_hour<14 else '下午好' if 14<=t.tm_hour<18 else '晚上好' if t.tm_hour>=18 else '夜深了'
        self.date.setText(f"{greeting}  ·  {t.tm_mon} 月 {t.tm_mday} 日  周{'一二三四五六日'[t.tm_wday]}")
        self.clock.setText(time.strftime("%I:%M %p" if cfg.get('public.clock12') else "%H:%M",t))
        if self.active:
            self._minute.start((60-t.tm_sec)*1000+20)

    def set_weather(self, d):
        self.hero.conditions=str(d.get('icon') or '')
        self.hero.update()
        if d.get("temp") is None:
            self.weather.set_text("查看天气")
        else:
            self.weather.set_text(f"{(d.get('name') or d.get('city') or '')[:5]}  {round(d['temp'])}°  {d.get('desc', '')}".strip())

    def _unread(self, counts):
        count = sum(counts.values())
        self.inbox.set_text(f"消息  {count}" if count else "消息")

    def on_show(self):
        super().on_show()
        self._time()
        old_height=self.height
        self.reflow()
        if self.island and old_height!=self.height:self.island.page_size_changed()
        self._unread(self.ctx.notify.counts)
        if self.island is not None:
            self.update_work()
        self.dock.setStretch(2, 1 if self.strip.isHidden() else 0)
        self.weather.setVisible(not self.island or "weather" in self.island.nav.keys())

    def on_settled(self):
        self.pet.on_settled()

    def on_hide(self):
        self.pet.timer.stop()
        self._minute.stop()
        super().on_hide()

    def update_work(self):
        jobs = self.island.work.jobs
        self.work.setVisible(bool(jobs))
        text = f"任务 {len(jobs)}"
        if self.work.text != text:
            self.work.set_text(text)
        self.inbox.setVisible(not jobs and self.strip.isHidden() and "msg" in self.island.nav.keys())
        if not jobs:
            self.jobs.populate([])
            self.jobs.hide()
            self.work.set_primary(False)
        if not self.jobs.isHidden():
            self.jobs.setFixedHeight(57 * min(3, len(jobs)))
            self.jobs.populate([(job.route, job.glyph, job.title, job.status, "查看", job.tone, None) for job in jobs])
        self.set_height(self._height())

    def visit_item(self, key):
        if key == 'tasks' and self.jobs.isHidden() and self.island.work.jobs:
            self._toggle_work()

    def _toggle_work(self):
        self.panel.hide()
        self.tune.set_primary(False)
        self.tune.set_text("歌词调节")
        self.jobs.setVisible(self.jobs.isHidden())
        self.work.set_primary(not self.jobs.isHidden())
        self.update_work()

    def _open_job(self, item):
        row = self.jobs.row(item)
        if self.active and 0 <= row < len(self.jobs.keys):
            self.island.follow(*self.jobs.keys[row])

    def _toggle_options(self):
        self.jobs.hide()
        self.work.set_primary(False)
        opening = self.panel.isHidden()
        self.panel.setVisible(opening)
        self.tune.set_primary(opening)
        self.tune.set_text("收起调节" if opening else "歌词调节")
        self.set_height(self._height())

    def _height(self):
        base = self._base_height
        if not self.jobs.isHidden():
            return base + self.jobs.height() + 8
        return base + (0 if self.panel.isHidden() else (118 if self._narrow else 84))

    def adapt_width(self, width):
        if self._narrow == (width < 545):
            return
        self._narrow = width < 545
        self.reflow()
        cols = 2 if self._narrow else 4
        self.weather.setMaximumWidth(170 if self._narrow else 244)
        self.weather._fit()
        for j, btn in enumerate((self.a_pin, self.a_pt, self.a_mute, self.a_live)):
            self.grid.addWidget(btn, *divmod(j, cols))
        self._options.setDirection(QtWidgets.QBoxLayout.Direction.TopToBottom if self._narrow
                                   else QtWidgets.QBoxLayout.Direction.LeftToRight)

    def set_lyric_size(self, px: int):
        try:
            px = int(round(float(px)))
        except (TypeError, ValueError):
            return
        px = max(LYRIC_SIZE_MIN, min(LYRIC_SIZE_MAX, px))
        unit = (px - LYRIC_SIZE_MIN) / (LYRIC_SIZE_MAX - LYRIC_SIZE_MIN)
        self.lyric_slider.label = f"{px}px"
        self.lyric_slider.set_value(unit, animate=False)
        self.lyric_slider.update()

    def set_lyric_options(self, offset_ms: int, translation: bool, karaoke: bool):
        self.btn_trans.set_text("翻译 开" if translation else "翻译 关")
        self.btn_trans.set_primary(translation)
        self.btn_karaoke.set_text("歌词跟随 开" if karaoke else "歌词跟随 关")
        self.btn_karaoke.set_primary(karaoke)
        self.lyric_offset_label.setText(f"本曲 {offset_ms / 1000.0:+.1f}s")

    def build_launcher(self):
        while self.launch_row.count():
            it = self.launch_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for item in cfg.get("launcher") or []:
            self.launch_row.addWidget(LaunchIcon(item, self._open))
        self.launch_row.addStretch(1)
        self.strip.setVisible(bool(cfg.get("launcher")))
        if hasattr(self, 'dock'):
            self.dock.setStretch(2, 1 if self.strip.isHidden() else 0)
            if self.island is not None:
                self.update_work()
            self.set_height(self._height())

    def _open(self, path, exe=None, args=None):
        res = self.ctx.windows.open_or_focus(path, exe, args)
        if res == "focused" and self.island:
            self.island.collapse()

    def _toggle_live(self):
        self.ctx.live.toggle()
        if self.ctx.live.running and self.island and "trans" in self.island.nav.keys():
            self.ctx.pages["trans"].show_live()
            self.island.show_page("trans")

    def set_muted(self, muted: bool):
        self.a_mute.set_on(muted, G.MUTE if muted else G.VOLUME, "已静音" if muted else "静音")
