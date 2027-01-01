"""共鸣：使用现有媒体会话。导入仅处理用户选择的本地歌词，随曲目校验。"""
from pathlib import Path
import math
from PySide6 import QtCore, QtGui, QtWidgets
from ...core.config import cfg
from ...services.lyrics import Lyrics, parse_lrc_words, parse_yrc
from ..atmosphere import Living, music_art, label, pool, alpha, R, V, Qt
from ..theme import G, W, theme
from ...services.media_profile import TYPES, FORMATS, parse_timed
from ..widgets import Label, IconButton, PillButton, Slider, Segmented, hbox, vbox
from .base import Page
from .home import SeekLine

STYLES = ('flow', 'vinyl', 'pure')


def load_local(path):
    f = Path(path)
    if f.suffix.lower() not in FORMATS or f.drive.startswith('\\\\') or not f.is_file() or f.stat().st_size > 2*1024*1024:
        raise ValueError('请选择 2 MB 以内的本地歌词')
    raw = f.read_bytes()
    try:
        text = raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('gb18030')
    ext=f.suffix.lower()
    if ext=='.txt':
        if not text.strip():raise ValueError('空文本')
        return text.strip()
    if ext in ('.ttml','.srt','.vtt'):
        lines,words=parse_timed(text,ext)
    else:
        lines, words = parse_yrc(text) if ext=='.yrc' else parse_lrc_words(text)
    if not lines or not any(s.strip() for _, s in lines):
        raise ValueError('没有可用时间轴')
    if any(not math.isfinite(t) or t < -60 or t > 86400 for t, _ in lines):
        raise ValueError('无效时间轴')
    if words and len(words) != len(lines):
        words = None
    if words:
        pairs = sorted(zip(lines, words), key=lambda pair:pair[0][0])
        lines = [x[0] for x in pairs]
        words = [x[1] for x in pairs]
    else:
        lines = sorted(lines, key=lambda pair:pair[0])
    if len(lines)>12000:raise ValueError('时间轴过长')
    result=Lyrics(lines, [], words)
    result.origin='本地 '+ext[1:].upper()
    return result


