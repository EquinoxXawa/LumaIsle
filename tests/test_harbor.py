"""收起态编排、任务台、天气、提示音与后台预算的离线回归。"""
import array
import copy
import hashlib
import math
import os
import unittest
import wave
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6 import QtCore, QtGui, QtWidgets

from lumaisle.core.config import cfg, DEFAULTS, _preferences
from lumaisle.core.lifecycle import ServiceManager
from lumaisle.services.lyrics import Lyrics
from lumaisle.ui import cues, deck
from lumaisle.ui.anim import Motion
from lumaisle.ui.compact import CompactView
from lumaisle.ui.deck_editor import DeckEditor
from lumaisle.ui.workfeed import WorkFeed


class DeckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for override in (patch.object(cfg,'data',copy.deepcopy(DEFAULTS)),patch.object(cfg,'save'),
                         patch.object(Motion,'reduced',False)):
            override.start()
            self.addCleanup(override.stop)
        self.c=CompactView()
        self.c.weather=('','23°','')
        self.c.set_media(dict(title='Demo',playing=True,has_session=True,position=1.,duration=120))
        self.c.set_lyrics(Lyrics([(0.,'Test')],[(0.,'演示')]))
        self.feed=WorkFeed()
        self.feed.set_pages(['agents','trans','msg'])

    def test_reorder_validation_and_export(self):
        self.assertEqual(deck.normalize('idle',['pet','clock','clock','invalid']),['pet','clock'])
        self.assertEqual(deck.normalize('music',['bars','play']),['lyrics','bars','play'])
        self.assertIn('clock',deck.normalize('idle',['jobs','weather']))
        editor=DeckEditor()
        self.addCleanup(editor.deleteLater)
        editor.begin();editor.preset(2);editor.move_key('cpu',-1)
        self.assertEqual(editor.draft['idle'][0],'cpu')
        self.assertEqual(cfg.get('island.idle_modules')[0],'pet')
        editor.begin();self.assertEqual(editor.draft['idle'][0],'pet')
        self.assertEqual(_preferences(cfg.data)['island']['music_modules'],self.c.music_modules)

    def test_slots_stay_disjoint_and_inside_capsule(self):
        self.feed.translation(1,123)
        self.c.jobs=self.feed.jobs
        self.c.badges=dict(mail=2,qq=1,wechat=1)
        for scene in deck.ORDER:
            for order in (*deck.PRESETS[scene].values(),deck.ORDER[scene],list(reversed(deck.ORDER[scene]))):
                setattr(self.c,scene+'_modules',list(order))
                for w in (210,280,337,415,740):
                    r=QtCore.QRectF(30,10,w,46)
                    slots=deck.layout(self.c,scene,r)
                    if scene=='music':
                        self.assertIn('lyrics',slots)
                        self.assertGreater(slots['lyrics'].width(),80)
                    end=r.left()
                    for slot in slots.values():
                        self.assertTrue(r.contains(slot),(scene,w,order,slot))
                        self.assertGreaterEqual(slot.left(),end)
                        end=slot.right()

    def test_click_targets_reset_with_changes(self):
        c=self.c
        c.set_view('music')
        c.music_modules=['play','pet','lyrics','jobs','cover']
        self.feed.translation(7,54);c.jobs=self.feed.jobs
        image=QtGui.QImage(900,120,QtGui.QImage.Format.Format_ARGB32_Premultiplied);image.fill(0)
        with QtGui.QPainter(image) as p:
            c.paint(p,QtCore.QRectF(0,0,*c.size_hint()),1.,.5)
            self.assertLess(c.play_rect.right(),c.cover_rect.left())
            self.assertTrue(c.work_rect and c.pet_rect)
            c.music_modules=['lyrics']
            c.paint(p,QtCore.QRectF(0,0,*c.size_hint()),1.,.5)
            self.assertTrue(c.lyric_rect)
            self.assertFalse(c.play_rect or c.cover_rect or c.work_rect or c.pet_rect)
            c.media['playing']=False
            c.paint(p,QtCore.QRectF(0,0,*c.size_hint()),1.,0.)
            self.assertTrue(c.play_rect and c.cover_rect)

    def test_empty_job_does_not_leave_space(self):
        c=self.c
        c.set_view('clock')
        start=c.size_hint()[0]
        self.feed.translation(7,54);c.jobs=self.feed.jobs
        self.assertGreater(c.size_hint()[0],start)
        self.feed.downloads([dict(name='demo',size=134332,speed=1000)],[])
        c.jobs=self.feed.jobs
        self.assertLess(c.size_hint()[0]-start,100)
        self.feed.set_pages([]);c.jobs=self.feed.jobs
        self.assertEqual(c.size_hint()[0],start)

    def test_motion_and_plain_mode(self):
        c=self.c;c.set_view('music')
        r=QtCore.QRectF(0,0,480,64)
        image=QtGui.QImage(480,64,QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        path=QtGui.QPainterPath();path.addRoundedRect(r,30,30)
        def frame(t):
            image.fill(0)
            with QtGui.QPainter(image) as p:
                c.fx._media_light(p,path,r,c,t)
            return bytes(image.constBits())
        self.assertNotEqual(frame(5.),frame(6.))
        c.fx.cover_style='plain';self.assertEqual(frame(5.),frame(6.))
        c.fx.cover_style='mist';Motion.reduced=True;self.assertEqual(frame(5.),frame(6.))
        Motion.reduced=False;c.media['playing']=False;self.assertEqual(frame(5.),frame(6.))

    def test_subpixel_lyric_gradient_stays_in_range(self):
        from lumaisle.ui.lyric_flow import draw_line
        image=QtGui.QImage(800,100,QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        warnings=[]
        handler=QtCore.qInstallMessageHandler(lambda kind, ctx, text: warnings.append(text))
        try:
            with QtGui.QPainter(image) as p:
                for n in range(81):
                    r=QtCore.QRectF(312.71+n*.03,0.,105.17+n*.08,65.)
                    draw_line(p,r,self.c.lyrics,0,1.,21,QtGui.QColor('#33caaf'))
        finally:
            QtCore.qInstallMessageHandler(handler)
        self.assertFalse([m for m in warnings if 'QGradient' in m])

    def test_weather_codes_and_lunar_period(self):
        self.assertAlmostEqual(deck.moon_phase(947182440),0.)
        self.assertAlmostEqual(deck.moon_phase(947182440+29.530588853*43200),.5)
        image=QtGui.QImage(90,42,QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        for code in ('01n','01d','02d','04d','09n','11n','13d','50d'):
            self.c.weather_code=code
            image.fill(0)
            with QtGui.QPainter(image) as p:
                deck.weather(p,QtCore.QRectF(0,0,90,42),self.c,12.)
            self.assertNotEqual(image.pixelColor(45,21).alpha(),0)

    def test_visible_data_demand_suspends_when_hidden(self):
        m=ServiceManager();svc=Mock();m.register('perf',svc);m.start();m.set_context(False)
        m.set_compact_demand({'perf'});svc.resume.assert_called_once()
        m.set_compact_demand({'perf'});svc.resume.assert_called_once()
        m.set_context(False,True);m.set_compact_demand({'perf'});self.assertEqual(svc.pause.call_count,2)
        m.set_context(True);self.assertEqual(svc.resume.call_count,2)

    def test_unique_and_bounded_cues(self):
        hashes=set()
        for key in cues.CUES:
            with wave.open(str(cues.cue_path(key)),'rb') as wav:
                self.assertEqual((wav.getnchannels(),wav.getsampwidth()),(1,2))
                self.assertLess(wav.getnframes()/wav.getframerate(),.55)
                data=wav.readframes(wav.getnframes());hashes.add(hashlib.sha256(data).digest())
                values=array.array('h',data)
                self.assertLessEqual(max(map(abs,values)),9600)
                self.assertEqual((values[0],values[-1]),(0,0))
                self.assertGreater(math.sqrt(sum(x*x for x in values)/len(values)),200.)
        self.assertEqual(len(hashes),9)

    @patch('winsound.PlaySound')
    def test_preview_and_quiet_and_individual_mute(self, sound):
        player=cues.CuePlayer()
        self.assertFalse(player.play('mail',quiet=True))
        self.assertTrue(player.play('privacy',quiet=True))
        self.assertFalse(player.play('privacy'))
        cfg.set('cues.enabled',False)
        self.assertTrue(player.play('done',preview=True))
        self.assertFalse(player.play('done'))
        cfg.set('cues.enabled',True);cfg.set('cues.download',False)
        self.assertFalse(cues.CuePlayer().play('download'))
        self.assertEqual(sound.call_count,2)
