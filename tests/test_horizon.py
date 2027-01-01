"""光屿第四批验收：离线假数据，不唤起外部程序，不使用系统剪贴板。"""
import copy
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtWidgets, QtTest
from lumaisle.core.config import cfg, DEFAULTS
from lumaisle.services.lyrics import Lyrics
from lumaisle.services.mailcheck import MailCheckService
from lumaisle.ui.anim import Motion
from lumaisle.ui.pages.agents import AgentPage
from lumaisle.ui.pages.home import HomePage
from lumaisle.ui.pages.info import WeatherPage, StocksPage
from lumaisle.ui.pages.insight import SystemPage, ProxyPage
from lumaisle.ui.pages.lyrics_view import LyricsPage
from lumaisle.ui.pages.mailaccounts import MailAccountsPage
from lumaisle.ui.pages.messages import MessagesPage
from lumaisle.ui.pages.notices import MailNoticePage, AgentNoticePage
from lumaisle.ui.pages.settings import SettingsPage
from lumaisle.ui.pages.tools import ClipboardPage, TranslatePage

Qt = QtCore.Qt
Q = QtTest.QTest


class HorizonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for item in [patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(cfg, 'save'),
                     patch.object(Motion, 'reduced', True)]:
            item.start()
            self.addCleanup(item.stop)
        self.ctx = MagicMock()
        self.ctx.pages = {}
        self.ctx.lyric_px.return_value = 13
        self.ctx.notify.history = []
        self.ctx.notify.counts = {}
        self.ctx.devices.items = []
        self.ctx.perf.state = {}
        self.ctx.privacy.items = []
        self.ctx.stash.files = []
        self.ctx.stash.notes = []
        self.ctx.live.available.return_value = (False, '')
        self.ctx.learn.cards.return_value = []
        self.ctx.island = None
        cfg.data['launcher'] = []

    def make(self, cls):
        page = cls(self.ctx)
        self.addCleanup(page.deleteLater)
        self.addCleanup(page.hide)
        self.addCleanup(page.on_hide)
        page.adapt_width(313)
        page.resize(313, page.preferred_height())
        return page

    def test_home_drawer_and_seek(self):
        page = self.make(HomePage)
        page.on_show()
        start = page.preferred_height()
        Q.mouseClick(page.tune, Qt.MouseButton.LeftButton)
        self.assertGreater(page.preferred_height(), start)
        page.media.set_media(dict(title='测试', position=57, duration=60))
        Q.keyClick(page.media.prog, Qt.Key.Key_Right)
        self.ctx.media.seek.assert_called_once_with(60)
        page.on_hide()
        self.assertFalse(page._minute.isActive())

    def test_message_detail_filter_download_and_arrival(self):
        ctx = self.ctx
        ctx.notify.history = [dict(kind=k, sender=k, text='来自' + k) for k in ['qq','wechat','mail','other']]
        page = self.make(MessagesPage)
        page.on_show()
        page.feed.setCurrentRow(2)
        ctx.notify.history.insert(0, dict(kind='qq', text='新消息'))
        page.refresh()
        self.assertEqual(page.detail.toPlainText(), '来自mail')
        Q.mouseClick(page.open_btn, Qt.MouseButton.LeftButton)
        ctx.notify.open.assert_called_once_with('mail')
        for j, n in [(1,3), (2,1), (3,1), (4,0)]:
            page.tabs.set_index(j, emit=True)
            self.assertEqual(page.feed.count(), n)
        page.set_downloads([dict(name='notes.txt', path='Example', speed=1200)], [])
        self.assertEqual(page.detail.toPlainText(), 'Example')
        self.assertTrue(page.open_btn.isHidden())
        page.search.setText('not-found')
        self.assertFalse(page._rows)
        self.assertFalse(page.detail.toPlainText())
        page.search.setText('NOTES')
        self.assertEqual(page.feed.count(), 1)

    def test_clipboard_id_not_row_number_and_clear_scope(self):
        self.ctx.clipboard.items.return_value = [dict(id=7,kind='text',text='Demo',pinned=False),
                                                 dict(id=9,kind='image',pinned=True)]
        page = self.make(ClipboardPage)
        page.on_show()
        page.types.set_index(3, emit=True)
        self.assertFalse(page.clear_btn.isEnabled())
        Q.keyClick(page.feed, Qt.Key.Key_Return)
        self.ctx.clipboard.copy.assert_called_once_with(9)
        page._pin()
        self.ctx.clipboard.pin.assert_called_once_with(9, False)
        page.types.set_index(0, emit=True)
        page.search.setText('dEmo')
        self.assertEqual(page.feed.keys, [7])
        self.assertFalse(page.clear_btn.isEnabled())
        page.search.clear()
        self.assertTrue(page.clear_btn.isEnabled())

    def test_manual_position_is_absolute_until_resume_or_song_change(self):
        page = self.make(LyricsPage)
        c = self.ctx.island = MagicMock()
        c = c.compact
        c.lyrics = Lyrics([(float(i), '第%d行' % i) for i in range(35)], [])
        c.lyric_offset_ms = 0
        c.media = {'title':'演示', 'playing':True}
        c.media_pos.return_value = 8.0
        page.on_show()
        Q.keyClick(page, Qt.Key.Key_Up)
        c.media_pos.return_value = 21.0
        page.refresh()
        self.assertEqual((page._scroll, page._idx), (7,21))
        Q.keyClick(page, Qt.Key.Key_Home)
        self.assertEqual(page._scroll, 21)
        page._read(-2)
        c.media['title'] = '下一首'
        page.refresh()
        self.assertIsNone(page._manual)

    def test_weather_all_views_and_empty(self):
        page = self.make(WeatherPage)
        page.set_cities([dict(name='甲',temp=12),dict(name='乙',temp=0,hourly=[{'time':0,'temp':0}])])
        page.cities.setCurrentIndex(1)
        self.assertEqual(page.temp.text(), '0°')
        for mode in [1,2,0]:
            page.tabs.set_index(mode, emit=True)
            self.assertEqual(page.forecast.mode, mode)
            self.assertFalse(page.grab().isNull())
        page.set_cities([])
        self.assertFalse(page.manage.isEnabled())

    def test_stale_stock_results_do_not_open_popup(self):
        page = self.make(StocksPage)
        page.on_show()
        page._start_add()
        page.add_edit.setText('示例')
        page._do_search()
        callback = self.ctx.stocks.search.call_args.args[1]
        page.on_hide()
        with patch.object(page, '_results') as render:
            callback([])
            render.assert_not_called()

    def test_cross_category_search(self):
        page = self.make(SettingsPage)
        page.search.setText('开机自启')
        self.assertEqual(page._tab, page.tab_index('高级'))
        page.search.setText('主题')
        self.assertEqual(page._tab, page.tab_index('外观'))
        self.assertFalse(page._stack.isHidden())

    def test_same_user_two_servers_keep_independent_status(self):
        user = 'tester@example.invalid'
        accounts = [dict(host=h, user=user, name=h, port=993) for h in ['a.invalid','b.invalid']]
        cfg.set('mail.imap', accounts)
        page = self.make(MailAccountsPage)
        service = MailCheckService()
        service.checked.connect(page._on_checked)
        with patch('lumaisle.services.mailcheck.thunderbird_running',return_value=False):
            service._done([(user,'a.invalid',{3,4},{},''),(user,'b.invalid',{3},{},'')])
        self.assertEqual(len(service._known), 2)
        self.assertIn('未读 2',page.b_pick.itemText(1))
        self.assertIn('未读 1',page.b_pick.itemText(2))
        page.b_pick.setCurrentIndex(2)
        page.b_pick.activated.emit(2)
        self.assertEqual(page.e_host.text(), 'b.invalid')
        self.assertFalse(page.e_pass.text())
        page.b_pick.setCurrentIndex(0)
        page.b_pick.activated.emit(0)
        self.assertFalse(page.b_del.isEnabled())
        self.assertFalse(page.e_user.text())

    def test_tasks_and_monitor(self):
        page = self.make(AgentPage)
        page.set_data([dict(status='done',title='A'),dict(status='need',title='B',task='确认')])
        page.tabs.set_index(1,emit=True)
        self.assertEqual(page.rows.count(),1)
        self.assertIn('确认',page.detail.toPlainText())
        monitor = self.make(SystemPage)
        monitor.on_show()
        monitor.set_data({'cpu':0, 'mem_pct':45, 'history':{'cpu':[0,2,0]}})
        self.assertEqual(monitor.graph.values,[0,2,0])
        monitor.tabs.set_index(1,emit=True)
        self.assertEqual(monitor.value.text(),'—')
        monitor.sections.set_index(2,emit=True)
        self.assertTrue(monitor.list.isHidden())

    def test_network_controls_only_when_available(self):
        page = self.make(ProxyPage)
        page.active = True
        page.set_clash({'ok':True,'mode':'rule','node':'Test'})
        self.assertFalse(page.controls.isHidden())
        page.mode.set_index(1,emit=True)
        self.ctx.clash.set_mode.assert_called_once_with('global')
        page.set_clash({'ok':False})
        self.assertTrue(page.controls.isHidden())

    def test_translation_reflow_and_failed_result(self):
        page = self.make(TranslatePage)
        self.addCleanup(page.popup.deleteLater)
        for width in [616,313,328,616]:
            page.adapt_width(width)
            self.assertLessEqual(page.minimumSizeHint().width(),width)
        page.start('演示',5)
        page._done(4,'过期')
        self.assertFalse(page.copy.isEnabled())
        page._fail(5,'离线')
        self.assertFalse(page.copy.isEnabled())
        page.start('示例',6)
        page._done(6,'<b>原样文本</b>')
        self.assertEqual(page.out.textFormat(),Qt.TextFormat.PlainText)
        self.assertTrue(page.copy.isEnabled())

    def test_unknown_webmail_does_not_open_unrelated_provider(self):
        self.assertFalse(MailNoticePage.webmail_url('user@example.invalid'))
        page = self.make(AgentNoticePage)
        page.island = MagicMock()
        page.island.nav.keys.return_value = ['agents']
        page.set_state('need',{'title':'测试'})
        page.on_show()
        Q.mouseClick(page.action,Qt.MouseButton.LeftButton)
        page.island.follow.assert_called_once_with('agents', (None, ('测试', None)))
