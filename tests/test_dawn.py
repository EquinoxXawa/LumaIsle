"""初见光屿：不接触真实桌面、权限或用户配置。"""

import copy
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
from lumaisle.core.config import DEFAULTS, cfg
from lumaisle.core.voyage import HOME
from lumaisle.ui.anim import Motion
from lumaisle.ui.island import Island
from lumaisle.ui.pages.base import Page
from lumaisle.ui.pages.onboarding import Welcome
from lumaisle.ui.theme import theme


class Dawn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for cm in (
            patch.object(cfg, "data", copy.deepcopy(DEFAULTS)),
            patch.object(cfg, "save"),
            patch.object(Motion, "reduced", False),
            patch("lumaisle.ui.signal_flow.meeting", False),
            patch("lumaisle.ui.island._ensure_privacy_chime"),
            patch("winsound.PlaySound"),
            patch.object(Island, "_request_backdrop"),
            patch.object(theme, "set_mode"),
        ):
            self.enterContext(cm)
        self.ctx = MagicMock()
        self.ctx.stash.files = []
        home = Page(self.ctx)
        home.key = "home"
        home.reflow = MagicMock()
        self.page = Welcome(self.ctx)
        self.ctx.pages = {"home": home, "studio": MagicMock(), "welcome": self.page}
        self.i = i = Island([home, self.page])
        self.ctx.island = i
        self.presence = i.presence
        i.nav.enable_flow(i)
        i.release_focus = lambda: i.locks.discard("focus")
        self.addCleanup(i.deleteLater)
        for obj in (
            i.timer,
            i.work.timer,
            i._show_timer,
            i._click_hold,
            self.page.clock,
            self.presence.animation,
            self.presence.replay_timer,
        ):
            self.addCleanup(obj.stop)
        self.addCleanup(i.nav.feedback.reset)
        cfg.save.reset_mock()

    def open(self):
        self.i.expand("welcome")
        self.i._show_timer.stop()
        self.i._activate_page()
        self.assertIn("welcome", self.i.locks)
        self.assertTrue(self.i.nav.isHidden())
        self.assertIs(self.page.pet.face, self.i.compact.pet)

    def test_back_skip_and_reenter(self):
        self.open()
        p = self.page
        before = copy.deepcopy(cfg.data)
        p.next.click()
        p.cards[2].click()
        p.next.click()
        p.cards[1].click()
        p.next.click()
        p.cards[0].click()
        p.previous.click()
        self.assertTrue(p.cards[1].isChecked())
        p.previous.click()
        self.assertTrue(p.cards[2].isChecked())
        p.skip.click()
        self.assertEqual(cfg.data, before)
        cfg.save.assert_not_called()
        theme.set_mode.assert_not_called()
        self.assertNotIn("welcome", self.i.locks)
        self.assertFalse(self.i.nav.isHidden())
        self.assertFalse(p.clock.isActive())
        self.open()
        self.assertEqual(p.step, 0)
        self.assertFalse(any(p.access.values()))
        self.assertEqual(p.layout_choice, "companion")

    def test_commit_only_explicit_changes(self):
        self.open()
        p = self.page
        p.next.click()
        p.cards[2].click()
        p.next.click()
        p.cards[2].click()
        p.next.click()
        p.cards[2].click()
        p.next.click()
        cfg.save.assert_not_called()
        self.ctx.refresh_modules.assert_not_called()
        self.assertFalse(any(cfg.get("access").values()))
        self.assertEqual(cfg.get("island.theme"), "auto")
        p.next.click()
        p.next.click()
        cfg.save.assert_called_once()
        theme.set_mode.assert_called_once_with("dusk")
        self.assertEqual(cfg.get("hub.order"), list(HOME["music"]))
        self.assertEqual(cfg.get("hub.large"), ["player"])
        self.assertEqual([k for k, v in cfg.get("access").items() if v], ["agents"])
        self.ctx.refresh_modules.assert_called_once()
        self.assertEqual(self.i._page_key, "home")

    def test_unchanged_custom_layout_and_permissions_survive(self):
        cfg.set("hub.order", ["launcher", "hero"], False)
        cfg.set("access.downloads", True, False)
        self.open()
        p = self.page
        before = copy.deepcopy(cfg.data)
        for _ in range(4):
            p.next.click()
        for j, kind in enumerate(("timer", "copy", "weather")):
            p.cards[j].click()
            self.assertEqual(p.preview[0], kind)
        self.assertFalse(self.i.work.deadline)
        p.next.click()
        self.assertEqual(cfg.data, before)
        cfg.save.assert_not_called()
        self.ctx.refresh_modules.assert_not_called()

    def test_keyboard_and_escape(self):
        self.open()
        p = self.page
        QtTest.QTest.keyClick(p.next, QtCore.Qt.Key.Key_Return)
        self.assertEqual(p.step, 1)
        QtTest.QTest.keyClick(p.cards[1], QtCore.Qt.Key.Key_Space)
        self.assertEqual(p.layout_choice, "work")
        QtTest.QTest.keyClick(p, QtCore.Qt.Key.Key_Escape)
        self.assertEqual(self.i._page_key, "home")
        cfg.save.assert_not_called()

    def test_interrupted_intro_never_reopens_over_user(self):
        pr = self.presence
        pr.begin()
        pr.guide_after_intro()
        self.assertTrue(pr.active)
        self.i.expand("home")
        self.assertFalse(pr.active)
        self.assertFalse(pr.guide_pending)
        pr._open_guide()
        self.assertEqual(self.i._page_key, "home")

    def test_reduced_motion_still_offers_guide(self):
        Motion.reduced = True
        pr = self.presence
        pr.begin()
        self.assertFalse(pr.active)
        pr.guide_after_intro()
        pr._open_guide()
        self.assertEqual(self.i._page_key, "welcome")
        self.i._show_timer.stop()
        self.i._activate_page()
        self.assertFalse(self.page.clock.isActive())
        self.page.next.click()
        self.assertTrue(self.page.transition.isHidden())
        self.i._leave_panel(animate=False)
        self.assertNotIn("welcome", self.i.locks)
        self.assertNotEqual(cfg.get("island.last_tab"), "welcome")
        self.assertEqual(self.i._page_key, "home")

    def test_intro_delivers_guide_and_is_interruptible_on_exit(self):
        pr = self.presence
        pr.begin()
        pr.guide_after_intro()
        pr.animation.setCurrentTime(pr.animation.duration())
        self.assertEqual(self.i._page_key, "welcome")
        self.assertTrue(pr.handoff)
        self.i._leave_panel(animate=False)
        self.assertFalse(pr.handoff)
        with patch.object(QtWidgets.QApplication, "quit") as quit_app:
            pr.begin(True)
            pr.interrupt(True)
            quit_app.assert_called_once()

    def test_privacy_wins_over_animation(self):
        pr = self.presence
        pr.begin()
        pr.guide_after_intro()
        self.i.compact.privacy = [{"kind": "screen"}]
        im = QtGui.QImage(300, 60, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        with QtGui.QPainter(im) as painter:
            self.assertFalse(pr.paint(painter))
            self.assertEqual(pr.reveal(painter), 1.0)
        pr.animation.setCurrentTime(pr.animation.duration())
        self.assertFalse(self.i.expanded)

    def test_small_and_large_targets(self):
        self.open()
        p = self.page
        for w in (300, 313, 440, 479, 480, 616):
            p.adapt_width(w)
            p.resize(w, p.height)
            for j in range(5):
                p.step = j
                p.refresh()
                targets = [b for b in [p.next, p.skip, p.previous, *p.cards] if not b.isHidden()]
                for k, b in enumerate(targets):
                    self.assertTrue(p.rect().contains(b.geometry()), (w, j, b.geometry()))
                    self.assertTrue(b.accessibleName() or b.text())
                    for other in targets[:k]:
                        self.assertFalse(b.geometry().intersects(other.geometry()))
                self.assertFalse(p.grab().isNull())

    def test_notice_returns_to_same_step_without_committing(self):
        self.open()
        p = self.page
        i = self.i
        p.next.click()
        p.cards[1].click()
        p.next.click()
        p.cards[3].click()
        notice = Page(self.ctx)
        notice.key = "privacy_notice"
        notice.island = i
        i.page_by_key[notice.key] = notice
        i.stack.addWidget(notice)
        i._notice_return = ("welcome", True)
        i._notice_key = notice.key
        i.show_page(notice.key)
        self.assertNotIn("welcome", i.locks)
        i._finish_notice()
        i._show_timer.stop()
        i._activate_page()
        self.assertEqual((p.step, p.layout_choice, p.look), (2, "work", "tide"))
        self.assertIn("welcome", i.locks)
        cfg.save.assert_not_called()

    def test_disabled_intro_and_pinned_replay_do_not_change_preferences(self):
        cfg.set("public.intro", False, False)
        self.presence.begin()
        self.assertFalse(self.presence.active)
        cfg.set("public.intro", True, False)
        cfg.set("island.expand_mode", "always", False)
        self.i.expand("home")
        self.presence.replay()
        self.assertEqual(self.i._page_key, "welcome")
        self.assertTrue(self.i.pinned())
        self.assertFalse(self.presence.replay_timer.isActive())
        cfg.save.assert_not_called()
