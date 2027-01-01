"""共生模式使用真实的 Qt 岛体、绘制及鼠标路由，隔离配置、热键和音频。"""
from __future__ import annotations

import os
import time
import unittest
from copy import deepcopy
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from lumaisle.core.config import DEFAULTS, cfg
from lumaisle.services.lyrics import Lyrics
from lumaisle.ui.anim import Motion
from lumaisle.ui.island import Island
from lumaisle.ui.pages.base import Page
from lumaisle.ui.pages.messages import MessagesPage
from lumaisle.ui.pages.notices import AgentNoticePage, MailNoticePage, PrivacyNoticePage, ProxyNoticePage
from lumaisle.ui.theme import G

Pt, Rect = QtCore.QPointF, QtCore.QRectF


class SymbiosisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for override in (patch.object(cfg, 'data', deepcopy(DEFAULTS)), patch.object(cfg, 'save'),
                         patch.object(Motion, 'reduced', True), patch('winsound.PlaySound'),
                         patch('lumaisle.ui.island._ensure_privacy_chime')):
            override.start()
            self.addCleanup(override.stop)
        ctx = MagicMock()
        ctx.notify.history, ctx.notify.counts = [], {}
        pages = [Page(ctx), MessagesPage(ctx), Page(ctx), MailNoticePage(ctx), AgentNoticePage(ctx), PrivacyNoticePage(ctx), ProxyNoticePage(ctx)]
        pages[0].key, pages[2].key = 'home', 'agents'
        i = self.i = Island(pages)
        self.addCleanup(i.deleteLater)
        for timer in (i.timer, i.poll, i._show_timer, i._notice_timer, i.work.timer):
            self.addCleanup(timer.stop)
        i._request_backdrop = lambda: None
        i._avail = lambda: Rect(0, 0, 800, 600)
        i.isVisible = lambda: True
        i.cues.play = MagicMock()
        i.compact.set_view('music')
        i.compact.set_media(dict(title='Example', playing=True, has_session=True, duration=200, position=2))
        i.compact.set_lyrics(Lyrics([(0., '测试文字')], [(0., 'A sample')]))
        self.ui = i.orbit.inline
        self.sample = {'name':'example.zip', 'path':r'D:\example.zip.part', 'size':10, 'speed':180000}
        self.image = QtGui.QImage(900, 680, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        self.now = time.monotonic()
        self.frame()

    def frame(self, point=None, dt=.033):
        i = self.i
        self.now += dt
        with patch('time.monotonic', return_value=self.now):
            i.orbit.layout(i, dt, point)
            i.sw.snap(i.target_size()[0])
            i.sh.snap(i.target_size()[1])
            i._update_geometry()
            self.image.fill(0)
            i.render(self.image, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag.DrawWindowBackground)
        self.assertTrue(i.orbit.bounds().isEmpty())

    def hover(self):
        self.frame(self.ui.slot.center())
        self.frame(self.ui.slot.center(), .16)
        self.assertFalse(self.ui.sheet.isEmpty())

    def test_download_borrows_spectrum_stable_across_frames(self):
        Motion.reduced = False
        i, c = self.i, self.i.compact
        before = (i.body, c.lyric_rect, c.cover_rect, c.play_rect)
        for j in range(60):
            if j == 0:
                i.work.downloads([self.sample], [])
            if j == 36:
                i.work.downloads([], [])
            self.frame(self.ui.slot.center() if 8 < j < 31 else None)
            self.assertEqual(before, (i.body, c.lyric_rect, c.cover_rect, c.play_rect))
            if j == 24:
                self.assertGreater(self.ui.sheet.height(), 36)
                self.assertFalse(self.ui.slot.intersects(c.play_rect))
                self.assertTrue(i._on_play_button(c.play_rect.center()))
                self.assertIsNone(self.ui.fraction)
        self.assertTrue(self.ui.slot.isEmpty())
        self.assertTrue(self.ui.sheet.isEmpty())
        self.assertFalse(self.ui.moving)

    def test_hover_crosses_seam_and_click_goes_to_download(self):
        i = self.i
        i.page_by_key['msg'].set_downloads([self.sample], [])
        i.work.downloads([self.sample], [])
        self.frame()
        self.frame(self.ui.slot.center(), .05)
        self.assertTrue(self.ui.sheet.isEmpty())
        self.hover()
        for pos in [Pt(self.ui.slot.center().x(),i.body.bottom()-1),self.ui.sheet.center()]:
            self.frame(pos, .35)
            with patch.object(QtGui.QCursor, 'pos', return_value=pos.toPoint()+i._win_origin):
                i._poll_hover()
            self.assertFalse(i.expanded)
            self.assertIsNone(i._hover_since)
        QtTest.QTest.mouseClick(i,QtCore.Qt.MouseButton.LeftButton,pos=self.ui.sheet.center().toPoint())
        self.assertEqual(i._page_key,'msg')
        self.assertEqual(i.page_by_key['msg'].detail.toPlainText(),self.sample['path'])
        self.assertTrue(self.ui.sheet.isEmpty())

    def test_fast_hover_then_exit_and_quiet(self):
        self.i.work.downloads([self.sample], [])
        self.frame()
        self.frame(self.ui.slot.center())
        self.frame(None, .08)
        self.assertTrue(self.ui.sheet.isEmpty())
        self.hover()
        self.frame(None, .08)
        self.assertFalse(self.ui.sheet.isEmpty())
        self.frame(None, .2)
        self.assertTrue(self.ui.sheet.isEmpty())
        self.i.set_quiet(True)
        self.frame()
        self.assertFalse(self.ui.primary)
        self.assertFalse(self.i.compact.jobs)

    def test_receipt_respects_preview_and_opens_without_double_cue(self):
        cfg.set('agents.preview',False)
        self.i.show_agent_notice('done',dict(provider='Test',title='private',result='confidential'))
        self.frame()
        self.assertEqual(self.ui.rows[0].title,'Test')
        self.assertEqual(self.ui.rows[0].summary,'')
        self.assertEqual(self.i.compact.mode(),'media')
        QtTest.QTest.mouseClick(self.i,QtCore.Qt.MouseButton.LeftButton,pos=self.ui.sheet.center().toPoint())
        self.assertEqual(self.i._notice_key,'agent_notice')
        self.assertEqual(self.i.cues.play.call_count,1)

    def test_multi_task_and_edges(self):
        i = self.i
        i.work.downloads([self.sample], [])
        i.work.agents([dict(sid=str(n),status='working',title=f'Test {n}') for n in range(4)])
        for edge in ('top','bottom','left','right'):
            i.edge = edge
            self.frame()
            self.hover()
            self.assertEqual(len(self.ui.lines),3)
            self.assertEqual(self.ui.hit(self.ui.lines[-1][0].center()),('home','tasks'))
            self.assertEqual(self.ui.hit(self.ui.lines[0][0].center()),('msg',('download',self.sample['path'])))
            self.assertTrue(i.path.contains(self.ui.sheet.center()))
            self.assertEqual(self.ui.above,edge=='bottom')
            self.assertFalse(i.body.intersects(self.ui.sheet))
            self.frame(None,.4)

    def test_timer_fraction_pause_and_resume(self):
        feed = self.i.work
        with patch('time.monotonic',return_value=self.now):
            feed.countdown(60)
        self.frame(None,15.)
        self.assertAlmostEqual(self.ui.fraction,.75)
        with patch('time.monotonic',return_value=self.now):
            feed.pause()
        self.frame(None,30.)
        self.assertAlmostEqual(self.ui.fraction,.75)
        with patch('time.monotonic',return_value=self.now):
            feed.pause()
        self.frame(None,15.)
        self.assertAlmostEqual(self.ui.fraction,.5)

    def test_pet_parallax_idle_date_and_motion_off(self):
        i, c = self.i, self.i.compact
        c.set_view('clock')
        self.frame()
        width = i.body.width()
        Motion.reduced = False
        i.work.downloads([self.sample], [])
        c.near, c.look = True, Pt(100,30)
        c.fx.step(c,.03)
        self.assertGreater(c.fx.parallax.x(),0.)
        self.frame(None,.4)
        self.assertEqual(width, i.body.width())
        self.assertEqual(c.pet.task, 'download')
        self.assertTrue(self.ui.slot.width()>0)
        Motion.reduced = True
        c.fx.step(c,.03)
        self.frame()
        self.assertTrue(c.fx.parallax.isNull())
        self.assertEqual(c.pet.task,'')
        self.assertFalse(self.ui.animate)
        self.assertFalse(self.ui.moving)

    def test_clock_task_weather_compact_spacing_and_restore(self):
        from lumaisle.ui import deck
        i,c=self.i,self.i.compact
        c.set_view('clock')
        c.weather=(G.SUN,'18°','')
        self.frame()
        before=i.body.width()
        for count in (1,2,3):
            i.work.agents([dict(provider='QA',status='working',id=j) for j in range(count)])
            self.frame()
            cells=deck.layout(c,'idle',i.body)
            self.assertEqual(i.body.width(),before-38)
            self.assertEqual(self.ui.slot.width(),30)
            center=self.ui.slot.center()
            self.assertAlmostEqual(center.x()-cells['clock'].right(),22.)
            self.assertAlmostEqual(cells['weather'].left()-center.x(),22.)
            self.assertIsNotNone(i._compact_link(center))
            self.assertFalse(self.ui.slot.intersects(c.weather_rect))
        i.work.agents([])
        self.frame()
        self.assertEqual(i.body.width(),before)
        self.assertTrue(self.ui.slot.isEmpty())

    def test_pet_task_and_unread_dots_keep_separate_space(self):
        i,c=self.i,self.i.compact
        c.set_view('pet')
        i.work.agents([dict(provider='QA',status='working',id=1)])
        for key in ('wechat','qq','mail'):
            c.badges[key]=1
            self.frame()
            leftmost=i.body.right()-18-13*(len(c.badges)-1)
            self.assertGreaterEqual(leftmost-4,self.ui.slot.right())
            self.assertGreater(self.ui.slot.left()-(i.body.center().x()-c.pet_offset()),30.)
            self.assertIsNotNone(i._compact_link(self.ui.slot.center()))

    def test_mail_and_completion_restore_previous_job(self):
        cfg.set('reading.mode', 'fixed')  # 本例用 1 秒固定展示来验证任务恢复。
        cfg.set('reading.fixed_ms', 1000)
        i = self.i
        i.work.downloads([self.sample], [])
        i.show_mail_notice(dict(subject='Example'),1000)
        self.frame()
        self.assertEqual(self.ui.primary.kind,'mail')
        self.assertFalse(i.expanded)
        self.frame(None,2.)
        self.assertEqual(self.ui.primary.kind,'download')
        i.work.downloads([],[])
        with patch('time.monotonic',return_value=self.now):
            i.activity(dict(glyph=G.CHECK,title='完成',cue='download',target='msg',passive=True),1.)
        self.frame()
        self.assertEqual(self.ui.primary.tone,'success')
        self.frame(None,2.)
        self.assertFalse(self.ui.primary)

    def test_privacy_remains_priority(self):
        i = self.i
        i.show_mail_notice(dict(subject='Sample'))
        self.frame()
        i.show_privacy_notice([dict(kind='mic',app='Sample')])
        self.frame()
        self.assertFalse(i.expanded)
        self.assertEqual(self.ui.primary.kind,'privacy')
        self.assertIn('麦克风',self.ui.primary.summary)
        self.assertFalse(self.ui.sheet.isEmpty())
        i.orbit.dismiss()
        self.frame()
        self.assertEqual(self.ui.primary.kind,'mail')

    def test_disable_hover_but_keep_click(self):
        cfg.set('orbit.hover',False)
        self.i.work.downloads([self.sample], [])
        self.frame()
        self.frame(self.ui.slot.center(),.4)
        self.frame(self.ui.slot.center(),.4)
        self.assertTrue(self.ui.sheet.isEmpty())
        self.assertIsNotNone(self.i._compact_link(self.ui.slot.center()))

    def test_paused_player_and_background_expand_then_retract_in_sync(self):
        i, c = self.i, self.i.compact
        c.set_media(dict(title='The Phantom Of The Opera',artist='Original London Cast',has_session=True,playing=False))
        self.frame()
        cfg.set('reading.mode', 'fixed')
        Motion.reduced = False
        i._last = self.now
        result = '已恢复网易云音乐播放 🎵\n当前正在播放《The Phantom Of The Opera》— Original London Cast。'
        trajectory = []
        with patch('time.monotonic') as clock, patch('time.perf_counter') as perf, \
                patch.object(QtGui.QCursor,'pos',return_value=QtCore.QPoint(36,480)):
            for n in range(114):
                clock.return_value = perf.return_value = self.now + n/30
                if n == 4:
                    i.show_agent_notice('done',dict(provider='Codex',title='不应放在首行的旧会话标题', result=result),1800)
                i._tick()
                i.render(self.image,QtCore.QPoint(),QtGui.QRegion(),QtWidgets.QWidget.RenderFlag.DrawWindowBackground)
                trajectory.append((i.body.width(),c.cover_rect.x(),c.play_rect.x()))
                self.assertEqual(c.cover_rect.width(),32.)
                self.assertEqual(c.play_rect.width(),28.)
                self.assertAlmostEqual(c.cover_rect.left()-i.body.left(),10.)
                if n == 27:
                    self.assertGreater(i.body.width(),410.)
                    self.assertEqual(self.ui.primary.title,'Codex')
                    self.assertEqual(''.join(self.ui.plans[0].lines),result.replace('\n',''))
                    self.assertTrue(i._on_play_button(c.play_rect.center()))
        self.assertEqual(trajectory[0],trajectory[-1])
        for n,(before,after) in enumerate(zip(trajectory,trajectory[1:])):
            for j, sign in enumerate((1,-1,1)):
                self.assertGreaterEqual((after[j]-before[j])*sign*(1 if n<44 else -1),-.05)

    def test_long_receipt_hover_pause_then_leave(self):
        self.i.show_agent_notice('done',dict(provider='Codex',result='很长的测试内容，用来验收中英文混排与展开后的行数。'*18))
        self.frame()
        self.assertEqual(len(self.ui.plans[0].lines),4)
        self.assertTrue(self.ui.plans[0].lines[-1].endswith('…'))
        width = self.i.body.width()
        self.frame(self.ui.sheet.center())
        self.frame(self.ui.sheet.center(),.25)
        self.assertEqual(len(self.ui.plans[0].lines),8)
        self.assertEqual(self.i.body.width(),width)
        self.frame(self.ui.sheet.center(),45.)
        self.assertIsNotNone(self.i.orbit.current)
        self.frame(None)
        self.frame(None,1.45)
        self.assertIsNotNone(self.i.orbit.current)
        self.frame(None,.1)
        self.assertIsNone(self.i.orbit.current)

    def test_manual_dismiss_works_and_preserves_queue(self):
        cfg.set('reading.mode','manual')
        i = self.i
        i.show_mail_notice({'from':'团队','subject':'第一条'})
        i.show_mail_notice({'from':'团队','subject':'下一条'})
        self.frame()
        self.frame(None,90.)
        self.assertEqual(self.ui.primary.summary,'第一条')
        self.assertIsNone(self.ui.fraction_left)
        QtTest.QTest.mouseClick(i,QtCore.Qt.MouseButton.LeftButton,pos=self.ui.close_rect.center().toPoint())
        self.frame()
        self.assertFalse(i.expanded)
        self.assertEqual(self.ui.primary.summary,'下一条')
        QtTest.QTest.mouseClick(i,QtCore.Qt.MouseButton.LeftButton,pos=self.ui.close_rect.center().toPoint())
        self.frame()
        self.assertFalse(self.ui.primary)

    def test_narrow_screen_and_fixed_final_layout(self):
        i = self.i
        i._avail = lambda: Rect(0,0,335,600)
        i.show_agent_notice('done',dict(provider='Test',result='测试长句和 mixed text. '*24))
        self.frame()
        self.assertLessEqual(i.body.width(),297)
        self.assertLessEqual(self.ui.width,297)
        self.assertTrue(self.ui.sheet.contains(self.ui.close_rect.center()))
        lines = self.ui.plans[0].lines
        for _ in range(8):
            self.frame()
            self.assertEqual(lines,self.ui.plans[0].lines)

    def test_meter_over_receipt_no_music_interruption_or_drag(self):
        i=self.i
        i.show_agent_notice('done',dict(provider='Test',result='保留结果'))
        self.frame()
        sent=[]
        i.meter_changed.connect(lambda *v: sent.append(v))
        for n in range(18):
            i.activity(dict(type='volume',value=n/20.,glyph=G.VOLUME),1.8)
            self.frame()
        meter=i.orbit.meter
        self.assertEqual(i.compact.mode(),'media')
        self.assertIsNone(i.compact.activity)
        self.assertEqual(self.ui.primary.summary,'保留结果')
        self.assertFalse(meter.rect.intersects(self.ui.sheet))
        self.assertTrue(i.path.contains(meter.rect.center()))
        start=meter.track.center().toPoint()
        end=start+QtCore.QPoint(36,0)
        QtTest.QTest.mousePress(i,QtCore.Qt.MouseButton.LeftButton,pos=start)
        QtTest.QTest.mouseMove(i,end)
        QtTest.QTest.mouseRelease(i,QtCore.Qt.MouseButton.LeftButton,pos=end)
        self.assertGreater(sent[-1][1],.5)
        self.assertFalse(i.expanded or meter.drag)
        self.assertEqual(i.mode,'anchored')
        self.assertFalse(i.orbit.queue)
        self.frame(None,2.5)
        self.assertTrue(meter.rect.isEmpty())
        self.assertIsNotNone(i.orbit.current)

    def test_control_bar_all_edges_readonly(self):
        i=self.i
        for edge in ('top','bottom','left','right'):
            i.edge=edge
            i.activity(dict(type='brightness',device='@readonly',name='示例屏',value=.55))
            self.frame()
            m=i.orbit.meter
            self.assertFalse(m.rect.isEmpty())
            self.assertTrue(i.path.contains(m.rect.center()))
            self.assertFalse(m.rect.intersects(i.body))
            calls=[]
            m.adjust(m.rect.center(),calls.append,1)
            self.assertFalse(calls)
            self.assertEqual(m.value,.55)

    def test_queued_sensitive_notice_stripped_when_sharing_starts(self):
        self.i.show_mail_notice({'subject':'私人主题','account':'test@example.test'})
        self.frame()
        self.i.compact.set_privacy([dict(kind='screen',app='Demo')])
        self.frame()
        self.assertNotIn('私人主题',str(self.ui.rows))
        self.assertEqual(self.ui.primary.route,('@close',None))
        self.assertFalse(self.ui.buttons)

    def test_time_control_buttons_and_quiet_summary(self):
        i=self.i
        i.work.countdown(300)
        self.frame();self.hover()
        self.assertEqual([action for _,action in self.ui.buttons],['pause','extend','end'])
        for index in (0,1,2):
            QtTest.QTest.mouseClick(i,QtCore.Qt.MouseButton.LeftButton,pos=self.ui.buttons[index][0].center().toPoint())
            if index==0:self.assertTrue(i.work.paused)
            if index==1:self.assertEqual(i.work.duration,600)
        self.assertFalse(i.work.deadline)
        i.set_quiet(True)
        i.show_agent_notice('done',dict(provider='Test',result='private'))
        self.frame()
        self.assertIsNone(i.orbit.current)
        i.set_quiet(False);self.frame()
        self.assertIn('1 个 Agent',self.ui.primary.summary)
        self.assertNotIn('private',self.ui.primary.summary)

    def test_proxy_without_opening_panel(self):
        self.i.show_proxy_notice(True,{'generic':dict(system_proxy=True,proxy_listening=False,tun=False)})
        self.frame()
        self.assertEqual(self.ui.primary.kind,'proxy')
        self.assertIn('未响应',self.ui.primary.summary)
        self.assertFalse(self.i.expanded)

    def test_fluid_wide_notice_follows_host_not_intrinsic_copy(self):
        i=self.i
        i.compact.set_lyric_size(22)
        i.compact.set_lyrics(Lyrics([(0.,'A long example for measuring the width of a notification')],[]))
        self.frame()
        i.show_privacy_notice([dict(kind='cam',device='摄像头',app='示例',started=time.time())])
        self.frame();self.frame()
        self.assertGreater(i.body.width(),520)
        self.assertAlmostEqual(self.ui.plans[0].width,i.body.width(),delta=1.)
        self.assertTrue(self.ui.plans[0].wide)
        self.assertGreater(self.ui.buttons[0][0].left(),i.body.center().x())
        self.assertFalse(self.ui.buttons[-1][0].intersects(self.ui.close_rect))
        self.assertFalse(i._privacy_flash_on)
        self.assertAlmostEqual(i.compact.lyric_rect.center().x(),i.body.center().x(),delta=.1)

    def test_fluid_control_alignment_and_drag(self):
        i=self.i
        for kind in ('brightness','volume'):
            i.activity(dict(type=kind,value=.45,name='内置显示器'))
            for edge in ('top','bottom','left','right'):
                i.edge=edge;self.frame()
                bar=i.orbit.meter
                self.assertAlmostEqual(bar.track.center().x(),bar.rect.center().x())
                self.assertAlmostEqual(bar.track.center().x(),i.body.center().x())
                self.assertAlmostEqual(bar.track.center().x(),i.compact.lyric_rect.center().x())
                cb=MagicMock();bar.adjust(bar.track.center(),cb)
                cb.assert_called_once_with(kind,.5,None)

    def test_fluid_keyboard_and_unrequested_keys(self):
        i=self.i
        i.show_privacy_notice([dict(kind='mic',app='Example')]);self.frame()
        self.assertFalse(i._signal_keyboard)
        with patch.object(i,'request_focus'),patch.object(i,'release_focus'):
            i.focus_signal();self.assertEqual(self.ui.fx.focus,'privacy')
            QtTest.QTest.keyClick(i,QtCore.Qt.Key.Key_Tab);self.assertEqual(self.ui.fx.focus,'permissions')
            with patch.object(i,'_run_action') as run:
                QtTest.QTest.keyClick(i,QtCore.Qt.Key.Key_Return);run.assert_called_once_with('permissions')
            QtTest.QTest.keyClick(i,QtCore.Qt.Key.Key_Left);self.assertEqual(self.ui.fx.focus,'privacy')
            QtTest.QTest.keyClick(i,QtCore.Qt.Key.Key_Escape)
            self.assertFalse(i._signal_keyboard)
            self.assertIsNone(i.orbit.current)

    def test_fluid_no_duplicate_requests_or_stale_success(self):
        i=self.i;calls=[]
        i.signal_action.connect(lambda *args:calls.append(args))
        i.show_privacy_notice([dict(kind='cam',app='Demo')]);self.frame()
        i._run_action('permissions');ticket=i._action_ticket
        i._run_action('permissions');self.assertEqual(len(calls),1)
        self.assertEqual(self.ui.fx.result[1],'busy')
        current=i.orbit.current
        i._action_result(current,'permissions',ticket,False,'','无法打开')
        self.assertEqual(self.ui.fx.result[1],'error')
        self.frame(None,20.)
        self.assertIs(i.orbit.current,current)
        i._run_action('permissions');self.assertEqual(len(calls),2)
        i._action_result(current,'permissions',ticket,True,'过期')
        self.assertEqual(self.ui.fx.result[1],'busy')
        i._action_result(current,'permissions',i._action_ticket,True,'已请求')
        self.assertEqual(self.ui.fx.result[2],'已请求')
        self.frame(None,1.25);self.assertIsNone(i.orbit.current)

    def test_fluid_queue_skip_transition_and_mask(self):
        Motion.reduced=False;i=self.i
        i.show_mail_notice(dict(subject='第一条消息'))
        for _ in range(15):self.frame()
        i.show_agent_notice('done',dict(provider='Test',result='另一条'))
        self.frame();self.assertFalse(self.ui.fx.next_box.isEmpty())
        self.assertFalse(self.ui.fx.next_box.intersects(self.ui.close_rect))
        QtTest.QTest.mouseClick(i,QtCore.Qt.MouseButton.LeftButton,pos=self.ui.fx.next_box.center().toPoint())
        self.frame();self.assertEqual(self.ui.primary.kind,'agents')
        self.assertIsNotNone(self.ui.handoff.old)
        self.assertGreater(self.ui.sheet.height(),0)
        i.compact.set_privacy([dict(kind='screen',app='Capture')]);self.frame()
        self.assertIsNone(self.ui.handoff.old)
        self.assertNotIn('另一条',str(self.ui.rows))

    def test_fluid_hot_press_release_keep_hitboxes(self):
        Motion.reduced=False;i=self.i
        i.show_privacy_notice([dict(kind='mic',app='Example')])
        for _ in range(21):self.frame()
        pos=self.ui.buttons[1][0].center()
        for _ in range(12):self.frame(pos)
        before=self.ui.buttons[1][0];state=self.ui.fx.states['permissions']
        self.assertGreater(state.hot.x,.92)
        self.ui.fx.press('permissions',pos);self.frame(pos,.08)
        self.assertGreater(state.down.x,.7)
        self.assertEqual(before,self.ui.buttons[1][0]);self.assertEqual(self.ui.hit(pos),('@action','permissions'))
        self.ui.fx.release();self.frame(None,.35)
        self.assertLess(state.down.x,.01)
