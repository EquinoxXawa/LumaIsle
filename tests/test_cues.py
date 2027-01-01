"""提示音必须能离线试听。测试拦截 Windows 外放，不修改真实配置。"""
import array
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtWidgets

from lumaisle.core.config import cfg, DEFAULTS, _preferences
from lumaisle.ui import cues
from lumaisle.ui.deck_editor import SoundEditor


class CueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(cues._gain_copy.cache_clear)
        for override in (patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(cfg, 'save'),
                         patch.object(cues, 'DATA_DIR', Path(tmp.name))):
            override.start()
            self.addCleanup(override.stop)
        player = patch('winsound.PlaySound')
        self.play = player.start()
        self.addCleanup(player.stop)

    def test_two_banks_independent_volume_and_silence(self):
        all_samples = set()
        for bank in cues.BANKS:
            for event in cues.CUES:
                path = cues.cue_path(event, bank)
                with wave.open(str(path), 'rb') as wav:
                    self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (48000,1,2))
                    samples = wav.readframes(wav.getnframes())
                    self.assertNotIn(samples, all_samples)
                    all_samples.add(samples)
                    v = array.array('h', samples)
                    self.assertEqual((v[0], v[-1]), (0,0))
                    self.assertLess(max(abs(x) for x in v[-144:]), 12)
                    self.assertLess(max(abs(a-b) for a,b in zip(v,v[1:])), 1800)
                    self.assertLess(max(map(abs,v)), 8600)
        self.assertEqual(len(all_samples), 18)
        player = cues.CuePlayer()
        peaks = []
        for name in cues.LEVELS:
            cfg.set('cues.level', name)
            self.assertTrue(player.play('privacy', preview=True))
            with wave.open(self.play.call_args.args[0], 'rb') as w:
                peaks.append(max(map(abs,array.array('h',w.readframes(w.getnframes())))))
        self.assertAlmostEqual(peaks[0]/peaks[1], .5, places=3)
        self.assertAlmostEqual(peaks[2]/peaks[1], 1.41, places=3)

    def test_definition_and_alert_hierarchy(self):
        # 固定采样率，用能量比例检测低频堆积和过亮的尾音，不能只比较峰值。
        for bank in cues.BANKS:
            energies = {}
            for event in cues.CUES:
                with self.subTest(bank=bank, event=event):
                    with wave.open(str(cues.cue_path(event, bank)), 'rb') as wav:
                        x = np.frombuffer(wav.readframes(wav.getnframes()), '<i2').astype(float)
                        hz = np.fft.rfftfreq(len(x), 1/wav.getframerate())
                    power = abs(np.fft.rfft(x))**2
                    power /= power.sum()
                    self.assertLess(power[hz < 450].sum(), .35)
                    self.assertLess(power[hz > 6000].sum(), .015)
                    self.assertGreater(power[(hz > 1500) & (hz < 6000)].sum(), .015)
                    energies[event] = np.sum(x*x)
            for urgent in ('need', 'privacy'):
                self.assertGreater(energies[urgent], 1.8*energies['message'])

    def test_override_does_not_change_other_events_or_mutes(self):
        cfg.set('cues.bank', 'wood')
        cfg.set('cues.tone_done', 'mist')
        cfg.set('cues.mail', False)
        self.assertEqual(cues.cue_path('done').name, 'done.wav')
        self.assertEqual(cues.cue_path('mail').name, 'wood-mail.wav')
        self.assertFalse(cues.CuePlayer().play('mail'))
        self.assertTrue(cues.CuePlayer().play('mail', preview=True))
        self.assertEqual(_preferences(cfg.data)['cues']['tone_done'], 'mist')
        cfg.set('cues.bank','unknown')
        cfg.set('cues.tone_done','invalid')
        self.assertEqual(cues.bank_for('done'),'mist')

    def test_compare_preserves_config_and_cancels_second_sound(self):
        widget = SoundEditor()
        self.addCleanup(widget.deleteLater)
        widget.begin()
        widget.show()
        widget.preview('done')
        before = copy.deepcopy(cfg.data)
        widget.compare_last()
        self.assertTrue(widget._second.isActive())
        widget.hide()
        self.assertFalse(widget._second.isActive())
        self.assertEqual(before, cfg.data)
        self.assertEqual(self.play.call_count,2)
