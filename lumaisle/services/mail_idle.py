"""IMAP 只读监听：每个账户独立连接；支持 IDLE 时由服务器唤醒。"""
from __future__ import annotations

import imaplib
import select
import socket
import ssl
import threading
import time


def _buffered(client):
    # 一次 TLS 读取可能含「+ idling」和「* n EXISTS」。此时 select 已不可读，
    # 但 imaplib 的 BufferedReader 还有数据；临时非阻塞 peek，不消费协议行。
    sock = client.sock
    if isinstance(sock, ssl.SSLSocket) and sock.pending():
        return True
    timeout = sock.gettimeout()
    try:
        sock.setblocking(False)
        return bool(client.file.peek(1))
    except (BlockingIOError, ssl.SSLWantReadError, ssl.SSLWantWriteError):
        return False
    finally:
        sock.settimeout(timeout)


def wait_idle(client, wake, seconds=60):
    """兼容 Python 3.12/3.13。退出 IDLE 并读完 tagged OK 后才允许发出 UID 请求。"""
    tag = client._new_tag()
    client.send(tag + b' IDLE\r\n')
    changed = bool(client.untagged_responses.get("EXISTS"))
    while True:
        response = client._get_response()
        if response is None:
            break
        if client.tagged_commands.get(tag) is not None:
            client.tagged_commands.pop(tag, None)
            return False
        client._check_bye()
        changed = changed or _mail_event(response)
    deadline = time.monotonic() + seconds
    check_buffer = True
    while not changed and not wake.is_set():
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            break
        sock = client.sock
        if not (check_buffer and _buffered(client)) and not select.select([sock], [], [], min(1., remaining))[0]:
            check_buffer = False
            continue
        check_buffer = True
        response = client._get_response()
        client._check_bye()
        if client.tagged_commands.get(tag) is not None:
            client.tagged_commands.pop(tag, None)
            return False
        changed = _mail_event(response)
    client.send(b'DONE\r\n')
    result, _ = client._command_complete('IDLE', tag)
    return result == 'OK'


def _mail_event(line):
    parts = (line or b'').upper().split(None, 3)
    return len(parts) >= 3 and parts[0] == b'*' and parts[2] in (b'EXISTS', b'EXPUNGE', b'RECENT', b'FETCH')


class InboxWorker(threading.Thread):
    def __init__(self, key, account, known, callback, connect, read, interval):
        super().__init__(name='LumaInbox', daemon=True)
        self.key, self.account = key, account
        self.known = known
        self.callback = callback
        self.connect, self.read = connect, read
        self.interval = interval
        self.wake = threading.Event()
        self.closed = threading.Event()
        self.client = None

    def stop(self):
        self.closed.set()
        self.wake.set()
        sock = getattr(self.client, 'sock', None)
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def run(self):
        failures = 0
        skip_idle = False
        while not self.closed.is_set():
            self.wake.clear()
            in_idle = auth_error = False
            try:
                client = self.client = self.connect(self.account)
                if self.closed.is_set():
                    break
                idle = not skip_idle and 'IDLE' in client.capabilities
                validity = (client.untagged_responses.get('UIDVALIDITY') or [None])[-1]
                if validity and getattr(self, 'validity', validity) != validity:
                    self.known = None
                self.validity = validity
                immediate = 0
                while not self.closed.is_set():
                    previous = self.known
                    uids, headers = self.read(client, previous)
                    failures = 0
                    if self.closed.is_set():
                        break
                    self.known = uids
                    self.callback(self, (uids, headers, '', idle, previous is None))
                    if idle:
                        in_idle = True
                        stamp = time.monotonic()
                        idle = wait_idle(client, self.wake)
                        in_idle = False
                        # 某些网关每次进入 IDLE 都重报 EXISTS，连续空唤醒时降级防止忙循环。
                        quick = time.monotonic()-stamp < .35 and not self.wake.is_set()
                        immediate = immediate+1 if quick and previous == uids else 0
                        if immediate >= 3:
                            idle = False
                        skip_idle = not idle
                    else:
                        self.wake.wait(self.interval)
                    self.wake.clear()
            except Exception as exc:
                if self.closed.is_set():
                    break
                # 部分服务器声明 IDLE 但随后断开连接，后续用同一只读连接轮询。
                skip_idle = skip_idle or in_idle
                failures += 1
                auth_error = isinstance(exc, imaplib.IMAP4.error) and not isinstance(exc, imaplib.IMAP4.abort)
                reason = '认证或邮箱访问失败' if auth_error else '连接中断，正在重连'
                self.callback(self, (None, {}, reason, False, False))
            finally:
                if self.client is not None:
                    try:
                        self.client.shutdown()
                    except (OSError, AttributeError, ValueError):
                        pass
                    self.client = None
            if not self.closed.is_set():
                self.wake.wait(120 if auth_error else min(60, 2**min(failures, 6)))
