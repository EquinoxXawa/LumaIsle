"""阅读计时、换行、脱敏及准确轮次定位。"""
import os
import math
import unittest
from copy import deepcopy
from unittest.mock import patch, MagicMock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtWidgets

from lumaisle.core.config import cfg, DEFAULTS
from lumaisle.ui.pages.agents import AgentPage
from lumaisle.ui.pages.notices import PrivacyNoticePage, AgentNoticePage
from lumaisle.ui.reading import agent_copy, duration_for, ReadingClock, wrap
from lumaisle.ui.theme import ui_metrics, W


class RevealTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        state = patch.object(cfg,'data',deepcopy(DEFAULTS))
        state.start()
        self.addCleanup(state.stop)

    def test_duration_boundaries(self):
        for count, seconds in ((1,3),(15,3),(16,5),(40,5),(41,7),(80,7),(81,10),(150,10),(151,12)):
            self.assertEqual(duration_for('字'*count,1.),seconds)
        cfg.set('reading.mode','fixed',save=False)
        self.assertEqual(duration_for('字'*45,6),6.)
        cfg.set('reading.mode','manual',save=False)
        self.assertTrue(math.isinf(duration_for('test',4)))
        self.assertEqual(duration_for('test',4,manual=False),4.)

    def test_clock_only_tracks_available_reading_time(self):
        clock = ReadingClock()
        clock.start(0.,5.)
        self.assertFalse(clock.expired(2.,False))
        self.assertEqual(clock.fraction,.6)
        self.assertFalse(clock.expired(2.1,True))
        self.assertFalse(clock.expired(99.,True))
        self.assertFalse(clock.expired(100.,False))
        self.assertEqual(clock.fraction,.6)
        self.assertTrue(clock.expired(101.51,False))

    def test_copy_priority_and_hidden_data(self):
        info = dict(provider='Codex',title='旧会话',task='本轮任务',cwd=r'D:\example\project',
                    result='**任务完成**\n```text\n工具输出\n```\n授权码: secret\n通过测试')
        source, content = agent_copy(info)
        self.assertEqual(source,'Codex  ·  project')
        self.assertEqual(content,'任务完成\n通过测试')
        self.assertEqual(agent_copy(info,preview=False),('Codex',''))
        info['result'] = ''
        self.assertEqual(agent_copy(info)[1],'本轮任务')
        info['task'] = '本轮任务已完成'
        self.assertNotIn('旧会话',agent_copy(info)[1])

    def test_mixed_text_and_long_filename(self):
        content = '测试消息 🎵 读取中文和 English words with spaces.\n下一行包含 emoji 🌏'
        lines = wrap(content,165,8)
        self.assertTrue(all('�' not in value for value in lines))
        self.assertIn('English', ' '.join(lines))
        self.assertTrue(all(ui_metrics(13,W.Medium).horizontalAdvance(line)<=166 for line in lines))
        file = wrap('D:/user/folder/'+'filename-'*24+'final.zip',160,3,filename=True)
        self.assertTrue(file[-1].endswith('final.zip'))
        self.assertNotIn('folder',''.join(file))

    def test_agent_turn_identity_and_scrollable_full_result(self):
        p = AgentPage(MagicMock())
        self.addCleanup(p.deleteLater)
        row = dict(sid='local',provider='Test',turn_id='new',status='done',result='实际结果',title='原始会话')
        p.set_data([row])
        self.assertTrue(p.has_turn(row))
        self.assertFalse(p.has_turn(dict(row,turn_id='old')))
        p.visit_item(('Test','local'))
        self.assertTrue(p.detail.toPlainText().startswith('实际结果'))
        detail = AgentNoticePage(None)
        self.addCleanup(detail.deleteLater)
        detail.set_state('done',dict(row,result='足够长的测试条目。'*70))
        detail.adapt_width(360)
        self.assertGreater(len(detail.body.paragraph),8)
        self.assertGreater(detail.height,300)

    def test_privacy_group_wraps_instead_of_dropping_names(self):
        p = PrivacyNoticePage(None)
        self.addCleanup(p.deleteLater)
        p.set_items([dict(kind='mic',app=f'DeviceApp{j}.exe') for j in range(6)])
        p.adapt_width(300)
        self.assertGreater(len(p.body.titles[0]),1)
        self.assertGreater(p.height,170)
