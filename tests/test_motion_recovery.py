"""全屏回归：最大化不等于全屏；检测提示不能覆盖用户的动效偏好。"""
import copy
import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtWidgets

from lumaisle.core.config import DEFAULTS, cfg
from lumaisle.services import system
from lumaisle.services.lyrics import Lyrics
from lumaisle.ui.anim import Motion
from lumaisle.ui.compact import CompactView


class ForegroundTests(unittest.TestCase):
    def setUp(self):
        self.windows = system.WindowService()
        self.win = Mock()
        for override in (patch.object(system, '_u32', self.win), patch.object(system, '_pid', return_value=-1),
                         patch.object(system, '_class', return_value='Demo')):
            override.start()
            self.addCleanup(override.stop)
        self.win.GetForegroundWindow.return_value = 11
        self.win.GetShellWindow.return_value = 12
        self.win.GetWindowLongPtrW.return_value = 0
        self.win.IsZoomed.return_value = False
        self.win.MonitorFromWindow.return_value = 1
        self.win.GetMonitorInfoW.side_effect = self._monitor
        self.win.GetClientRect.side_effect = self._bounds
        self.win.ClientToScreen.side_effect = self._origin
        self.xy = (-2560, 0)
        self.size = (2560, 1440)

    @staticmethod
    def _monitor(handle, info):
        bounds = system.W.RECT(-2560, 0, 0, 1440)
        info._obj.rcMonitor = info._obj.rcWork = bounds
        return True

    def _bounds(self, handle, rect):
        rect._obj.right, rect._obj.bottom = self.size
        return True

    def _origin(self, handle, point):
        point._obj.x, point._obj.y = self.xy
        return True

    def test_maximized_without_caption_even_when_taskbar_is_hidden(self):
        self.win.IsZoomed.return_value = True
        self.assertFalse(self.windows.foreground_is_fullscreen(42))
        self.win.IsZoomed.return_value = False
        self.win.GetWindowLongPtrW.return_value = system.WS_MAXIMIZE
        self.assertFalse(self.windows.foreground_is_fullscreen(42))

    def test_fullscreen_requires_client_area_on_island_monitor(self):
        self.assertTrue(self.windows.foreground_is_fullscreen(42))
        self.size = (2560, 1410)
        self.xy = (-2560, 30)
        self.assertFalse(self.windows.foreground_is_fullscreen(42))
        self.size, self.xy = (2560, 1440), (-2560, 0)
        self.win.MonitorFromWindow.side_effect = [1, 2]
        self.assertFalse(self.windows.foreground_is_fullscreen(42))

    def test_detection_error_shell_and_own_window_fail_open(self):
        self.win.GetMonitorInfoW.side_effect = OSError()
        self.assertFalse(self.windows.foreground_is_fullscreen(42))
        self.assertFalse(self.windows.foreground_is_fullscreen(11))
        self.win.GetForegroundWindow.return_value = 12
        self.assertFalse(self.windows.foreground_is_fullscreen(42))


class VisibleAnimationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for override in (patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(Motion, 'reduced', False)):
            override.start()
            self.addCleanup(override.stop)
        self.c = CompactView()
        self.c.fx.fullscreen = True

    def test_visible_island_keeps_animation_budget_and_user_preferences(self):
        fx = self.c.fx
        for key in ('pet', 'clock', 'transition', 'music', 'spectrum', 'weather', 'touch', 'alerts'):
            self.assertTrue(fx.on(key), key)
        self.assertEqual(fx.frame_ms(False), Motion.FRAME_MS)
        self.assertLessEqual(fx.frame_ms(True, pet=True), 33)
        fx.battery = True
        self.assertTrue(fx.on('pet') and fx.on('music'))
        self.assertLessEqual(fx.frame_ms(False), 33)
        self.assertFalse(fx.on('spectrum'))
        fx.options['pet'] = False
        self.assertFalse(fx.on('pet'))
        self.assertTrue(fx.on('music'))
        Motion.reduced = True
        self.assertFalse(fx.on('music'))
        self.assertFalse(fx.on('transition'))

    def test_eye_springs_and_blink_still_move(self):
        face = self.c.pet
        t = face._t
        face.blink_at = t+.4
        with patch('lumaisle.ui.compact.time.monotonic') as clock:
            samples = []
            for j in range(100):
                clock.return_value = t+.016*j
                blink = face._step(QtCore.QPointF(80 if j < 50 else -80, 0), False, 1.)
                samples.append((face.ex.x, blink))
            self.assertGreater(samples[40][0]-samples[95][0], 1.5)
            self.assertGreater(max(row[1] for row in samples), .9)

    def test_change_of_line_includes_partial_opacity_and_delayed_translation(self):
        c = self.c
        c.set_media(dict(title='Demo', has_session=True, playing=True, stamp=100., position=.95))
        c.set_lyrics(Lyrics([(0., 'A'), (1., 'B')], [(0., '甲'), (1., '乙')]))
        image = QtGui.QImage(380, 80, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        with patch('lumaisle.ui.compact.time.monotonic') as clock, patch.object(c, '_paint_pair') as draw:
            with QtGui.QPainter(image) as p:
                for t in (100., 100.06, 100.16):
                    clock.return_value = t
                    c._paint_media(p, QtCore.QRectF(image.rect()), 1.)
            _, _, idx, _, _, opacity, translation = draw.call_args.args
            self.assertEqual(idx, 1)
            self.assertTrue(0 < translation < opacity < 1)
