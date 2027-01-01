"""星伴交互和下载事件回归；只使用临时目录、虚构消息及离屏窗口。"""
import copy
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from lumaisle.core.config import cfg, DEFAULTS, _preferences
from lumaisle.services.download_events import changes
from lumaisle.services.downloads import DownloadService
from lumaisle.ui.anim import Motion
from lumaisle.ui.island import Island
from lumaisle.ui.pages.base import Page
from lumaisle.ui.pages.messages import MessagesPage
from lumaisle.ui.pages.notices import AgentNoticePage, MailNoticePage, PrivacyNoticePage
from lumaisle.ui.workfeed import WorkFeed


def events(*rows):
    result = bytearray()
    for j, (action, name) in enumerate(rows):
        name = name.encode('utf-16-le')
        n = (len(name)+15) & ~3
        result.extend(struct.pack('<III', n if j+1 < len(rows) else 0, action, len(name)))
        result.extend(name.ljust(n-12, b'\0'))
    return list(changes(result, 'D:\\'))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for op in (patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(cfg, 'save'),
                   patch.object(Motion, 'reduced', True), patch('winsound.PlaySound')):
            op.start()
            self.addCleanup(op.stop)


class DownloadTests(Base):
    def test_rename_pairs_and_non_download_noise(self):
        self.assertEqual(events((1, 'new.tmp'), (4, 'another.txt'), (5, 'new.txt')), [])
        rows = events((1, '资料\\新文件.CRDOWNLOAD'), (4, '资料\\新文件.CRDOWNLOAD'), (5, '资料\\新文件.zip'))
        self.assertEqual(rows, [('add', r'D:\资料\新文件.CRDOWNLOAD', None),
                                ('finish', r'D:\资料\新文件.CRDOWNLOAD', r'D:\资料\新文件.zip')])
        self.assertFalse(events((4, 'cancel.part'), (1, 'log'), (5, 'unrelated')))
        self.assertEqual(events((2, 'cancel.part'))[0][0], 'drop')
        self.assertEqual([a for a, *_ in events((4, 'unknown.crdownload'), (5, 'new.crdownload'))], ['drop', 'add'])
        self.assertEqual(list(changes(b'\x01'*20, 'D:\\')), [])

    def test_cancel_overwrite_and_same_names_on_different_drives(self):
        d = DownloadService()
        done = []
        d.finished.connect(done.append)
        a, b = r'C:\default\same.zip', r'D:\other\same.zip'
        d._apply([('same.zip', a, 1, 1)], 0)
        for path in (a, b):
            d._events.append(('add', path+'.part', None))
            d._events.append(('finish', path+'.part', path))
        d._events.extend([('add', b+'.cancel.part', None), ('drop', b+'.cancel.part', None)])
        d._drain(1)
        self.assertFalse(d._paths)
        for now, size in [(1, 10), (2, 20), (3, 20), (4, 20), (6, 20)]:
            d._apply([('same.zip', path, size, 1) for path in (a, b)], now)
        self.assertEqual([r['path'] for r in done], [a, b])
        self.assertFalse(d._final)

    def test_custom_folder_seed_then_plain_download(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder/'old').write_bytes(b'old')
            d = DownloadService()
            d.dir = folder/'missing'
            cfg.set('downloads.folders', [str(folder)])
            cfg.set('downloads.auto', False)
            self.assertNotIn('downloads', _preferences(cfg.data))
            def sync(fn, *args, on_done, **kwargs):
                on_done(fn(*args))
            with patch('lumaisle.services.downloads.run_bg', side_effect=sync), \
                    patch('lumaisle.services.downloads.time.monotonic', return_value=10.) as tick:
                d.start()
                self.addCleanup(d.stop)
                self.assertFalse(d._watches)
                self.assertFalse(d.history)
                f = folder/'NewFile.dat'
                f.write_bytes(b'x')
                (folder/'office.tmp').write_bytes(b'x')
                tick.return_value = 11.
                d._scan()
                self.assertFalse(d.active)
                tick.return_value = 14.
                d._scan()
                tick.return_value = 18.
                d._scan()
                self.assertEqual([r['path'] for r in d.history], [str(f)])

    def test_missing_rename_target_does_not_finish(self):
        d = DownloadService()
        d.dir = Path('missing-folder')
        d._check_drives = float('inf')
        d._events.append(('finish', 'cancel.part', 'cancel.zip'))
        with patch('lumaisle.services.downloads.run_bg', side_effect=lambda fn,*args,on_done,**kw: on_done(({}, {}))), \
                patch('lumaisle.services.downloads.time.monotonic', return_value=10.) as tick:
            d._scan()
            tick.return_value = 27.
            d._scan()
            self.assertFalse(d._final)
            self.assertFalse(d.history)


