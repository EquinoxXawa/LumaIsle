"""转场、惯性接管与输入边界回归；不调用 Windows 全局快捷键或后台采样。"""
import os
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from lumaisle.core.config import cfg
from lumaisle.ui.anim import Motion, Spring, WheelSteps
from lumaisle.ui.island import Island, _edge_anchor
from lumaisle.ui.nav import NavBar
from lumaisle.ui.pages.base import Page
from lumaisle.ui.widgets import PillButton, Segmented, Slider, Tile

Qt = QtCore.Qt
Point = QtCore.QPoint


class MotionTests(unittest.TestCase):
    def test_partition_independent_at_low_frame_rates(self):
        for ratio in (0.72, 1, 1.2):
            a = Spring(34, 400, ratio)
            b = Spring(34, 400, ratio)
            for spring in (a, b):
                spring.to(646)
            for _ in range(12):
                a.step(1 / 60)
            for _ in range(2):
                b.step(0.1)
            self.assertAlmostEqual(a.x, b.x, places=6)
            self.assertAlmostEqual(a.v, b.v, places=6)

    def test_retarget_without_position_jump_or_overshoot(self):
        s = Spring(216)
        s.glide(646, Motion.RESIZE)
        s.step(0.06)
        mid = s.x
        self.assertTrue(216 < mid < 646)
        s.glide(216, Motion.RESIZE)
        self.assertEqual(s.x, mid)
        s.step(0.02)
        self.assertTrue(216 < s.x < mid)
        s.glide(s.x - 2, Motion.RESIZE)
        s.step(0.12)
        self.assertGreaterEqual(s.x, s.target)
        s.step(1.2)
        self.assertEqual((s.x, s.v), (s.target, 0))

    def test_trackpad_axis_threshold_reversal_and_expiry(self):
        w = WheelSteps()
        with patch('lumaisle.ui.anim.time.monotonic', return_value=10.0) as clock:
            for dx, dy in [(120, 0), (60, 30), (0, 1), (0, -10), (0, -100)]:
                self.assertEqual(w.feed(dx, dy), 0)
            self.assertEqual(w.feed(0, -10), -1)
            self.assertEqual(w.feed(0, -48, pixels=True), 0)
            clock.return_value += 0.1
            self.assertEqual(w.feed(0, 30, pixels=True), 0)
            clock.return_value += 0.3
            self.assertEqual(w.feed(0, 18, pixels=True), 0)
            self.assertEqual(w.feed(0, 30, pixels=True), 1)
            self.assertEqual(w.feed(0, -120), -1)

    def test_edge_anchor_in_logical_coordinates(self):
        rect = QtCore.QRectF(100, 200, 640, 300)
        for edge, expected in [('top', (420, 200)), ('bottom', (420, 500)),
                               ('left', (100, 350)), ('right', (740, 350))]:
            self.assertEqual(_edge_anchor(edge, rect).toTuple(), expected)


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for override in (patch.dict(cfg.data, island={'expand_mode': 'hover'}), patch.object(cfg, 'save')):
            override.start()
            self.addCleanup(override.stop)

    def panel(self):
        pages = []
        for key, h in [('home', 150), ('settings', 580), ('msg', 350)]:
            pg = Page()
            pg.key = pg.title = key
            pg.height = h
            pages.append(pg)
        i = Island(pages)
        self.addCleanup(i.deleteLater)
        self.addCleanup(i.timer.stop)
        return i

    @staticmethod
    def advance(i, seconds):
        i._last = time.perf_counter() - seconds
        i._tick()

    def test_both_directions_and_dynamic_height_share_one_live_layer(self):
        i = self.panel()
        i.expand()
        self.advance(i, 1.0)
        self.assertEqual(i.sh.x, 216)
        i.show_page('settings')
        self.assertEqual((i.sh.x, i.sh.target), (216, 646))
        self.advance(i, 0.07)
        middle = i.sh.x
        self.assertTrue(216 < middle < 646)
        layer = i.content.graphicsEffect()
        self.assertIsNotNone(layer)
        i.show_page('home')
        self.assertEqual(i.sh.x, middle)
        self.assertIs(layer, i.content.graphicsEffect())
        self.advance(i, 0.025)
        self.assertLess(i.sh.x, middle)
        current = i.sh.x
        i.stack.currentWidget().set_height(430)
        self.assertEqual((i.sh.x, i.sh.target), (current, 496))
        self.advance(i, 1.0)
        self.assertFalse(i.is_animating())
        self.assertFalse(i.timer.isActive())
        self.assertIsNone(i.content.graphicsEffect())

    def test_reverse_mid_open_then_reopen_and_change_tab(self):
        i = self.panel()
        i.expand('settings')
        self.advance(i, 0.09)
        original = i.sh.x
        i.collapse()
        self.assertEqual(i.sh.x, original)
        self.assertTrue(i.content.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.advance(i, 0.04)
        self.assertLess(i.sh.x, original)
        i.expand('msg')
        i.show_page('settings')
        self.advance(i, 0.9)
        self.assertEqual((i.nav.current(), i.stack.currentWidget().key), ('settings', 'settings'))
        self.assertFalse(i.content.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertEqual(i._page_t, 1)
        self.assertFalse(i.is_animating())

    def test_drag_interrupt_releases_effect_and_locks(self):
        i = self.panel()
        i.expand()
        i.show_page('settings')
        start = i.body.center().toPoint() + i._win_origin
        with patch.object(QtWidgets.QApplication, 'setOverrideCursor'):
            i.begin_drag(start)
        self.assertEqual(i.mode, 'drag')
        self.assertFalse(i.expanded)
        self.assertIsNone(i.content.graphicsEffect())
        self.assertFalse(i._show_timer.isActive())
        self.assertEqual(i._page_t, 1)
        self.assertTrue(i.content.isHidden())

    def test_click_is_immediate_and_never_mode_stays_closed(self):
        i = self.panel()
        pos = i.body.center().toPoint()
        QtTest.QTest.mouseClick(i, Qt.MouseButton.LeftButton, pos=pos)
        self.assertTrue(i.expanded)
        self.assertIn('click', i.locks)
        i.collapse()
        self.assertNotIn('click', i.locks)
        cfg.set('island.expand_mode', 'never')
        QtTest.QTest.mouseClick(i, Qt.MouseButton.LeftButton, pos=pos)
        self.assertFalse(i.expanded)

    def test_nav_slots_and_hit_rects_stay_fixed_during_motion(self):
        n = NavBar([(str(k), '', str(k)) for k in range(14)])
        self.addCleanup(n.deleteLater)
        n.resize(616, 36)
        n.show()
        before = n._rects()
        n.set_current('13')
        n.indicator.step(0.05)
        center = sum(n._indicator_span(before)) / 2
        self.assertTrue(before[0].center().x() < center < before[-1].center().x())
        self.assertEqual(before, n._rects())
        n.set_current('3')
        self.assertEqual(n._hit(before[3].center()), 3)
        n.hide()
        self.assertEqual(n.indicator.x, 3)
        self.assertFalse(n._t.isActive())

    def test_subthreshold_scroll_cannot_cycle_either_surface(self):
        i = self.panel()
        steps = []
        i.wheel_compact.connect(steps.append)
        def wheel(w, x, y):
            p = QtCore.QPointF(16, 18)
            event = QtGui.QWheelEvent(p, p, Point(), Point(x, y), Qt.MouseButton.NoButton,
                                      Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
            self.app.sendEvent(w, event)
        for w in (i, i.nav):
            wheel(w, 120, 0)
            wheel(w, 0, -1)
        self.assertEqual((steps, i.nav.current()), ([], 'home'))
        wheel(i, 0, 120)
        wheel(i.nav, 0, -120)
        self.assertEqual((steps, i.nav.current()), ([1], 'settings'))

    def test_hidden_controls_stop_and_keep_final_state(self):
        button = PillButton('开')
        tile = Tile('x', '测试')
        slider = Slider('x')
        seg = Segmented(['A', 'B', 'C'])
        for w in (button, tile, slider, seg):
            self.addCleanup(w.deleteLater)
            w.show()
        button.set_primary(True)
        tile.set_state(True)
        slider.set_value(0.75)
        seg.set_index(2)
        for w in (button, tile, slider, seg):
            w.hide()
            self.assertFalse(any(t.isActive() for t in w.findChildren(QtCore.QTimer)))
        self.assertEqual((button._accent.x, tile.on_spring.x, slider.shown.x, seg.pos_.x), (1, 1, 0.75, 2))