class Artwork(Living):

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setFixedHeight(205)
        self.setMinimumWidth(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip('点击查看完整歌词 · 拖出为独立播放器')
        self.art = R()
        self.press = None
        self.in_transit = False

    def mousePressEvent(self, event):
        self.press = event.globalPosition()

    def mouseMoveEvent(self, event):
        if self.press and (event.globalPosition()-self.press).manhattanLength() > 22:
            self.press = None
            self.ctx.hub.detach('music', event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event):
        if self.press is not None and self.ctx.island:
            self.ctx.island.follow('lyrics')
        self.press = None

    def paintEvent(self, event):
        if self.ctx.island is None:
            return
        c = self.ctx.island.compact
        style = cfg.get('hub.player', 'flow')
        t = self.spin(c.playing() and style != 'pure' and c.fx.on('music') and not c.fx.saving())
        w, h = self.width(), self.height()
        side = min(154., w*.34)
        self.art = R(21, (h-side)*.5, side, side)
        with QtGui.QPainter(self) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            mask = QtGui.QPainterPath()
            mask.addRoundedRect(R(self.rect()), 21, 21)
            p.setClipPath(mask)
            p.fillPath(mask, theme.card())
            ink = theme.accent_text()
            tone = c.light.color() if c.cover else theme.accent
            if style != 'pure':
                for j, color in enumerate((tone, theme.accent, QtGui.QColor(theme.pal['glow']))):
                    pool(p, V(w*(.4+.45*math.cos(t*.38+j*2.)), h*(.6+.62*math.sin(t*.45+j))), w*.58, color, .24 if j == 0 else .13)
                for j in range(3):
                    q = QtGui.QPainterPath(V(0, h-18))
                    dy = math.sin(t*.86+j*.52)*27
                    q.cubicTo(w*.25, h-45+dy, w*.76, h+dy, w, h-24-dy*.67)
                    p.strokePath(q, QtGui.QPen(alpha(ink, .15-j*.035), 1.2))
            if not self.in_transit:
                music_art(p, self.art, c, t, style)
            x = self.art.right()+22
            room = w-x-18
            if h < 180:
                p.translate(0, -16)
            label(p, R(x, 22, room, 19), c.media.get('app_name') or '系统媒体会话', 11, ink)
            label(p, R(x, 48, room, 33), c.media.get('title') or '等待播放', 21 if room > 240 else 16, None, W.DemiBold)
            label(p, R(x, 84, room, 20), c.media.get('artist') or '从桌面播放器开始播放', 12, theme.text2())
            _, line, tr = c.lyric_now()
            label(p, R(x, 119, room, 25), line or ('已暂停' if c.media.get('title') and not c.playing() else '点击查看歌词'), 14, theme.text(), W.DemiBold)
            if tr and c.lyric_translation:
                label(p, R(x, 143, room, 19), tr, 11, theme.text2())


class MusicPage(Page):
    key, glyph, title, height = 'music', G.MUSIC, '音乐', 435

    def __init__(self, ctx):
        super().__init__(ctx)
        self.art = Artwork(ctx)
        self.status = Label('', 11, level=2)
        self.styles = Segmented(['流光', '黑胶', '纯净'])
        self.styles.setMinimumWidth(168)
        self.styles.changed.connect(lambda j:cfg.set('hub.player', STYLES[j]))
        self.seek = SeekLine()
        self.seek.seek.connect(ctx.media.seek)
        self.players = PillButton('播放器', G.MUSIC, height=28)
        self.players.clicked.connect(self.menu)
        self.output = PillButton('输出', G.VOLUME, height=28)
        self.output.clicked.connect(lambda:self.ctx.pages['ctl']._out_menu())
        self.play = IconButton(G.PLAY, 42, 19, '播放或暂停', filled=True)
        self.play.clicked.connect(ctx.media.play_pause)
        prev = IconButton(G.PREV, 36, 15, '上一首')
        prev.clicked.connect(ctx.media.prev)
        nxt = IconButton(G.NEXT, 36, 15, '下一首')
        nxt.clicked.connect(ctx.media.next)
        self.vol = Slider(G.VOLUME, height=35)
        self.vol.moved.connect(lambda v:ctx.pages['ctl']._set_vol(v))
        self.vol.icon_clicked.connect(ctx.audio.toggle_mute)
        self.vol.setAccessibleName('播放音量')

        def btn(name, cb):
            b = PillButton(name, height=28)
            b.clicked.connect(cb)
            return b
        self.previous, self.next = prev, nxt
        self.controls = hbox(self.styles, None, self.players, self.output)
        self.actions = hbox(btn('歌词', lambda:self.island.follow('lyrics')), btn('本地歌词', self.local_menu), btn('校准', self.offset_menu), btn('桌面歌词', lambda:ctx.hub.detach('lyrics')), None)
        self.setLayout(vbox(self.controls, self.art, self.seek, hbox(None, prev, self.play, nxt, None), self.vol, self.actions, self.status, spacing=6, margins=(4, 2, 4, 3)))
        self.clock = QtCore.QTimer(self, interval=350, timeout=self.refresh)

    def adapt_width(self, w):
        self.height = 381 if w < 400 else 435
        self.art.setFixedHeight(158 if w < 400 else 205)
        self.output.setVisible(w >= 400)
        self.actions.setSpacing(2 if w < 400 else 6)

    def on_show(self):
        super().on_show()
        self.refresh()
        self.clock.start()

    def on_hide(self):
        self.clock.stop()
        super().on_hide()

    def set_volume(self, value, muted):
        self.vol.glyph = G.MUTE if muted else (G.VOLUME_LOW if value < .34 else G.VOLUME)
        self.vol.label = '静音' if muted else ''
        self.vol.set_value(value)

    def refresh(self):
        c = self.island.compact
        m = c.media
        style = cfg.get('hub.player')
        self.styles.set_index(STYLES.index(style) if style in STYLES else 0)
        self.seek.track = m
        self.seek.duration = m.get('duration') or 0.
        self.seek.setEnabled(bool(m.get('can_seek')))
        self.seek.update()
        available = bool(m.get('title') or m.get('has_session'))
        self.play.setEnabled(available and m.get('can_toggle',True))
        self.previous.setEnabled(available and m.get('can_prev', True))
        self.next.setEnabled(available and m.get('can_next', True))
        self.play.set_glyph(G.PAUSE if c.playing() else G.PLAY)
        local = self.ctx.hub.active_local
        state = '本地时间轴' if local else {'none':'无匹配', 'error':'正在重试', 'loading':'正在同步', 'ready':'同步正常'}.get(c._lyr_state, '暂无歌词')
        kind=m.get('kind','music')
        if c.lyrics:state=getattr(c.lyrics,'origin',state)
        elif kind!='music':state='仅显示媒体信息'
        elif not cfg.get('media.online',True):state='仅本地歌词'
        elif m.get('title') and not m.get('duration') and not m.get('song_id'):state='等待播放器提供时长'
        if self.ctx.hub.local_error:state='本地时间轴不可用 · 请重新选择'
        if not m.get('title'):state='等待播放器 · 点击播放器选择来源'
        elif cfg.get('hub.pinned_player') and cfg.get('hub.pinned_player')!=m.get('app_id'):state+=' · 已回退'
        self.status.setText(f"{TYPES.get(kind,'媒体')}   /   {state}   /   偏移 {c.lyric_offset_ms:+d} ms")

    def popup(self, entries):
        from .system import styled_menu
        menu = styled_menu(self)
        self.island.locks.add('menu')
        for name, cb in entries:
            menu.addAction(name).triggered.connect(lambda _, fn=cb:fn())
        menu.aboutToHide.connect(lambda:self.island.locks.discard('menu'))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(QtGui.QCursor.pos())

    def menu(self):
        from ...services.media import friendly_name
        players = getattr(self.ctx.media, 'available_players', ())
        selected = cfg.get('hub.pinned_player', '')

        def choose(name):
            cfg.set('hub.pinned_player', name)
        current=self.island.compact.media.get('app_id')
        ignored=cfg.get('media.ignored',[])
        entries=[(('✓  ' if not selected else '')+'自动选择', lambda:choose(''))]
        for player in players:
            if player not in ignored:
                entries.append((('✓  ' if player==selected else '')+'固定 · '+friendly_name(player),lambda k=player:choose(k)))
        if current:
            def ignore():
                if selected==current:cfg.set('hub.pinned_player','',False)
                cfg.set('media.ignored',list(dict.fromkeys([*ignored,current])))
            entries.extend([('设置媒体类型…',self.kind_menu),('优先使用当前播放器',lambda:cfg.set('media.priority',[current])),
                ('忽略当前播放器',ignore)])
        if ignored:entries.append(('恢复所有忽略项',lambda:cfg.set('media.ignored',[])))
        entries.append(('重置优先级',lambda:cfg.set('media.priority',[])))
        self.popup(entries)

    def kind_menu(self):
        app=self.island.compact.media.get('app_id')
        kinds=cfg.get('media.kinds',{})
        def choose(key):cfg.set('media.kinds',{**kinds,app:key})
        self.popup([(('✓  ' if kinds.get(app,'auto')==key else '')+name,lambda k=key:choose(k)) for key,name in TYPES.items()])

    def offset_menu(self):

        def adjust(amount):
            app = self.island.compact.media.get('app_id') or 'default'
            values = dict(cfg.get('hub.player_offsets', {}))
            values[app] = max(-10000, min(10000, values.get(app, 0)+amount)) if amount else 0
            cfg.set('hub.player_offsets', values)
            self.ctx.sync_offset()
            self.refresh()
        self.popup([(title, lambda n=n:adjust(n)) for title, n in [('播放器提前 0.1 秒', 100), ('播放器延后 0.1 秒', -100), ('重置当前播放器', 0)]]+[
            ('本曲校准与字号', lambda:self.island.follow('settings', 'lyrics'))])

    def refresh_match(self):
        self.ctx.hub.reload_local()
        self.refresh()

    def local_menu(self):
        self.popup([('选择原文或字幕…', lambda:self.pick('main')),('打开纯文本 · 不模拟时间轴',lambda:self.pick('text')),
                    ('重新扫描本地时间轴',self.refresh_match),('选择本地歌词库…',self.library),('关闭目录匹配',lambda:self.library(clear=True)),
                    ('只用本地文件' if cfg.get('media.online',True) else '允许在线匹配',self.toggle_online), ('选择翻译 LRC', lambda:self.pick('trans')),
                    ('选择罗马音 LRC', lambda:self.pick('roman')), ('切换译文 / 罗马音', self.ctx.hub.toggle_roman), ('解除本曲绑定', self.ctx.hub.unbind)])

    def toggle_online(self):
        cfg.set('media.online',not cfg.get('media.online',True))
        self.ctx.hub.reload_local()

    def library(self,clear=False):
        self.island.locks.add('dialog')
        try:folder='' if clear else QtWidgets.QFileDialog.getExistingDirectory(self,'选择已授权的本地歌词库')
        finally:self.island.locks.discard('dialog')
        if clear or folder:
            cfg.set('media.library',folder)
            self.ctx.hub.reload_local()

    def pick(self, kind):
        if kind!='text' and not self.island.compact.media.get('title'):
            self.status.setText('请先选择正在播放的歌曲')
            return
        self.island.locks.add('dialog')
        try:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self,'打开本地文件','','文字 (*.txt)' if kind=='text' else '时间轴 (*.lrc *.yrc *.srt *.vtt *.ttml)')
            if path and kind=='text':
                try:
                    body=load_local(path)
                    if not isinstance(body,str):raise ValueError
                    d=QtWidgets.QDialog(self);d.setWindowTitle('本地文本 · 无时间轴')
                    text=QtWidgets.QPlainTextEdit();text.setReadOnly(True);text.setPlainText(body)
                    d.setLayout(vbox(text));d.resize(490,380);d.exec();d.deleteLater()
                except (ValueError,OSError):self.status.setText('无法打开本地文本')
                return
        finally:
            self.island.locks.discard('dialog')
        if path:
            self.ctx.hub.attach_lyrics(path, kind)
