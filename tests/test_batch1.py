# -*- coding: utf-8 -*-
"""第一批交互回归：只使用隔离配置和虚构服务，不注册全局热键。"""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtWidgets, QtTest

from lumaisle.core.config import cfg, DEFAULTS
from lumaisle.ui.island import Island, parse_hotkey
from lumaisle.ui.pages.base import Page
from lumaisle.ui.pages.messages import MessagesPage
from lumaisle.ui.pages.agents import AgentPage
from lumaisle.ui.pages.devices import DeviceBatteryPage
from lumaisle.ui.pages.lyrics_view import LyricsPage
from lumaisle.ui.pages.settings import SettingsPage

Qt = QtCore.Qt


class NoticeStub(Page):
    def set_item(self, item):
        self.data = item

    set_items = set_item

    def set_state(self, kind, item):
        self.data = item


class UiRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for override in (patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(cfg, 'save'),
                         patch('lumaisle.ui.island._ensure_privacy_chime', return_value=None),
                         patch('winsound.PlaySound')):
            override.start()
            self.addCleanup(override.stop)
        self.ctx = MagicMock()
        self.ctx.island = None
        self.ctx.pages = {}
        self.ctx.lyric_px.return_value = 13

    def make_island(self):
        for k in ('home', 'trans', 'settings', 'mail_notice', 'agent_notice', 'proxy_notice', 'privacy_notice'):
            page = NoticeStub(self.ctx)
            page.key = page.title = k
            self.ctx.pages[k] = page
        island = Island(list(self.ctx.pages.values()))
        self.ctx.island = island
        self.addCleanup(island.deleteLater)
        self.addCleanup(island.timer.stop)
        return island

    def test_interrupt_page_transition(self):
        i = self.make_island()
        i.expand()
        i.sw.snap(i.sw.target)
        i.sh.snap(i.sh.target)
        i._tick()
        i.show_page('settings')
        self.assertIsNotNone(i._page_effect)
        i.collapse()
        self.assertEqual(i._page_t, 1.0)
        self.assertIsNone(i._page_effect_target)

    def test_old_notice_cannot_close_successor_or_user_page(self):
        i = self.make_island()
        i.show_mail_notice({})
        i.show_agent_notice('need', {})
        i._close_mail_notice()
        self.assertTrue(i.expanded)
        self.assertEqual(i._page_key, 'agent_notice')
        i.nav.set_current('trans', emit=True)
        i._close_agent_notice()
        self.assertTrue(i.expanded)
        self.assertEqual(i._page_key, 'trans')
        self.assertFalse(i.locks)

    def test_privacy_not_replaced_by_proxy(self):
        i = self.make_island()
        i.expand('trans')
        i.show_privacy_notice([])
        i.show_proxy_notice(True, {})
        self.assertEqual(i._page_key, 'privacy_notice')
        i._close_privacy_notice()
        self.assertEqual(i._page_key, 'proxy_notice')
        i._close_proxy_notice()
        self.assertEqual(i._page_key, 'trans')
        self.assertTrue(i.expanded)

    def test_repeated_notifications_keep_original_return_and_bounded_timers(self):
        i = self.make_island()
        before = len(i.findChildren(QtCore.QTimer))
        for j in range(40):
            i.show_mail_notice({'id': j})
        self.assertLessEqual(len(i.findChildren(QtCore.QTimer)), before + 1)
        i._close_mail_notice()
        self.assertFalse(i.expanded)
        self.assertEqual(i._page_key, 'home')
        self.assertNotEqual(cfg.get('island.last_tab'), 'mail_notice')

    def test_empty_and_blank_message_hits_do_nothing(self):
        p = MessagesPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.resize(616, 350)
        self.ctx.notify.counts = {'mail': 3, 'qq': 1}
        for history in ([], [{'kind': 'mail', 'title': 'test'}]):
            self.ctx.notify.history = history
            p.refresh()
            p.grab()
            for x in ([52, 175, 565] if not history else [12, 565]):
                QtTest.QTest.mouseClick(p, Qt.MouseButton.LeftButton, pos=QtCore.QPoint(x, 319))
            self.ctx.notify.open.assert_not_called()
            self.ctx.notify.clear.assert_not_called()
        QtTest.QTest.mouseClick(p.open_btn, Qt.MouseButton.LeftButton)
        self.ctx.notify.open.assert_called_once_with('mail')
        QtTest.QTest.mouseClick(p.clear_btn, Qt.MouseButton.LeftButton)
        self.assertEqual(self.ctx.notify.clear.call_count, 2)

    def test_lyrics_empty_does_not_animate(self):
        p = LyricsPage(self.ctx)
        self.addCleanup(p.deleteLater)
        p.on_show()
        self.assertFalse(p._timer.isActive())

    def test_all_recordable_keys_have_valid_vk(self):
        for key in ('Delete', 'Home', 'PageDown', 'Enter', 'Space', 'F24'):
            self.assertIsNotNone(parse_hotkey('Ctrl+' + key), key)
        for spec in ('F1', 'Ctrl+F0', 'Ctrl+F25', 'Ctrl+2+A', 'Ctrl+invalid+A'):
            self.assertIsNone(parse_hotkey(spec), spec)

    def test_public_export_does_not_include_private_values(self):
        cfg.set('translate.api_key', 'private-marker')
        cfg.set('weather.api_key', 'private-marker')
        cfg.set('mail.imap', [{'user': 'private-marker', 'password_enc': 'dpapi:private-marker'}])
        cfg.set('translate.import_from', 'private-marker')
        cfg.set('island.theme', 'sky')
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'prefs.json'
            cfg.export_to(path)
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('private-marker', text)
            self.assertEqual(json.loads(text)['island']['theme'], 'sky')
            cfg.import_from(path)
            self.assertEqual(cfg.get('translate.api_key'), 'private-marker')
            self.assertEqual(len(cfg.get('mail.imap')), 1)

    def test_active_tab_can_take_over_an_interrupted_notice(self):
        i = self.make_island()
        i.show_mail_notice({})
        i.nav.reselected.emit('home')
        self.assertEqual(i._page_key, 'home')
        self.assertFalse(i._notice_timer.isActive())
        i._close_mail_notice()
        self.assertTrue(i.expanded)
        i.locks.add('focus')
        i.show_agent_notice('done', {})
        self.assertEqual(i._page_key, 'home')

    def test_manual_collapse_clears_notification_session(self):
        i = self.make_island()
        i.expand('settings')
        i.show_privacy_notice([])
        i.show_proxy_notice(True, {})
        i.collapse()
        self.assertFalse(i._notice_timer.isActive())
        self.assertFalse(i._notice_queue)
        self.assertFalse(i.locks)
        self.assertEqual(cfg.get('island.last_tab'), 'settings')

    def test_task_order_and_dynamic_height(self):
        page = AgentPage(self.ctx)
        self.addCleanup(page.deleteLater)
        page.island = MagicMock()
        page.island.stack.currentWidget.return_value = page
        self.assertEqual(page.preferred_height(), 220)
        page.set_data([{'status': 'done'}] * 11 + [{'status': 'need'}])
        self.assertEqual(page.items[0]['status'], 'need')
        self.assertEqual(len(page.rows.items), 12)
        self.assertEqual(page.preferred_height(), 430)
        page.island.page_size_changed.assert_called_once()
        page.set_data([])
        self.assertEqual(page.preferred_height(), 220)
        self.assertEqual(page.island.page_size_changed.call_count, 2)

    def test_all_batteries_are_accessible(self):
        page = DeviceBatteryPage(self.ctx)
        self.addCleanup(page.deleteLater)
        page.set_items([{'name': f'Device {n}', 'level': n} for n in range(10, 0, -1)])
        page.resize(616, page.preferred_height())
        page.show()
        self.app.processEvents()
        self.assertEqual(page.rows.count(), 10)
        self.assertTrue(page.rows.item(0).text() == 'Device 1')
        self.assertGreater(page.scroll.verticalScrollBar().maximum(), 0)
        page.hide()

    def test_settings_filter_and_values(self):
        self.ctx.pages['trans'] = Page()
        self.addCleanup(self.ctx.pages['trans'].deleteLater)
        self.ctx.pages['trans'].key = 'trans'
        page = SettingsPage(self.ctx)
        self.addCleanup(page.deleteLater)
        for index in range(7):
            page.set_tab(index)
            self.assertFalse(page.search.text())
            self.assertFalse(page._stack.isHidden())
            page.search.setText('zzz')
            self.assertTrue(page._stack.isHidden())
            self.assertFalse(page._empty.isHidden())
        self.assertFalse(page.glass_slider.show_value)
        self.assertFalse(page.lyric_slider.show_value)
        self.assertNotIn('hotfix_auto', page._togglers)

    def test_confirmation_cancels_account_and_stash_removal(self):
        from lumaisle.ui.pages.mailaccounts import MailAccountsPage
        from lumaisle.ui.pages.tools import ClipboardPage
        cfg.set('mail.imap', [{'user': 'demo@example.invalid', 'host': 'example.invalid'}])
        mail = MailAccountsPage(self.ctx)
        clips = ClipboardPage(self.ctx)
        self.addCleanup(mail.deleteLater)
        self.addCleanup(clips.deleteLater)
        with patch.object(Page, 'confirm', return_value=False) as confirm:
            mail._delete()
            for tab in range(3):
                clips._tab = tab
                clips._clear_active()
            self.assertEqual(confirm.call_count, 4)
            self.assertEqual(len(cfg.get('mail.imap')), 1)
            self.ctx.clipboard.clear.assert_not_called()
            self.ctx.stash.clear_files.assert_not_called()
            self.ctx.stash.clear_notes.assert_not_called()
        with patch.object(Page, 'confirm', return_value=True):
            mail._delete()
            self.assertFalse(cfg.get('mail.imap'))
            clips._clear_active()
            self.ctx.stash.clear_notes.assert_called_once()

    def test_watcher_is_reused_and_stops_on_hide(self):
        from lumaisle.ui.pages.info import WeatherPage
        import warnings
        page = WeatherPage(self.ctx)
        self.addCleanup(page.deleteLater)
        with warnings.catch_warnings():
            warnings.simplefilter('error', RuntimeWarning)
            for _ in range(20):
                page._start_add()
                page.on_hide()
                self.assertFalse(page._add_watch.isActive())

    def test_monitor_does_not_assume_unknown_is_zero(self):
        from lumaisle.ui.pages.insight import SystemPage
        self.assertIn('采集', SystemPage._health(None, None)[0])
        self.assertIn('采集', SystemPage._health(0, None)[0])
        self.assertIn('正常', SystemPage._health(0, 0)[0])
        self.assertIn('CPU', SystemPage._health(96, 20)[0])

    def test_dialog_keys_round_trip(self):
        from lumaisle.ui.hotkeys import chord_from_event
        for key, vk in ((Qt.Key.Key_Delete, 46), (Qt.Key.Key_PageDown, 34),
                        (Qt.Key.Key_A, 65), (Qt.Key.Key_Home, 36)):
            event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(parse_hotkey(chord_from_event(event)), (0x4002, vk))

    def test_forced_hotfix_starts_despite_old_switch_and_skipped_tag(self):
        from lumaisle.services import hotfix
        from PySide6 import QtNetwork
        cfg.set('update.auto_check', False)
        cfg.set('update.hotfix_auto', False)
        cfg.set('update.hotfix_skipped', hotfix.APP_VERSION + '.10')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with patch.multiple(hotfix, HOTFIX_DIR=root, VERSIONS_DIR=root/'versions', PENDING_DIR=root/'pending'), \
                    patch.object(hotfix.hotfix_loader, 'active_version', return_value=''):
                service = hotfix.HotfixService()
                service.source_checkout = True
                service._nam = MagicMock()
                reply = service._nam.get.return_value
                reply.attribute.return_value = 200
                reply.error.return_value = QtNetwork.QNetworkReply.NetworkError.NoError
                reply.rawHeader.return_value = b'etag'
                def release(n):
                    return {'tag_name': f'v{hotfix.APP_VERSION}.{n}', 'assets': [
                        {'name': 'demo.hotfix.zip', 'digest': 'sha256:' + '0' * 64,
                         'browser_download_url': f'https://example.invalid/{n}'}]}
                reply.readAll.return_value = json.dumps([release(5), release(10), release(9)]).encode()
                service.start()
                try:
                    self.assertTrue(service._wake_timer.isActive())
                    self.assertTrue(service._timer.isActive())
                    service.check_now()
                    service._on_release_reply()
                    self.assertEqual(service._nam.get.call_count, 2)
                    self.assertEqual(service._download_tag, hotfix.APP_VERSION + '.10')
                    self.assertFalse(service._etag)
                finally:
                    service.stop()
                self.assertFalse(service._wake_timer.isActive())
                self.assertFalse(service._timer.isActive())
