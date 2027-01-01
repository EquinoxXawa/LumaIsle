"""通知内容与 IMAP 事件回归；本地成对套接字，不登录任何邮箱。"""
import copy
import imaplib
import json
import os
import socket
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6 import QtWidgets
from lumaisle.core.config import cfg, DEFAULTS
from lumaisle.services.mail_idle import InboxWorker, wait_idle
from lumaisle.services.mailcheck import MailCheckService
from lumaisle.services.privacy import friendly_app
from lumaisle.services.session_events import codex_signal, claude_signal, result_excerpt
from lumaisle.ui.pages.notices import AgentNoticePage, PrivacyNoticePage


class ResultTests(unittest.TestCase):
    def test_completion_extracts_only_visible_text(self):
        raw = json.dumps(dict(type='event_msg', payload=dict(type='task_complete',turn_id='t',
            last_agent_message='**已修复**同步。\\n[报告](D:/demo/abc.txt)\\nAPI key: private'.replace('\\n','\n'),
            duration_ms=130500))).encode()
        event = codex_signal(raw)
        self.assertEqual(event.duration_ms,130500)
        self.assertEqual(event.result,'已修复同步。\n报告')
        self.assertNotIn('hidden', result_excerpt('ok\n```text\nhidden\n```'))
        msg = dict(type='assistant',message=dict(stop_reason='end_turn',content=[
            dict(type='thinking', text='not for display'),dict(type='text',text='成功')]))
        self.assertEqual(claude_signal(json.dumps(msg).encode()).result,'成功')

    def test_approval_question_does_not_display_tool_payload(self):
        args = json.dumps(dict(questions=[dict(question='确认输出目录？')],extra='secret'))
        msg = dict(type='response_item',payload=dict(type='function_call',name='request_user_input',arguments=args))
        self.assertEqual(codex_signal(json.dumps(msg).encode()).result,'确认输出目录？')


class NoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_hidden_result_and_real_duration(self):
        page = AgentNoticePage(None)
        self.addCleanup(page.deleteLater)
        with patch.object(cfg, 'data', copy.deepcopy(DEFAULTS)):
            info = dict(provider='Codex', title='修复', result='实际结论', duration_ms=125000)
            page.set_state('done',info)
            self.assertIn('实际结论',page.body.result)
            self.assertIn('2 分 5 秒',page.body.rows[0][2])
            cfg.set('agents.preview',False,save=False)
            page.set_state('done',info)
            self.assertNotIn('实际结论',page.body.accessibleName())
            self.assertNotIn('实际结论',page.body.result)

    def test_privacy_shows_only_active_and_routes_correctly(self):
        page = PrivacyNoticePage(None)
        self.addCleanup(page.deleteLater)
        self.assertEqual(friendly_app('C:#Programs#my_meeting.app.exe'), 'my_meeting.app')
        row = dict(kind='mic',app='Meet.exe',started=time.time()-14)
        page.set_items([row])
        self.assertEqual(page._uri,'ms-settings:privacy-microphone')
        self.assertEqual(len(page.body.rows),1)
        self.assertNotIn('摄像头',page.body.accessibleName())
        self.assertEqual(page.body.rows[0][3],row['started'])
        page.set_items([row,dict(kind='webcam',app='Studio.exe')])
        self.assertEqual(len(page.body.rows),2)
        self.assertEqual(page._uri,'ms-settings:privacy')
        page.set_items([])
        self.assertNotIn('Meet',page.body.accessibleName())

    def test_newest_numeric_uid_only_and_no_body(self):
        client = Mock(untagged_responses={})
        client.uid.side_effect = [('OK',[b'9 10 101']), ('OK',[(b'data',b'From: Mailer\r\nSubject: Test\r\n')])]
        ids, headers = MailCheckService._read_unseen(client,{b'9'})
        self.assertEqual(headers[b'101']['subject'],'Test')
        self.assertEqual(client.uid.call_args.args,('fetch',b'101','(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])'))
        service = MailCheckService()
        messages=[]
        service.new_mail_detail.connect(messages.append)
        service._done([('u','h',{b'9'},{},'')])
        for _ in range(2):
            service._done([('u','h',ids,headers,'')])
        self.assertEqual(len(messages),1)
        self.assertEqual(messages[0]['count'],2)
        self.assertEqual(messages[0]['subject'],'Test')
        service.stop()

    def test_no_fetch_at_baseline_and_search_failure_not_empty(self):
        client=Mock(untagged_responses={})
        client.uid.return_value=('OK',[b'8 9'])
        self.assertEqual(MailCheckService._read_unseen(client,None),({b'8',b'9'},{}))
        self.assertEqual(client.uid.call_count,1)
        client.uid.return_value=('NO',[])
        with self.assertRaises(imaplib.IMAP4.abort):
            MailCheckService._read_unseen(client,{b'8',b'9'})

    def test_removed_account_ignores_late_signal(self):
        service = MailCheckService()
        old = SimpleNamespace(key=('u','h'),account={'user':'u','host':'h'})
        seen=[]
        service.checked.connect(seen.append)
        service._receive(old,({b'1'}, {}, '', True, True))
        self.assertFalse(seen)
        service.stop()


