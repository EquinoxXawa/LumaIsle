"""岛身编排与事件声音。预览使用独立状态及演示数据，不读取用户内容。"""
import math
import time
from PySide6 import QtCore, QtGui, QtWidgets

from ..core.config import cfg
from ..services.lyrics import Lyrics
from . import deck, cues
from .anim import Motion
from .compact import CompactView
from .horizon import Heading
from .theme import G, W, theme
from .widgets import FlatRow, IconButton, Label, PillButton, ScrollArea, Segmented, ToggleSwitch, hbox, vbox
from .workfeed import Job

Qt = QtCore.Qt


class Preview(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(88)
        self.setAccessibleName('收起态动态预览 · 示例数据')
        self.frame = QtCore.QTimer(self, interval=33, timeout=self.update)
        c = self.c = CompactView()
        c.auto_scene = False
        c.set_media(dict(title='潮声',artist='光屿',has_session=True,playing=True,duration=180))
        c.set_lyrics(Lyrics([(0.,'海风穿过灯塔'),(4.,'在潮汐之间')],[(0.,'Wind at the lighthouse'),(4.,'Between the tides')]))
        c.set_lyric_size(17)
        c.set_monitor(dict(cpu=36,net_up=8600,net_down=1850000,history=dict(cpu=[12,40,24,63,48,68,39,36])))
        c.weather=('','22°','');c.weather_code='02d'
        c.media_pos=lambda: 1.4 if Motion.reduced else time.monotonic()%8
        art=QtGui.QImage(80,80,QtGui.QImage.Format.Format_RGB32)
        with QtGui.QPainter(art) as p:
            g=QtGui.QLinearGradient(0,0,0,80)
            g.setColorAt(0,QtGui.QColor('#314b91'));g.setColorAt(.72,QtGui.QColor('#f4aa78'));g.setColorAt(1,QtGui.QColor('#123655'))
            p.fillRect(art.rect(),g);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QtGui.QColor('#ffecaa'))
            p.drawEllipse(QtCore.QPointF(47,42),14,14);p.setBrush(QtGui.QColor('#234260'));p.drawEllipse(QtCore.QPointF(23,86),80,30)
        c.set_cover(art)
        self.show_job = True

    def showEvent(self,e):
        if not Motion.reduced:
            self.frame.start()

    def hideEvent(self,e):
        self.frame.stop()

    def paintEvent(self,e):
        c = self.c
        c.jobs = (Job('agents','demo',G.CHAT,'整理项目文档','进行中','进行中','info'),) if self.show_job else ()
        w,h = c.size_hint()
        with QtGui.QPainter(self) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
            p.translate(self.width()/2,self.height()/2)
            scale=min(1., max(1,self.width()-10)/w)
            p.scale(scale,scale)
            r = QtCore.QRectF(-w/2,-h/2,w,h)
            outline=QtGui.QPainterPath();outline.addRoundedRect(r,h/2,h/2)
            p.fillPath(outline,theme.tint_brush(r));p.setClipPath(outline)
            c.fx.surface(p,outline,r,None,c)
            c.paint(p,r,1.,.34+.2*math.sin(time.monotonic()*4.))
            p.strokePath(outline,QtGui.QPen(theme.stroke(True),1.4))


