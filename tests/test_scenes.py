"""第五批场景切换、隐私优先与异步任务生命周期。全部使用本机虚构数据。"""
import copy
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from lumaisle.core.config import cfg, DEFAULTS
from lumaisle.services.downloads import DownloadService
from lumaisle.services.lyrics import Lyrics
from lumaisle.services.notify import NotifyService
from lumaisle.ui.anim import Motion
from lumaisle.ui.compact import PetFace
from lumaisle.ui.island import Island
from lumaisle.ui.pages.agents import AgentPage
from lumaisle.ui.pages.home import HomePage
from lumaisle.ui.pages.lyrics_view import LyricsPage
from lumaisle.ui.pages.messages import MessagesPage
from lumaisle.ui.pages.notices import AgentNoticePage, PrivacyNoticePage
from lumaisle.ui.pages.tools import TranslatePage
from lumaisle.ui.workfeed import WorkFeed, task_key

Qt = QtCore.Qt
Q = QtTest.QTest


class SceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for ctx in (patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)), patch.object(cfg, 'save'),
                    patch.object(Motion, 'reduced', True), patch('winsound.PlaySound'),
                    patch('lumaisle.ui.island._ensure_privacy_chime', return_value=None)):
            ctx.start()
            self.addCleanup(ctx.stop)
        cfg.data['launcher'] = []
        cfg.set('island.expand_mode', 'hover')
        self.ctx = MagicMock()
        self.ctx.island = None
        self.ctx.notify.history = []
        self.ctx.notify.counts = {}
        self.ctx.live.available.return_value = (False, '')
        self.ctx.learn.cards.return_value = []

    def panel(self):
        pages = [cls(self.ctx) for cls in (HomePage, MessagesPage, AgentPage, LyricsPage, TranslatePage,
                                            PrivacyNoticePage, AgentNoticePage)]
        self.ctx.pages = {p.key: p for p in pages}
        i = Island(pages)
        self.ctx.island = i
        self.addCleanup(self.ctx.pages['trans'].popup.deleteLater)
        self.addCleanup(i.deleteLater)
        self.addCleanup(i.timer.stop)
        self.addCleanup(i._show_timer.stop)
        self.addCleanup(i.collapse)
        i.work.changed.connect(pages[0].update_work)
        self.ctx.pages['trans'].progress.connect(i.work.translation)
        return i

    def test_task_routes_stable_after_filter_and_reordering(self):
        i = self.panel()
        a = self.ctx.pages['agents']
        jobs = [dict(sid=str(j), title='同名', status='working', provider='Demo') for j in range(5)]
        a.set_data(jobs)
        a.tabs.set_index(1, emit=True)
        i.work.agents(jobs)
        link = i.work.jobs[2].route
        a.set_data(jobs[::-1])
        i.expand('msg')
        i.follow('home','tasks')
        i.follow(*link)
        self.assertEqual(a.rows.keys[a.rows.currentRow()], task_key(jobs[2]))
        self.assertEqual(a.tabs.index, 0)
        i.go_back()
        self.assertEqual(i._page_key, 'home')
        self.assertFalse(i.page_by_key['home'].jobs.isHidden())
        i.go_back()
        self.assertEqual(i._page_key, 'msg')
        self.assertTrue(i.back_button.isHidden())
        i.follow('agents', task_key(jobs[3]))
        i.show_page('lyrics')
        self.assertIsNone(i._return_to)

    def test_lyrics_anchor_survives_roundtrip(self):
        i = self.panel()
        p = i.page_by_key['lyrics']
        i.compact.set_media({'title':'一','position':8,'playing':False,'has_session':True})
        i.compact.set_lyrics(Lyrics([(float(j),str(j)) for j in range(25)], []))
        p.on_show()
        p._read(-3)
        anchor = p._manual
        p.on_hide()
        i.compact.media['position'] = 20
        p.on_show()
        self.assertEqual(p._scroll,anchor)
        i.compact.media['title'] = '二'
        p.refresh()
        self.assertIsNone(p._manual)
        p.on_hide()

    def test_focus_timeout_and_privacy_preemption(self):
        i = self.panel()
        i._quiet.setInterval(60)
        i.set_quiet(True)
        i.activity(dict(passive=True, title='普通消息'))
        self.assertIsNone(i.compact.activity)
        i.show_agent_notice('need', {})
        self.assertFalse(i.expanded)
        i.show_privacy_notice([dict(kind='mic', app='Demo')])
        self.assertEqual(i._notice_key, 'privacy_notice')
        i._finish_notice()
        self.assertFalse(i.expanded)
        Q.qWait(95)
        self.assertFalse(i.quiet)
        i.show_agent_notice('done', {})
        self.assertEqual(i._notice_key,'agent_notice')

    def test_face_layer_handoff_releases_on_retarget_and_cancel(self):
        i = self.panel()
        Motion.reduced = False
        i.compact.set_view('pet')
        i.expand('home')
        i.content_a.x = .2
        i._apply_reveal_effect()
        face = i.page_by_key['home'].pet
        self.assertTrue(face.in_transit)
        self.assertIs(i._reveal_effect.pilot, face)
        i.show_page('msg')
        self.assertFalse(face.in_transit)
        i.show_page('home')
        self.assertTrue(face.in_transit)
        i._leave_panel(animate=False)
        self.assertFalse(face.in_transit)
        self.assertIsNone(i._reveal_effect)

    def test_reactions_are_bounded_and_follow_motion_preference(self):
        i = self.panel()
        pet = i.compact.pet
        i.react('done')
        self.assertIsNone(pet._reaction)
        Motion.reduced = False
        i.react('need')
        i.react('done')
        self.assertEqual(pet._reaction[0], 'need')
        pet._step(QtCore.QPointF(), False, 1)
        self.assertEqual(pet.ey.target, -1.)
        self.assertIsNone(pet._reaction)
        i.set_quiet(True)
        i._reaction_until = 0
        i.react('done')
        self.assertIsNone(pet._reaction)

    def test_all_original_expressions_paint(self):
        Motion.reduced = False
        face = PetFace()
        image = QtGui.QImage(160,110,QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        face._near = True
        for mood in face.MOODS + ['default','laugh','surprise']:
            face.mood = mood
            face._t -= .4
            with QtGui.QPainter(image) as p:
                face.paint(p,80,55,2.3,1.,QtCore.QPointF(), True)
        self.assertFalse(image.isNull())

    def test_download_collect_then_settle_once(self):
        d = DownloadService()
        results = []
        d.finished.connect(results.append)
        d._apply([('old.zip','old.zip',30,0)], 0)
        d._apply([('a.part','a.part',100,1)], 1)
        d._apply([('a.part','a.part',200,2)], 3)
        self.assertEqual(d.active[0]['speed'],50)
        final = [('a.zip','a.zip',200,3)]
        d._apply(final,4)
        d._apply(final,6)
        d._apply(final,8)
        self.assertEqual(len(results),1)
        self.assertEqual(d.history[0]['name'],'a.zip')
        self.assertEqual(d.active,[])

    def test_scan_in_flight_is_not_duplicated_or_applied_after_stop(self):
        d = DownloadService()
        with patch('lumaisle.services.downloads.run_bg') as bg:
            d.start()
            d._scan()
            self.assertEqual(bg.call_count,1)
            d.stop()
            bg.call_args.kwargs['on_done']([('a.part','a.part',10,1)])
            self.assertFalse(d.active)

    def test_progress_and_cancel_reject_stale_translation(self):
        i = self.panel()
        p = i.page_by_key['trans']
        p.start('输入', 11)
        p.start('新的输入', 12)
        p._done(11, '过期')
        p._delta(12,'例文')
        self.assertEqual(i.work.jobs[0].chip,'2 字')
        p._clear_all()
        self.assertFalse(i.work.jobs)
        self.assertTrue(i.page_by_key['home'].work.isHidden())

    def test_task_priority_and_hidden_pages(self):
        w = WorkFeed()
        w.downloads([dict(name='数据.part',size=100,speed=800)],[])
        w.translation(5,0)
        w.translation(4,-1)
        w.agents([dict(sid='a', status='working'),dict(sid='b',status='need'),dict(sid='c',status='done')])
        self.assertEqual([job.page for job in w.jobs],['agents','trans','msg','agents'])
        self.assertEqual(w.jobs[0].key,(None,'b'))
        w.set_pages(['msg'])
        self.assertEqual(len(w.jobs),1)
        w.set_pages(['home'])
        self.assertFalse(w.jobs)

    def test_message_key_survives_signal_copy(self):
        svc = self.ctx.notify = NotifyService()
        received = []
        svc.notified.connect(received.append)
        svc._emit(dict(kind='qq', sender='测试', text='第一条'))
        svc._emit(dict(kind='qq', sender='测试', text='第二条'))
        page = MessagesPage(self.ctx)
        self.addCleanup(page.deleteLater)
        page.visit_item(received[0]['event_id'])
        self.assertEqual(page.detail.toPlainText(),'第一条')

    def test_compact_targets_do_not_intercept_play_button(self):
        i = self.panel()
        c = i.compact
        c.set_media(dict(title='测试',has_session=True,playing=False))
        c.set_view('music')
        i.work.downloads([dict(name='sample.part',speed=8192)],[])
        image = QtGui.QImage(800,60,QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        with QtGui.QPainter(image) as painter:
            c.paint(painter, QtCore.QRectF(0,0,*c.size_hint()), 1., 0.)
        self.assertEqual(i._compact_link(c.cover_rect.center()), ('lyrics',None))
        self.assertEqual(i._compact_link(c.work_rect.center()), ('msg',('download','sample.part')))
        self.assertTrue(i._on_play_button(c.play_rect.center()))
        self.assertIsNone(i._compact_link(c.play_rect.center()))
        i.work.downloads([],[])
        self.assertIsNone(i._compact_link(c.work_rect.center()))