class LocalImapTests(unittest.TestCase):
    """用标准库解析真实协议行，测试 + 与 EXISTS 粘包及拒绝 IDLE。"""
    def local_client(self, answer):
        local, remote = socket.socketpair()
        local.settimeout(2)
        remote.settimeout(2)
        class Local(imaplib.IMAP4):
            def _create_socket(self, timeout):
                return local
        def server():
            with remote, remote.makefile('rb') as reader:
                remote.sendall(b'* PREAUTH test\r\n')
                tag = reader.readline().split()[0]
                remote.sendall(b'* CAPABILITY IMAP4rev1 IDLE\r\n'+tag+b' OK CAPABILITY\r\n')
                tag = reader.readline().split()[0]
                remote.sendall(answer.replace(b'@',tag))
                if answer.startswith(b'+'):
                    if reader.readline() == b'DONE\r\n':
                        remote.sendall(tag+b' OK IDLE terminated\r\n')
        thread=threading.Thread(target=server,daemon=True)
        thread.start()
        client=Local()
        self.addCleanup(thread.join,2)
        self.addCleanup(client.shutdown)
        return client

    def test_idle_buffered_exists(self):
        client=self.local_client(b'+ ready\r\n* 6 EXISTS\r\n')
        t=time.monotonic()
        self.assertTrue(wait_idle(client,threading.Event(),seconds=1.5))
        self.assertLess(time.monotonic()-t,1.)
        self.assertFalse(client.tagged_commands)

    def test_idle_rejection_returns_polling(self):
        client=self.local_client(b'@ BAD unsupported\r\n')
        self.assertFalse(wait_idle(client,threading.Event()))
        self.assertFalse(client.tagged_commands)

    def test_polling_reuses_connection_and_stops(self):
        read=Mock(side_effect=[({b'1'},{}),({b'1',b'2'}, {})])
        client=Mock(capabilities=(),untagged_responses={},sock=None)
        connect=Mock(return_value=client)
        seen=[]
        def result(worker, event):
            seen.append(event)
            if len(seen)==2:
                worker.stop()
        worker=InboxWorker(('u','h'),{},None,result,connect,read,.02)
        worker.start();worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(connect.call_count,1)
        self.assertEqual(len(seen),2)
        self.assertTrue(seen[0][-1])
        self.assertFalse(seen[1][-1])
        client.shutdown.assert_called_once()

    def test_push_wakes_before_poll_and_terminates_idle_before_uid(self):
        local, remote = socket.socketpair()
        local.settimeout(3)
        remote.settimeout(3)
        class Local(imaplib.IMAP4):
            def _create_socket(self, timeout):
                return local
        commands, sent, received = [], [], []
        def server():
            with remote, remote.makefile('rb') as reader:
                remote.sendall(b'* PREAUTH test\r\n')
                tag = reader.readline().split()[0]
                remote.sendall(b'* CAPABILITY IMAP4rev1 IDLE\r\n'+tag+b' OK CAPABILITY\r\n')
                tag = reader.readline().split()[0]
                remote.sendall(b'* 1 EXISTS\r\n'+tag+b' OK EXAMINE\r\n')
                tag = reader.readline().split()[0]
                remote.sendall(b'* SEARCH 9\r\n'+tag+b' OK SEARCH\r\n')
                line = reader.readline()
                commands.append(line)
                tag = line.split()[0]
                remote.sendall(b'+ waiting\r\n')
                time.sleep(.28)
                sent.append(time.monotonic())
                remote.sendall(b'* 2 EXISTS\r\n')
                commands.append(reader.readline())
                remote.sendall(tag+b' OK idle finished\r\n')
                line = reader.readline()
                commands.append(line)
                remote.sendall(b'* SEARCH 9 10\r\n'+line.split()[0]+b' OK SEARCH\r\n')
                line = reader.readline()
                commands.append(line)
                header = b'From: Test\r\nSubject: Local demo\r\n'
                remote.sendall(b'* 2 FETCH (UID 10 BODY[HEADER] {'+str(len(header)).encode()+b'}\r\n'+
                               header+b')\r\n'+line.split()[0]+b' OK FETCH\r\n')
        thread=threading.Thread(target=server,daemon=True)
        thread.start()
        def connect(account):
            client=Local()
            client.select('INBOX',readonly=True)
            return client
        def result(worker, event):
            received.append((time.monotonic(),event))
            if len(received)==2 or event[2]:
                worker.stop()
        worker=InboxWorker(('u','h'),{},None,result,connect,MailCheckService._read_unseen,5)
        worker.start();worker.join(4)
        self.addCleanup(worker.stop)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(received),2)
        self.assertIn(b' IDLE', commands[0])
        self.assertEqual(commands[1],b'DONE\r\n')
        self.assertIn(b'UID SEARCH',commands[2])
        self.assertIn(b'UID FETCH 10 (BODY.PEEK',commands[3])
        self.assertEqual(received[-1][1][1][b'10']['subject'],'Local demo')
        self.assertLess(received[-1][0]-sent[0],1.)
