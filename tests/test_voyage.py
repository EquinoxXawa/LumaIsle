"""离线回归：全部使用合成事件、临时目录和模拟会话。"""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtWidgets
from lumaisle.core import start_guard
from lumaisle.core.config import cfg, _preferences, _validate_hub
from lumaisle.core.voyage import SceneEngine, Timeline, calculate, interpret, match, ordered, Metrics
from lumaisle.services.media import MediaService
from lumaisle.ui.floaters import dropped
from lumaisle.ui.history_plot import HistoryPlot
from lumaisle.ui.hub import Hub
from lumaisle.ui.pages.music_room import load_local
from lumaisle.ui.pages.studio import START, skin
from lumaisle.ui.signal_flow import Badge, SignalFeed


class VoyageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_math_is_not_an_interpreter(self):
        self.assertEqual(calculate('3*(2+1)-4/2'), '7')
        for bad in ['1/0', '3**100', 'open(1)', 'min(1,2)', '10' * 500, '(-2).__class__', '[3]']:
            self.assertIsNone(calculate(bad))

    def test_search_commands(self):
        self.assertEqual(interpret('10m')[:2], ('timer',600))
        self.assertEqual(interpret('32°F')[1], '0 °C')
        self.assertEqual(interpret('亮度 0')[1], 0)
        for bad in ['48h', '音量 101', '0分钟', '亮度 -3']:
            self.assertIsNone(interpret(bad))

    def test_scene_priority_and_recovery(self):
        rules=[dict(when='sharing',scene='meeting'), dict(when='playing',scene='music')]
        eng=SceneEngine()
        self.assertEqual(eng.resolve(rules,{'playing':True},now=0),'normal')
        self.assertEqual(eng.resolve(rules,{'playing':True},now=2),'music')
        self.assertEqual(eng.resolve(rules,{'playing':True,'sharing':True},now=3),'meeting')
        self.assertEqual(eng.resolve(rules,{},'office',4),'office')
        self.assertEqual(eng.resolve(rules,{},now=5),'office')
        self.assertEqual(eng.resolve(rules,{},now=7),'normal')

    def test_midnight(self):
        r=dict(when='night',value='22-7',scene='night')
        self.assertEqual([match(r,dict(hour=n)) for n in (21,22,0,6,7)],[False,True,True,True,False])

    def test_timeline_private_and_expiring(self):
        path=self.root/'events.json';t=Timeline(path,1)
        t.add('message','msg');t.add('message','msg');t.add('user@example.test','clip')
        self.assertEqual(len(t.events),1)
        t.events[0].pinned=True;t.events[0].remind=time.time()+30;t.flush()
        self.assertNotIn('@',path.read_text());self.assertTrue(Timeline(path).events[0].pinned)
        t.events[0].stamp-=86410;t.prune();self.assertFalse(t.events)
        t.days=0;t.add('message','msg');t.flush();self.assertEqual(json.loads(path.read_text()),[])

    def test_preferences_and_diagnostics_are_private(self):
        data=_preferences({'hub':dict(player='flow',local_lrc={'private':'local-path'},rules=['Secret'])})
        self.assertEqual(data['hub'],{'player':'flow'})
        report=Metrics().report(16,[dict(name='agent',error='sensitive')]);self.assertNotIn('sensitive',str(report))

    def test_bad_preferences_do_not_break_ui(self):
        d={'hub':dict(order=None,large=[3,{},'hero','hero'],days=-2,translation_px=100,rules=[[],None],player_offsets={'abc':'z'})}
        _validate_hub(d);self.assertEqual(d['hub']['large'],['hero']);self.assertEqual(d['hub']['player_offsets'],{})
        self.assertEqual(ordered(['b','b','unknown'],['a','b']),['b','a'])

    def test_appearance_only(self):
        self.assertEqual(skin(START),START)
        for bad in [dict(script='x'),dict(text=START['base']),dict(radius=True),dict(font='x\n'),dict(motion=9)]:
            with self.assertRaises(ValueError):skin({**START,**bad})

    def test_player_override_and_fallback(self):
        def session(name,status):
            return SimpleNamespace(source_app_user_model_id=name,get_playback_info=lambda:SimpleNamespace(playback_status=status))
        a,b=session('a',4),session('b',5)
        with patch.dict(cfg.data['hub'],pinned_player='b'):
            self.assertIs(MediaService._choose(None,[a,b]),b)
            self.assertIs(MediaService._choose(None,[a]),a)

    def test_local_timeline(self):
        f=self.root/'demo.lrc';f.write_text('[00:03.00]Second\n[00:01.00]First',encoding='utf-8')
        lyrics=load_local(f);self.assertEqual(lyrics.at(2)[1],'First')
        f.write_text('no timestamps',encoding='utf8')
        with self.assertRaises(ValueError):load_local(f)

    def test_image_prompt_is_opt_in_for_unknown_sources(self):
        hub=MagicMock();i=hub.i;i.compact.privacy=[];i.quiet=i.scene_silent=False;hub.own_shot=-100
        with patch('lumaisle.ui.hub.image_actions') as ask,patch.dict(cfg.data['hub'],image_prompt=False,capture_prompt=True):
            Hub.clip_image(hub,'sample.png','other.exe');ask.assert_not_called()
            Hub.clip_image(hub,'sample.png','snippingtool.exe');ask.assert_called_once()
            i.compact.privacy=[{'kind':'screen'}];Hub.clip_image(hub,'sample.png','sharex.exe');ask.assert_called_once()

    def test_drop_is_in_memory_before_consent(self):
        i=MagicMock();i.compact.privacy=[];mime=QtCore.QMimeData()
        mime.setImageData(QtGui.QImage(16,16,QtGui.QImage.Format.Format_RGB32))
        with patch('lumaisle.ui.floaters.offer') as ask, patch('lumaisle.ui.floaters.run_bg') as bg:
            self.assertTrue(dropped(i,mime));ask.assert_called_once();bg.assert_not_called()
            self.assertIsInstance(ask.call_args.args[1]['payload'],QtGui.QImage)
            mime.clear();mime.setText('a'*4001);self.assertFalse(dropped(i,mime))
            mime.clear();mime.setUrls([QtCore.QUrl('https://example.org/')]);self.assertFalse(dropped(i,mime))

    def test_actionable_drops_do_not_merge(self):
        feed=SignalFeed();b=Badge('','demo','',('clip',None),source='stash',actions=(('保存','note'),))
        feed.submit(b,5,now=1);feed.submit(b,5,now=2)
        self.assertTrue(all(p.badge.actions for p in feed.queue))

    def test_history_and_compare(self):
        plot=HistoryPlot();self.addCleanup(plot.deleteLater)
        plot.set_series('cpu',range(910));self.assertEqual(len(plot.values),60)
        plot.limit=900;plot.set_series('cpu',[0]*899+[100],[6]*900)
        self.assertEqual(max(plot.values),100);self.assertEqual(len(plot.compare),900)
        plot.set_series('gpu',[]);self.assertEqual(plot.compare,[])

    def test_recovery_only_affects_failed_version(self):
        with patch.object(start_guard,'_pending',None),patch.object(start_guard,'recovery',''):
            for _ in range(2):self.assertTrue(start_guard.allow_patch(self.root,'test'))
            self.assertFalse(start_guard.allow_patch(self.root,'test'))
            self.assertTrue(start_guard.allow_patch(self.root,'new'));start_guard.healthy()
            self.assertEqual(json.loads((self.root/'boot-health.json').read_text())['attempts'],0)