class OrbitTests(Base):
    def setUp(self):
        super().setUp()
        cfg.set('orbit.mode', 'orbit')  # 原版星伴模式仍独立回归
        ctx = MagicMock()
        ctx.notify.history, ctx.notify.counts = [], {}
        pages = [Page(ctx), MessagesPage(ctx), AgentNoticePage(ctx), PrivacyNoticePage(ctx), MailNoticePage(ctx)]
        pages[0].key = 'home'
        with patch('lumaisle.ui.island._ensure_privacy_chime'):
            i = self.i = Island(pages)
        self.addCleanup(i.deleteLater)
        self.addCleanup(i.timer.stop)
        self.addCleanup(i._show_timer.stop)
        i.isVisible = lambda: True
        i.cues.play = MagicMock()
        i._avail = lambda: QtCore.QRectF(0, 0, 900, 680)
        i._win_origin = QtCore.QPoint(0, 0)
        i.body = QtCore.QRectF(280, 2, 340, 48)
        i.compact.set_view('music')
        i.compact.set_media(dict(title='Sample', has_session=True, playing=True))
        self.orbit = i.orbit
        self.file = dict(path=r'D:\work\sample.zip.part', name='sample.zip', size=128, speed=1024)
        i.work.downloads([self.file], [])

    def test_download_click_hover_and_lyrics(self):
        i, o = self.i, self.orbit
        self.i.page_by_key['msg'].set_downloads([self.file], [])
        o.layout(i, .5)
        rect = o.tasks.rect
        self.assertFalse(rect.intersects(i.body))
        self.assertEqual(i._compact_link(rect.center()), ('msg', ('download', self.file['path'])))
        o.layout(i, .5, rect.center())
        self.assertGreater(o.tasks.rect.width(), rect.width())
        self.assertFalse(i.compact.jobs)
        self.assertEqual(i.compact.mode(), 'media')
        QtTest.QTest.mouseClick(i, QtCore.Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
        self.assertEqual(i._page_key, 'msg')
        self.assertEqual(i.page_by_key['msg'].detail.toPlainText(), self.file['path'])
        self.assertFalse(i.page_by_key['msg'].open_btn.isHidden())

    def test_notice_card_can_be_reopened_without_replaying_sound(self):
        i, o = self.i, self.orbit
        i.show_agent_notice('done', {'title':'Sample', 'result':'Test result'})
        o.layout(i, .5)
        self.assertFalse(i.expanded)
        self.assertEqual(i.compact.mode(), 'media')
        self.assertFalse(o.tasks.rect.intersects(o.notice.rect))
        QtTest.QTest.mouseClick(i, QtCore.Qt.MouseButton.LeftButton, pos=o.notice.rect.center().toPoint())
        self.assertEqual(i._notice_key, 'agent_notice')
        self.assertEqual(i.cues.play.call_count, 1)

    def test_privacy_quiet_and_passthrough(self):
        i, o = self.i, self.orbit
        i.compact.set_privacy([{'kind':'mic'}])
        i.show_mail_notice({'subject':'Test'})
        o.layout(i, .5)
        self.assertTrue(o.current)
        self.assertTrue(o.privacy.rect.right() < i.body.left())
        self.assertEqual(i._compact_link(o.privacy.rect.center()), ('@privacy', None))
        i.set_quiet(True)
        o.layout(i, .5)
        self.assertFalse(o.current)
        self.assertTrue(o.tasks.rect.isEmpty())
        self.assertFalse(o.privacy.rect.isEmpty())
        cfg.set('island.passthrough', True)
        o.layout(i, .5, o.privacy.rect.center())
        self.assertFalse(o.privacy.hover)

    def test_completed_download_transition_and_single(self):
        i, o = self.i, self.orbit
        o.layout(i, .5)
        i.work.downloads([], [])
        i.activity(dict(title='下载完成', target='msg', item=('download', 'final'), cue='download', passive=True))
        o.layout(i, .5)
        self.assertEqual(o.hit(o.notice.rect.center()), ('msg', ('download', 'final')))
        self.assertFalse(i.compact.activity)
        cfg.set('orbit.mode', 'single')
        o.layout(i, .1)
        self.assertTrue(o.bounds().isEmpty())
        self.assertFalse(o.queue)

    def test_fast_reversal_and_no_phantom_hit(self):
        i, o = self.i, self.orbit
        Motion.reduced = False
        image = QtGui.QImage(900, 160, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        for j in range(50):
            i.work.downloads([self.file] if j % 10 < 6 else [], [])
            o.layout(i, .016)
            with QtGui.QPainter(image) as painter:
                o.paint(painter, i)
        i.work.downloads([], [])
        o.layout(i, .5)
        self.assertTrue(o.bounds().isEmpty())
        self.assertIsNone(o.hit(QtCore.QPointF(652, 20)))

    def test_edge_fallback_and_multi_task_route(self):
        i, o = self.i, self.orbit
        i.body.moveRight(895)
        i.work.translation(1, 16)
        i.work.set_pages(['msg', 'home', 'trans'])
        o.layout(i, .5)
        self.assertLess(o.tasks.rect.right(), i.body.left())
        self.assertEqual(o.hit(o.tasks.rect.center()), ('home', 'tasks'))
        cfg.set('orbit.mode', 'dual')
        i.show_mail_notice({'subject':'Test'})
        o.layout(i, .5)
        self.assertTrue(o.tasks.rect.isEmpty())
        self.assertFalse(o.notice.rect.isEmpty())

    def test_timer_pause_and_cancel(self):
        feed = WorkFeed()
        feed.set_pages(['home'])
        ended = []
        feed.elapsed.connect(lambda: ended.append(True))
        with patch('lumaisle.ui.workfeed.time.monotonic', return_value=10.) as tick:
            feed.countdown(60)
            tick.return_value = 12.
            feed.pause()
            tick.return_value = 150.
            feed.pause()
            self.assertEqual(feed.jobs[0].chip, '00:58')
            feed.countdown(0)
            self.assertFalse(ended or feed.jobs)
            feed.countdown(5)
            tick.return_value = 160.
            feed._count()
            feed._count()
            self.assertEqual(ended, [True])
