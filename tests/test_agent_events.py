"""只读状态机测试。所有会话都是临时生成的，不读取用户目录。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtWidgets

from lumaisle.services.agentwatch import AgentWatchService
from lumaisle.ui.workfeed import WorkFeed


class LocalAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        a = self.agent = AgentWatchService()
        a.root = home/'dsh'
        a.codex_root = home/'codex'
        a.claude_root = home/'claude'
        a._next_inventory = float('inf')
        self.path = a.codex_root/'sessions'/'2020'/'12'/'25'/'demo.jsonl'
        self.path.parent.mkdir(parents=True)
        self.index = a.codex_root/'session_index.jsonl'
        self.done, self.need, self.lists = [], [], []
        self.feed = WorkFeed()
        self.feed.set_pages(['agents'])
        a.changed.connect(self.lists.append)
        a.changed.connect(self.feed.agents)
        a.finished.connect(self.done.append)
        a.attention.connect(self.need.append)
        self.addCleanup(a.stop)
        switch = patch('lumaisle.services.agentwatch.cfg.get', return_value=True)
        switch.start()
        self.addCleanup(switch.stop)

    def event(self, kind, turn='a', *, group='event_msg', **extra):
        with self.path.open('a', encoding='utf8') as fp:
            fp.write(json.dumps(dict(type=group, payload=dict(type=kind, turn_id=turn, **extra)))+'\n')

    def state(self, provider='Codex'):
        self.agent.scan_sync()
        return next(r for r in self.lists[-1] if r['provider']==provider)['status']

    def test_stale_duplicate_index_and_real_completion(self):
        self.index.write_text(''.join(json.dumps(dict(id='demo',thread_name=t,updated_at='2020-01-01T00:00:00Z'))+'\n'
                                      for t in ['Old', 'Current']), encoding='utf8')
        self.event('task_started')
        self.assertEqual(self.state(), 'working')
        self.assertEqual(len(self.lists[-1]), 1)
        self.assertEqual(self.feed.jobs[0].title, 'Current')
        self.event('item_completed')
        self.assertEqual(self.state(), 'working')
        self.event('task_complete', last_agent_message='not retained')
        self.assertEqual(self.state(), 'done')
        self.assertFalse(self.feed.jobs)
        self.event('task_complete')
        self.agent.scan_sync()
        self.assertEqual(len(self.done), 1)
        self.assertNotIn('not retained', str(self.done))

    def test_fast_turn_and_no_history_replay(self):
        self.event('task_complete')
        self.assertEqual(self.state(), 'done')
        self.assertFalse(self.done)
        self.event('task_started', 'b')
        self.event('task_complete', 'b')
        self.event('task_started', 'c')
        self.assertEqual(self.state(), 'working')
        self.assertEqual([d['turn_id'] for d in self.done], ['b'])
        self.event('turn_aborted', 'c')
        self.assertEqual(self.state(), 'stopped')
        self.assertEqual(len(self.done), 1)
        self.assertFalse(self.feed.jobs)

    def test_question_reply_and_unrelated_tool_output(self):
        self.event('task_started')
        self.agent.scan_sync()
        self.event('function_call', group='response_item', name='request_user_input',call_id='x')
        self.assertEqual(self.state(), 'need')
        self.event('function_call_output', group='response_item', call_id='y', output='task_complete')
        self.assertEqual(self.state(), 'need')
        self.event('function_call_output', group='response_item', call_id='x')
        self.assertEqual(self.state(), 'working')
        self.assertEqual(len(self.need), 1)
        self.assertFalse(self.done)

    def test_partial_and_oversized_lines(self):
        self.event('task_started')
        self.event('item_completed', text='a'*1500000)
        self.assertEqual(self.state(), 'working')
        with self.path.open('ab') as fp:
            fp.write(b'{"type":"event_msg","payload":{"type":"task_')
        self.assertEqual(self.state(), 'working')
        with self.path.open('ab') as fp:
            fp.write(b'complete","turn_id":"a"}}\n')
        self.assertEqual(self.state(), 'done')
        self.assertEqual(len(self.done),1)

    def test_recent_index_alone_not_proof_of_activity(self):
        self.index.write_text('{"id":"demo","thread_name":"Test"}\n', encoding='utf8')
        self.assertEqual(self.state(), 'idle')
        self.assertFalse(self.done or self.feed.jobs)

    def test_dsh_need_and_completion_while_codex_file_is_invalid(self):
        self.path.write_bytes(b'{incomplete')
        self.agent.root.mkdir()
        session = self.agent.root/'a.json'
        def write(opened, q, turn):
            rows = dict(approvalState={'val':dict(turnOpen=opened)},turnBoundary={'val':dict(lastTurn=turn)},
                        userQuestions={'val':{'questions':{'active':q}}})
            session.write_text(json.dumps(dict(record=dict(rows=rows))),encoding='utf8')
        write(True, [], 1)
        self.assertEqual(self.state('DSH'), 'working')
        write(False, ['Question'], 2)
        self.assertEqual(self.state('DSH'), 'need')
        self.assertEqual(len(self.need),1)
        self.assertFalse(self.done)
        write(False, [], 2)
        self.assertEqual(self.state('DSH'), 'done')
        self.assertEqual(len(self.done),1)

    def test_claude_tool_use_is_not_completion(self):
        folder = self.agent.claude_root/'project'
        folder.mkdir(parents=True)
        path = folder/'chat.jsonl'
        for j, stop in enumerate(['tool_use','end_turn']):
            with path.open('a', encoding='utf8') as fp:
                fp.write(json.dumps(dict(type='assistant',uuid=str(j),message={'stop_reason':stop}))+'\n')
            self.assertEqual(self.state('Claude Code'), ('working','done')[j])
        self.assertEqual(len(self.done),1)
