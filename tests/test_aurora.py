"""浮光回归：假播放器、合成输入、独立配置。不打开音频设备。"""
import copy
import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from lumaisle.core.config import DEFAULTS, EFFECTS, cfg, _preferences
from lumaisle.services.lyrics import (Lyrics, LyricsService, calibration_key, parse_lrc,
                                       parse_lrc_words, parse_yrc, track_offset)
from lumaisle.services.media import MediaService
from lumaisle.services.netease import NeteaseLog
from lumaisle.services.spectrum import Spectrum, analyze
from lumaisle.ui.anim import Motion
from lumaisle.ui.compact import CompactView


class SyncTests(unittest.TestCase):
    def test_lrc_offset_and_no_fixed_early_switch(self):
        timeline = parse_lrc('[offset:+250]\n[00:03.00]A\n[00:04.00]B')
        self.assertEqual(timeline, [(2.75, 'A'), (3.75, 'B')])
        lyr = Lyrics(timeline, [])
        self.assertEqual(lyr.at(3.70)[1], 'A')
        self.assertEqual(lyr.at(3.75)[1], 'B')
        lines, words = parse_lrc_words('[offset:-500]\n[00:04]<00:04>A<00:05>')
        self.assertEqual(lines, [(4.5, 'A')])
        self.assertEqual(words, [[(4.5, 5.5, 'A')]])

    def test_relative_and_absolute_word_clocks(self):
        for anchor in (0, 10000):
            _, words = parse_yrc(f'[10000,2000]({anchor},1000,0)A({anchor+1000},1000,0)B')
            self.assertEqual(words[0], [(10.,11.,'A'), (11.,12.,'B')])

    def test_per_song_adjustment_and_privacy(self):
        a = dict(title='Demo', artist='Local', song_id='1')
        b = dict(a, song_id='2')
        with patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(cfg, 'save'):
            self.assertNotEqual(calibration_key(a), calibration_key(b))
            self.assertEqual(track_offset(a, 100), 100)
            self.assertEqual(track_offset(b), 0)
            self.assertEqual(track_offset(b, -200), -200)
            self.assertEqual(track_offset(a), 100)
            self.assertNotIn('Demo', str(cfg.get('media.track_offsets')))
            self.assertNotIn('track_offsets', _preferences(cfg.data)['media'])
            self.assertEqual(track_offset(a, reset=True), 0)
            self.assertEqual(track_offset(b), -200)

    def test_search_does_not_choose_cover_or_studio_for_live(self):
        stub = Mock()
        stub._searchable = LyricsService._searchable
        stub._netease_json.return_value = {'result': {'songs': [
            {'name':'Demo','id':1,'duration':180000,'artists':[{'name':'Other'}]},
            {'name':'Demo','id':2,'duration':181000,'artists':[{'name':'Match'}]}]}}
        m = dict(title='Demo',artist='Match',duration=180)
        self.assertEqual(LyricsService._search(stub, m), '2')
        self.assertEqual(LyricsService._search(stub, dict(m, title='Demo (Live)')), '')
        self.assertTrue(LyricsService._different_recording(m, dict(m, duration=210)))
        self.assertFalse(LyricsService._different_recording(m, dict(m, duration=0)))

    def test_monitor_uses_last_emitted_anchor_and_speed(self):
        svc = MediaService()
        events = []
        svc.changed.connect(events.append)
        initial = dict(playing=True, has_session=True, position=2., rate=1.5, stamp=0.)
        svc._publish(initial)
        svc._publish(dict(initial, stamp=1., position=3.6))
        self.assertEqual(len(events), 1)
        svc._publish(dict(initial, stamp=2., position=5.2))
        self.assertEqual(len(events), 2)

    def test_repeated_stale_smtc_snapshot_is_not_a_seek(self):
        svc = MediaService()
        emitted = []
        svc.changed.connect(emitted.append)
        sample = dict(playing=True, has_session=True, position=0., source='smtc', duration=180)
        for t in (1., 2., 3.):
            svc._publish(dict(sample, stamp=t))
        self.assertEqual(len(emitted), 1)
        svc._publish(dict(sample, stamp=4., position=25.))
        self.assertEqual(emitted[-1]['position'], 25.)

    def test_log_seek_survives_buffer_complete_and_repeat(self):
        log = NeteaseLog()
        log.track = dict(id='7', title='Demo', duration=120)
        prefix = '[10:11:1229/120000:123:INFO:【playing】'
        load = prefix+'"native播放资源load完成", {"songId":7}'
        with patch('lumaisle.services.netease._event_mono', side_effect=[0., 3., 3.2, 8., 74.]):
            log._line(load)
            log._line(prefix+'"setPlayingPosition", 50')
            log._line(load)
            self.assertAlmostEqual(log._now_pos(4.), 51.)
            log._line(load)
            self.assertAlmostEqual(log._now_pos(9.), 56.)
            log._line(load)
            self.assertAlmostEqual(log._now_pos(74.), 0.)

    def test_missing_pause_event_does_not_advance_on_resume(self):
        svc = MediaService()
        def merged(t, playing):
            return svc._merge_clock(dict(song_id='1', duration=200, position=10+t, stamp=t,
                                         playing=True), playing)['position']
        self.assertEqual(merged(0, True), 10)
        self.assertEqual(merged(1, False), 11)
        self.assertEqual(merged(9, False), 11)
        self.assertEqual(merged(10, True), 11)
        self.assertEqual(merged(11, True), 12)


class AuroraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for override in (patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(cfg, 'save'),
                         patch.object(Motion, 'reduced', False)):
            override.start()
            self.addCleanup(override.stop)
        self.c = CompactView()

    def test_defaults_master_and_saving(self):
        fx = self.c.fx
        self.assertTrue(all(fx.on(k) for k in EFFECTS))
        fx.battery = True
        self.assertFalse(fx.on('spectrum'))
        fx.battery = False
        Motion.reduced = True
        self.assertFalse(fx.on('stories'))
        self.assertFalse(fx.on('transition'))
        Motion.reduced = False
        cfg.set('effects.art', False)
        cfg.set('effects.enabled', False)
        fx.reload()
        self.assertFalse(any(fx.on(k) for k in EFFECTS))
        cfg.set('effects.enabled', True)
        fx.reload()
        self.assertFalse(fx.on('art'))
        self.assertTrue(fx.on('glass'))

    def test_four_bands_and_silence(self):
        samples = np.arange(1920)/48000
        for index, hz in enumerate((75, 500, 2000, 6000)):
            signal = np.sin(2*np.pi*hz*samples)*.2
            values = analyze(np.column_stack((signal, signal)), 48000)
            self.assertEqual(int(np.argmax(values)), index)
        self.assertEqual(analyze(np.zeros(1920), 48000), (0.,)*4)
        self.assertEqual(analyze(np.full(1920, np.nan), 48000), (0.,)*4)
        spec = Spectrum()
        spec.enable(False)
        self.assertIsNone(spec.read())
        spec.close()

    def test_pause_is_compact_and_buttons_keep_their_targets(self):
        c = self.c
        c.set_view('music')
        c.set_media(dict(title='Demo', artist='Mock', has_session=True, playing=False, duration=200))
        c.set_lyric_size(28)
        c.set_lyrics(Lyrics([(0,'Test')], [(0,'示例')]))
        self.assertEqual(c.size_hint(), (218.,46.))
        image = QtGui.QImage(540,120,QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        with QtGui.QPainter(image) as p:
            for playing in (False, True, False):
                c.media['playing'] = playing
                c.paint(p, QtCore.QRectF(0,0,*c.size_hint()), 1., 0.)
                self.assertLess(c.cover_rect.right(), c.play_rect.left())
        self.assertEqual(c.size_hint()[1], 46.)

    def test_interlude_uses_timestamp_not_placeholder_dots(self):
        c = self.c
        c.set_media(dict(title='Demo', playing=True, has_session=True))
        c.set_lyrics(Lyrics([(5.,'A'),(10.,''),(18.,'B')], []))
        with patch('lumaisle.ui.aurora.interlude') as draw:
            for idx, pos, label, seconds in [(-1, 2., '前奏', 3.), (1, 11., '间奏', 7.)]:
                c._paint_break(None, QtCore.QRectF(), idx, pos, 0., 1., None)
                self.assertEqual(draw.call_args.args[5], label)
                self.assertEqual(draw.call_args.args[3], seconds)