class DeckEditor(QtWidgets.QWidget):
    finished = QtCore.Signal(bool)

    def __init__(self):
        super().__init__()
        self.preview = Preview()
        self.tabs = Segmented(['空闲','播放中'],height=30)
        self.tabs.changed.connect(self._change)
        self.job = ToggleSwitch('模拟进行中的任务')
        self.job.setChecked(True)
        self.job.clicked.connect(self._sample)
        self.cards = ScrollArea()
        self.list = vbox(spacing=3)
        self.cards.inner.setLayout(self.list)
        self.presets = []
        for i in range(4):
            b = PillButton('模板',height=28)
            b.clicked.connect(lambda index=i:self.preset(index))
            self.presets.append(b)
        self.buttons = {}
        for key, name in deck.NAMES.items():
            label = Label(name,12,W.Medium)
            up = IconButton(G.UP,30,12,'向左移 · '+name)
            down = IconButton(G.DOWN,30,12,'向右移 · '+name)
            toggle = ToggleSwitch('显示'+name)
            up.clicked.connect(lambda k=key:self.move_key(k,-1))
            down.clicked.connect(lambda k=key:self.move_key(k,1))
            toggle.clicked.connect(lambda checked,k=key:self.toggle(k,checked))
            row = FlatRow();row.setLayout(hbox((label,1),up,down,toggle,spacing=5,margins=(12,2,10,2)))
            self.list.addWidget(row)
            self.buttons[key]=(row,label,up,down,toggle)
        self.cancel = PillButton('取消',height=30)
        self.apply = PillButton('应用布局',G.CHECK,primary=True,height=30)
        self.cancel.clicked.connect(lambda:self.finished.emit(False))
        self.apply.clicked.connect(lambda:self.finished.emit(True))
        self.hint = Label('上下调整顺序，岛内从左到右排列 · 窄屏自动精简',11,level=2)
        self.setLayout(vbox(Heading('岛身编排','模拟任务',self.job),self.tabs,self.preview,hbox(*self.presets,spacing=4),
                            self.hint,(self.cards,1),hbox(None,self.cancel,self.apply),spacing=5,margins=(4,0,4,4)))

    def begin(self):
        self.draft={key:deck.normalize(key,cfg.get(f'island.{key}_modules')) for key in deck.ORDER}
        self.original={key:list(items) for key,items in self.draft.items()}
        self.preview.c.fx.reload()
        self.preview.c.set_lyric_size(cfg.get('media.lyric_size', 13))
        self.preview.c.set_lyric_options(translation=cfg.get('media.lyric_translation', True),
                                         karaoke=cfg.get('media.lyric_karaoke', True))
        self.tabs.set_index(0)
        self._change(0)

    def _sample(self, checked):
        self.preview.show_job=checked
        self.preview.update()

    def _change(self,index):
        self.scene=('idle','music')[index]
        self.preview.c.set_view('clock' if not index else 'music')
        self.cards.verticalScrollBar().setValue(0)
        self._refresh()

    def preset(self,index):
        self.draft[self.scene] = list(list(deck.PRESETS[self.scene].values())[index])
        self._refresh()

    def toggle(self,key,checked):
        order = self.draft[self.scene]
        if checked and key not in order:
            order.append(key)
        elif not checked and key in order:
            order.remove(key)
        self._refresh()

    def move_key(self,key,delta):
        order = self.draft[self.scene]
        if key in order and 0 <= (j:=order.index(key)+delta) < len(order):
            order.remove(key);order.insert(j,key)
            self._refresh()
            self.cards.ensureWidgetVisible(self.buttons[key][0])

    def _refresh(self):
        order = self.draft[self.scene]
        for b,(name,keys) in zip(self.presets,deck.PRESETS[self.scene].items()):
            b.set_text(name);b.set_primary(tuple(order)==keys)
        for key,(row,label,up,down,switch) in self.buttons.items():
            self.list.removeWidget(row)
            row.setVisible(key in deck.ORDER[self.scene])
        for key in order+[k for k in deck.ORDER[self.scene] if k not in order]:
            row,label,up,down,switch=self.buttons[key]
            self.list.addWidget(row)
            j = order.index(key) if key in order else -1
            label.setText((f'{j+1:02}   ' if j>=0 else '—    ')+deck.NAMES[key])
            up.setEnabled(j>0);down.setEnabled(0<=j<len(order)-1)
            switch.setChecked(j>=0)
            only = [k for k in order if k not in ('jobs','weather')]
            switch.setEnabled(key!='lyrics' and only!=[key])
        setattr(self.preview.c,self.scene+'_modules',list(order))
        self.preview.update()


