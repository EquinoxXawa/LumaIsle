"""展开态与捕获回归。不调整真实音量、不读取桌面、不写用户配置。"""
import copy
import os
import time
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtWidgets
from lumaisle.core.config import DEFAULTS, cfg
from lumaisle.services.audio import AudioService
from lumaisle.ui import glass
from lumaisle.ui.anim import Motion
from lumaisle.ui.island import Island, WS_EX_TOPMOST
from lumaisle.ui.pages.base import Page
from lumaisle.ui.pages.portal import Finder
from lumaisle.ui.signal_flow import Badge
from lumaisle.ui.theme import G


class Stability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for cm in (patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(cfg, 'save'),
                   patch.object(Motion, 'reduced', False), patch('winsound.PlaySound'),
                   patch('lumaisle.ui.island._ensure_privacy_chime', return_value=None)):
            self.enterContext(cm)
        self.ctx = MagicMock()
        self.ctx.stash.files = []
        self.ctx.pages = {'settings': MagicMock()}
        home = Page(self.ctx)
        home.key = 'home'
        home.strip = QtWidgets.QWidget(home)
        self.ctx.pages['home'] = home
        self.finder = Finder(self.ctx)
        self.i = i = Island([home, self.finder])
        self.addCleanup(i.deleteLater)
        self.addCleanup(i.timer.stop)
        self.addCleanup(i.nav.feedback.reset)
        self.addCleanup(i.work.timer.stop)
        self.addCleanup(i._show_timer.stop)
        self.addCleanup(i._click_hold.stop)
        i.nav.enable_flow(i)
        i.request_focus = lambda: i.locks.add('focus')
        i.release_focus = lambda: i.locks.discard('focus')
        self.ctx.island = i
        self.enterContext(patch.object(i, '_request_backdrop'))

    def test_no_window_policy_changes_during_capture(self):
        b = glass.Backdrop()
        r = QtCore.QRect(0,0,600,50)
        img = QtGui.QImage(50,4,QtGui.QImage.Format.Format_RGB32)
        img.fill(0xff258964)
        with patch.object(glass._u32, 'SetWindowDisplayAffinity') as affinity, patch.object(glass, 'grab_tiny',return_value=img) as grab:
            b.request(self.app.primaryScreen(), r, .1)
            self.assertIsNone(b._want)
            b.enable(True)
            b.request(self.app.primaryScreen(), r, .1)
            old = b._want
            for _ in range(10):b._capture(*old)
            self.assertIsNotNone(b.tiny)
            b.enable(False)
            b._capture(*old)
            self.assertIsNone(b.tiny)
            self.assertEqual(grab.call_count,10)
            affinity.assert_not_called()

    def test_returning_frame_cannot_cross_capture_change(self):
        b = glass.Backdrop()
        def late(*args):
            b.enable(False)
            img = QtGui.QImage(16,8,QtGui.QImage.Format.Format_RGB32)
            img.fill(0xff001122)
            return img
        b.enable(True)
        b.request(self.app.primaryScreen(),QtCore.QRect(0,0,200,100),.1)
        with patch.object(glass,'grab_tiny',side_effect=late):b._capture(*b._want)
        self.assertIsNone(b.tiny)

    def test_capture_visible_or_failed_exclusion_keeps_sampler_off(self):
        with patch('lumaisle.ui.island.exclude_from_capture',return_value=True):
            self.i.set_capture_visible(True)
            self.assertFalse(self.i.backdrop.enabled)
            self.i.set_capture_visible(False)
            self.assertTrue(self.i.backdrop.enabled)
        with patch('lumaisle.ui.island.exclude_from_capture',return_value=False):
            self.i.apply_capture_mode()
            self.assertFalse(self.i.backdrop.enabled)

    def test_topmost_is_not_reordered_when_intact(self):
        with patch.object(self.i,'isVisible',return_value=True), patch('lumaisle.ui.island.user32') as win:
            win.GetWindowLongPtrW.return_value=WS_EX_TOPMOST
            self.i.ensure_topmost()
            win.SetWindowPos.assert_not_called()

    def test_active_meter_stays_in_panel_and_survives_redirection(self):
        i = self.i
        i.expand('home')
        for n in range(50):i.activity(dict(type='volume',value=n/50,glyph=G.VOLUME))
        f=i.nav.feedback
        self.assertEqual(f.meter.value,.98)
        self.assertFalse(i.orbit.meter.kind)
        self.assertFalse(i.compact.activity)
        i.activity(dict(type='brightness',value=.7,glyph=G.SUN))
        self.assertEqual(f.meter.kind,'brightness')
        self.assertEqual(i._page_key,'home')
        i.activity(dict(orbit='timer',title='到期'))
        self.assertIn('timer',f.queue)
        f.until=time.monotonic()-1
        f.tick()
        self.assertEqual(f.notice[0],'timer')
        i.collapse()
        self.assertFalse(f.timer.isActive() or f.wake.isActive())

    def test_reduced_motion_and_redaction(self):
        i=self.i
        Motion.reduced=True
        i.expand('home')
        f=i.nav.feedback
        i.activity(dict(orbit='mail',title='private'))
        self.assertEqual(f.opacity,1.)
        self.assertFalse(f.timer.isActive())
        f.redact()
        self.assertIsNone(f.notice)
        cfg.set('signals.controls',False)
        i.activity(dict(type='volume',value=.8))
        self.assertFalse(f.meter.kind)

    def test_finder_leave_releases_stale_lock(self):
        i=self.i
        i.locks.add('pin')
        i.toggle('find')
        i._activate_page()
        i._click_hold.stop();i.locks.discard('click')
        self.assertEqual(i.locks,{'focus'})
        with patch('lumaisle.ui.island.user32') as u, patch.object(i,'_inside',return_value=False):
            u.GetForegroundWindow.return_value=int(i.winId())
            self.finder.composing=True
            self.finder.keyboard_until=0.
            i._poll_hover()
            self.assertIn('focus',i.locks)
            self.finder.composing=False
            i._poll_hover()
            self.assertFalse(i.locks)
            i._out_since=time.monotonic()-1
            i._poll_hover()
            self.assertFalse(i.expanded)
            self.assertNotEqual(cfg.get('island.last_tab'),'find')

    def test_finder_toggle_respects_pinned_mode(self):
        i=self.i
        cfg.set('island.expand_mode','always')
        i.expand('home');i.toggle('find');i._activate_page();i.toggle('find')
        self.assertTrue(i.expanded and i.pinned())
        self.assertEqual(i._page_key,'home')
        self.assertNotIn('focus',i.locks)

    def test_decision_is_inline_cancel_does_not_reset_clock(self):
        i=self.i;i.toggle('find');i._activate_page();i.work.countdown(300);i.work.pause()
        paused=i.work.paused
        with patch.object(QtWidgets.QMessageBox,'exec',side_effect=AssertionError('nested loop')):
            self.finder.command('timer',120)
            d=self.finder.decision
            self.assertFalse(d.isWindow())
            self.assertTrue(i.isAncestorOf(d))
            d.buttons[0].clicked.emit()
            self.assertEqual(i.work.paused,paused)
            self.finder.command('timer',120)
            self.finder.decision.buttons[1].clicked.emit()
            self.assertEqual(i.work.paused,paused+120)
            self.assertEqual(i.work.duration,420)

    def test_stale_decision_cannot_overwrite_new_timer(self):
        i=self.i;i.toggle('find');i._activate_page();i.work.countdown(60)
        self.finder.command('timer',120)
        d=self.finder.decision
        i.work.countdown(240)
        d.buttons[-1].clicked.emit()
        self.assertEqual(i.work.duration,240)
        self.finder.command('timer',360)
        i.show_page('home')
        self.assertIsNone(self.finder.decision)
        self.assertEqual(i.work.duration,240)

    def test_old_completion_action_cannot_overwrite_running_timer(self):
        self.i.work.countdown(42)
        self.i.orbit.current=Badge(G.CHECK,'到期','',('home',None),source='timer',payload=0,actions=(('休息','rest'),))
        self.i._run_action('rest')
        self.assertEqual(self.i.work.duration,42)

    def test_volume_coalesces_and_reads_back_once(self):
        service=AudioService()
        self.addCleanup(service.stop)
        service._dev_id='fake'
        service._vol=MagicMock()
        service._last=(.2,False)
        with patch.object(service,'_poll') as poll:
            for n in range(101):service.queue_volume(n/100)
            service._write.stop();service._flush_volume()
            service._vol.SetMasterVolumeLevelScalar.assert_called_once_with(1.,None)
            poll.assert_called_once()
            self.assertFalse(service._readback.isActive())
            service.queue_volume(.35);service._dev_id='switched';service._flush_volume()
            self.assertEqual(service._vol.SetMasterVolumeLevelScalar.call_count,1)