class SoundEditor(QtWidgets.QWidget):
    finished = QtCore.Signal()
    choices = ('auto', *cues.BANKS)

    def __init__(self):
        super().__init__()
        self.player = cues.CuePlayer()
        self.back = IconButton(G.BACK, 30, 14, '返回收起设置')
        self.back.clicked.connect(self.finished.emit)
        self.master = ToggleSwitch('全部提示音')
        self.master.clicked.connect(lambda v: self._set('enabled', v))
        self.bank = Segmented(list(cues.BANKS.values()), height=30)
        self.bank.setAccessibleName('默认音色')
        self.bank.changed.connect(lambda j: self._set('bank', list(cues.BANKS)[j]))
        self.volume = Segmented([label for label, _ in cues.LEVELS.values()], height=30)
        self.volume.setAccessibleName('光屿提示音音量')
        self.volume.changed.connect(lambda j: self._set('level', list(cues.LEVELS)[j]))
        self.hint = Label('', 11, level=2)
        self.last = 'message'
        self.compare = PillButton('对比试听', G.PLAY, height=27)
        self.compare.clicked.connect(self.compare_last)
        self._second = QtCore.QTimer(self, singleShot=True, interval=820)
        self._second.timeout.connect(lambda: self._listen(self.last, 'wood'))
        self.scroll = ScrollArea()
        rows = []
        self.switches, self.plays, self.tones = {}, {}, {}
        for key, title in cues.CUES.items():
            play = IconButton(G.PLAY, 30, 13, '试听 · '+title)
            play.clicked.connect(lambda k=key: self.preview(k))
            tone = Segmented(['跟随', *cues.BANKS.values()], height=27)
            tone.setMinimumWidth(142)
            tone.setMaximumWidth(227)
            tone.setAccessibleName(title+'音色')
            tone.changed.connect(lambda j, k=key: self._set('tone_'+k, self.choices[j]))
            switch = ToggleSwitch(title+'提示音')
            switch.clicked.connect(lambda value, k=key: self._set(k, value))
            self.switches[key], self.plays[key], self.tones[key] = switch, play, tone
            row = FlatRow()
            label = Label(title, 12, W.Medium)
            label.setMinimumWidth(63)
            row.setLayout(hbox((label, 1), (tone, 2), play, switch, spacing=4, margins=(6, 5, 5, 5)))
            rows.append(row)
        self.scroll.inner.setLayout(vbox(*rows, None, spacing=3))
        self.setLayout(vbox(Heading('事件提示音', '总开关', self.master, self.back),
                            hbox(Label('默认音色', 12, W.Medium), (self.bank, 1)),
                            hbox(Label('提示音量', 12, W.Medium), (self.volume, 1)),
                            hbox((self.hint, 1), self.compare), (self.scroll, 1),
                            spacing=6, margins=(4, 0, 4, 4)))

    def _set(self, key, value):
        self._second.stop()
        cfg.set(key+'.sound' if key in ('privacy', 'proxy') else 'cues.'+key, value)
        if key.startswith('tone_'):
            self.last = key[5:]
        self.begin()

    def begin(self):
        on = bool(cfg.get('cues.enabled', True))
        self.master.setChecked(on)
        self.bank.set_index(list(cues.BANKS).index(cues.bank_for()))
        self.volume.set_index(list(cues.LEVELS).index(cues.level()))
        self.hint.setText(('对比：' if on else '已静音 · 可试听：')+cues.CUES[self.last])
        for key, switch in self.switches.items():
            choice = cfg.get('cues.tone_'+key)
            self.tones[key].set_index(self.choices.index(choice) if choice in self.choices else 0)
            switch.setChecked(cues.enabled(key))
            switch.setEnabled(on)

    def _listen(self, key, bank):
        ok = self.player.play(key, preview=True, bank=bank)
        self.hint.setText(('试听' if ok else '无法播放')+' · '+cues.CUES[key]+'  /  '+cues.BANKS[bank])

    def preview(self, key):
        self._second.stop()
        self.last = key
        self._listen(key, cues.bank_for(key))

    def compare_last(self):
        # 对比不改变设置；离开本页、切换事件或修改音量时取消第二声。
        self._listen(self.last, 'mist')
        self._second.start()

    def hideEvent(self, event):
        self._second.stop()
        super().hideEvent(event)
