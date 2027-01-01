# -*- coding: utf-8 -*-
"""不打开 Thunderbird 也能收到新邮件提醒：直接用 IMAP 查收件箱的未读邮件。

- 账户列表首次自动从 Thunderbird 的 prefs.js 读取（只有服务器和用户名，Thunderbird 不保存可读的密码），
  写入 config.json → mail.imap，每个账户需要你自己填入授权码 / 应用专用密码（password）后才会检查；
- 独立只读连接，优先服务器 IDLE 推送，不支持时用短轮询；不取正文或改变已读状态。
"""
from __future__ import annotations

import imaplib
import email
from email.header import decode_header, make_header
import json
import re
import socket
import ssl
import struct
import time

import psutil
from PySide6 import QtCore

from ..core.bg import init, run_bg
from .mail_idle import InboxWorker
from ..core.config import cfg
from ..core.secret import unprotect
from .notify import thunderbird_profile


def _is_fake_tun_ip(ip: str) -> bool:
    # Clash / Mihomo fake-ip 常见网段：198.18.0.0/15
    try:
        a, b = (int(x) for x in ip.split(".")[:2])
        return a == 198 and b in (18, 19)
    except Exception:  # noqa: BLE001
        return False


def _physical_local_ip() -> str | None:
    """找一个真实的物理网卡 IPv4（跳过 Meta / TUN / VPN 虚拟网卡）。"""
    try:
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
    except Exception:  # noqa: BLE001
        return None
    bad = ("meta", "tun", "tap", "wintun", "clash", "mihomo", "wireguard", "vpn", "loopback")
    candidates = []
    for name, lst in addrs.items():
        st = stats.get(name)
        if st is not None and not st.isup:
            continue
        if any(k in name.lower() for k in bad):
            continue
        for item in lst:
            if item.family != socket.AF_INET:
                continue
            ip = item.address
            if ip.startswith(("127.", "169.254.", "198.18.", "198.19.")):
                continue
            # 私有局域网地址优先
            score = 0 if ip.startswith(("192.168.", "10.", "172.16.", "172.17.", "172.18.", "172.19.", "172.2", "172.30.", "172.31.")) else 1
            candidates.append((score, name, ip))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][2]


def _dns_wire_name(name: str) -> bytes:
    return b"".join(bytes([len(p)]) + p.encode("idna") for p in name.rstrip(".").split(".")) + b"\x00"


def _parse_dns_a(wire: bytes) -> list[str]:
    ips: list[str] = []
    try:
        ancount = struct.unpack("!H", wire[6:8])[0]
        i = 12
        # skip question
        for _ in range(struct.unpack("!H", wire[4:6])[0]):
            while wire[i] != 0:
                if wire[i] & 0xC0 == 0xC0:
                    i += 1
                    break
                i += wire[i] + 1
            i += 1 + 4
        for _ in range(ancount):
            if wire[i] & 0xC0 == 0xC0:
                i += 2
            else:
                while wire[i] != 0:
                    i += wire[i] + 1
                i += 1
            rtype, rclass, _ttl, rdlen = struct.unpack("!HHIH", wire[i:i + 10])
            i += 10
            if rtype == 1 and rclass == 1 and rdlen == 4:
                ips.append(socket.inet_ntoa(wire[i:i + 4]))
            i += rdlen
    except Exception:  # noqa: BLE001
        pass
    return ips


def _direct_dns_a(host: str, local_ip: str) -> list[str]:
    """绕过被 TUN 劫持的系统 DNS，绑定物理网卡向公共 DNS / DoH 查询真实 A 记录。"""
    # 1) 普通 UDP DNS（绑定物理网卡）
    txid = int(time.time() * 1000) & 0xFFFF
    qname = _dns_wire_name(host)
    query = struct.pack("!HHHHHH", txid, 0x0100, 1, 0, 0, 0) + qname + struct.pack("!HH", 1, 1)
    for server in ("223.5.5.5", "223.6.6.6"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(4)
            s.bind((local_ip, 0))
            s.sendto(query, (server, 53))
            data, _ = s.recvfrom(4096)
            s.close()
            ips = [ip for ip in _parse_dns_a(data) if not _is_fake_tun_ip(ip)]
            if ips:
                return ips
        except Exception:  # noqa: BLE001
            pass
    # 2) DoH（直连公共 DNS 的 HTTPS 入口，忽略系统代理与 fake-ip）
    for server, sni in (("223.5.5.5", "dns.alidns.com"), ("223.6.6.6", "dns.alidns.com"), ("1.1.1.1", "cloudflare-dns.com")):
        try:
            path = f"/resolve?name={host}&type=A" if server != "1.1.1.1" else f"/dns-query?name={host}&type=A"
            raw = socket.create_connection((server, 443), timeout=6, source_address=(local_ip, 0))
            ctx = ssl.create_default_context()
            ss = ctx.wrap_socket(raw, server_hostname=sni)
            req = (f"GET {path} HTTP/1.1\r\nHost: {sni}\r\nAccept: application/dns-json\r\n"
                   f"User-Agent: LumaIsle\r\nConnection: close\r\n\r\n").encode()
            ss.sendall(req)
            buf = b""
            while True:
                chunk = ss.recv(65536)
                if not chunk:
                    break
                buf += chunk
            ss.close()
            body = buf.split(b"\r\n\r\n", 1)[1]
            data = json.loads(body.decode("utf-8", "ignore"))
            ips = [a.get("data") for a in data.get("Answer", []) if a.get("type") == 1 and a.get("data")]
            ips = [ip for ip in ips if not _is_fake_tun_ip(ip)]
            if ips:
                return ips
        except Exception:  # noqa: BLE001
            pass
    return []


class _DirectIMAP4_SSL(imaplib.IMAP4_SSL):
    """绑定物理网卡、直连真实 IP 的 IMAP4_SSL（绕过异常的 TUN / fake-ip 路由）。"""

    def __init__(self, host, port, *, ssl_context=None, timeout=None, ips=None, source_ip=None):
        self._direct_ips = list(ips or [])
        self._source_ip = source_ip
        super().__init__(host, port, ssl_context=ssl_context, timeout=timeout)

    def _create_socket(self, timeout):
        last = None
        for ip in self._direct_ips:
            raw = None
            try:
                raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                if timeout is not None:
                    raw.settimeout(timeout)
                if self._source_ip:
                    raw.bind((self._source_ip, 0))
                raw.connect((ip, self.port))
                return self.ssl_context.wrap_socket(raw, server_hostname=self.host)
            except Exception as e:  # noqa: BLE001
                last = e
                try:
                    raw.close()
                except Exception:  # noqa: BLE001
                    pass
        raise last or OSError("无法连接 IMAP 服务器")


def thunderbird_accounts() -> list[dict]:
    prof = thunderbird_profile()
    if not prof:
        return []
    try:
        text = (prof / "prefs.js").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    servers: dict[str, dict] = {}
    for m in re.finditer(r'user_pref\("mail\.server\.(server\d+)\.(hostname|port|type|userName)",\s*"?([^")]*)"?\);', text):
        servers.setdefault(m.group(1), {})[m.group(2)] = m.group(3)
    out = []
    for s in servers.values():
        if s.get("type") == "imap" and s.get("hostname") and s.get("userName"):
            out.append({"host": s["hostname"], "port": int(s.get("port") or 993), "user": s["userName"],
                        "password": "", "enabled": True})
    return out


def thunderbird_running() -> bool:
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == "thunderbird.exe":
            return True
    return False


class MailCheckService(QtCore.QObject):
    _report = QtCore.Signal(object, object)
    new_mail = QtCore.Signal(str, int)        # 账户, 新邮件数
    new_mail_detail = QtCore.Signal(dict)     # 账户/发件人/主题/新邮件数
    checked = QtCore.Signal(dict)             # 本轮检查结果（后台完成后回到主线程）

    def __init__(self, parent=None):
        super().__init__(parent)
        init()
        self._known = {}
        self._workers = {}
        self._stopped = False
        self._report.connect(self._receive, QtCore.Qt.ConnectionType.QueuedConnection)
        self._timer = QtCore.QTimer(self, interval=15000, timeout=self._reconcile)

    def start(self):
        self._stopped = False
        if cfg.get("mail.import_thunderbird",False) and not cfg.get("mail.imap"):
            accts = thunderbird_accounts()
            if accts:
                cfg.set("mail.imap", accts)
        self._timer.start()  # 仅同步账户变更，不负责新邮件检测
        self._reconcile()

    def stop(self):
        self._stopped = True
        self._timer.stop()
        for worker in self._workers.values():
            worker.stop()
        self._workers.clear()

    def check(self):
        self._reconcile(manual=True)

    def _reconcile(self, manual=False):
        if self._stopped:
            return
        accounts = {}
        for a in cfg.get('mail.imap') or []:
            if not isinstance(a, dict) or not a.get('enabled', True) or not a.get('user') or not a.get('host'):
                continue
            if not isinstance(a['user'], str) or not isinstance(a['host'], str):
                continue
            if a.get('password_enc') or a.get('password'):
                accounts[(a['user'].casefold(), a['host'].casefold())] = dict(a)
        # 旧版默认 15 秒；仅无推送时回退到最多 5 秒，复用连接而非循环登录。
        try:
            interval = max(3, min(5, int(cfg.get('mail.interval_s') or 5)))
        except (TypeError, ValueError, OverflowError):
            interval = 5
        for key, worker in list(self._workers.items()):
            if worker.account != accounts.get(key) or not worker.is_alive():
                worker.stop()
                self._workers.pop(key)
                if key not in accounts:
                    self._known.pop(key, None)
        for key, account in accounts.items():
            if key in self._workers:
                self._workers[key].interval = interval
                if manual:
                    self._workers[key].wake.set()
                continue
            worker = InboxWorker(key, account, self._known.get(key), self._report.emit, self._connect,
                                 self._read_unseen, interval)
            self._workers[key] = worker
            worker.start()
        if manual and not accounts:
            self.checked.emit({"results": [], "empty": True, "time": time.time()})

    def _receive(self, worker, result):
        if self._stopped or self._workers.get(worker.key) is not worker:
            return
        uids, meta, error, idle, baseline = result
        if baseline:
            self._known.pop(worker.key, None)
        account = worker.account
        self._done([(account['user'], account['host'], uids, meta, error)], None, idle=idle)

    @staticmethod
    def _decode_header(value) -> str:
        if not value:
            return ""
        try:
            return str(make_header(decode_header(str(value)))).strip()
        except Exception:  # noqa: BLE001
            return str(value).strip()

    @staticmethod
    def _read_unseen(m, previous):
        for name in ('EXISTS', 'RECENT', 'EXPUNGE', 'FETCH'):
            m.untagged_responses.pop(name, None)
        typ, data = m.uid('search', None, 'UNSEEN')
        if typ != 'OK' or not data or data[0] is None:
            raise imaplib.IMAP4.abort('UID SEARCH failed')
        uids = set(data[0].split())
        fresh = uids-previous if previous is not None else set()
        meta = {}
        # 批量到达只抓最新一封的头；其余用总数表示，不能让旧邮件覆盖新提醒。
        if fresh:
            uid = max(fresh, key=int)
            try:
                typ, parts = m.uid('fetch', uid, '(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])')
                if typ == 'OK':
                    for part in parts or []:
                        if isinstance(part, tuple) and isinstance(part[1], bytes):
                            msg = email.message_from_bytes(part[1])
                            meta[uid] = {k: MailCheckService._decode_header(msg.get(k, '')) for k in ('from','subject')}
                            break
            except (ValueError, imaplib.IMAP4.error, OSError):
                pass  # 标题失败也要通知新邮件数
        return uids, meta

    @classmethod
    def _connect(cls, a):
        password = a.get('password') or unprotect(str(a.get('password_enc') or ''))
        if not password:
            raise imaplib.IMAP4.error('Missing credential')
        m = cls._open(a)
        try:
            m.login(a['user'], password)
            if 'IDLE' not in m.capabilities:
                # 部分邮箱仅在认证后声明推送能力。
                try:
                    status, data = m.capability()
                    if status == 'OK' and data and data[-1]:
                        m.capabilities = tuple(data[-1].decode('ascii', 'ignore').upper().split())
                except imaplib.IMAP4.error:
                    pass
            if 'ID' in m.capabilities:
                try:
                    imaplib.Commands.setdefault('ID', ('AUTH', 'SELECTED', 'NONAUTH'))
                    m._simple_command('ID', '("name" "lumaisle" "version" "1.0")')
                except imaplib.IMAP4.error:
                    pass
            if m.select('INBOX', readonly=True)[0] != 'OK':
                raise imaplib.IMAP4.error('EXAMINE rejected')
            return m
        except Exception:
            m.shutdown()
            raise

    @staticmethod
    def _open(a: dict):
        host = a["host"]
        port = int(a.get("port") or 993)
        ctx = ssl.create_default_context()
        if not cfg.get('mail.allow_direct_fallback',False):
            return imaplib.IMAP4_SSL(host,port,ssl_context=ctx,timeout=20)
        # 只有显式配置此兼容选项时才允许非系统路由。
        system_ips = []
        try:
            system_ips = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)))
        except Exception:  # noqa: BLE001
            pass
        local_ip = _physical_local_ip()
        prefer_direct = bool(system_ips) and all(_is_fake_tun_ip(ip) for ip in system_ips)
        first_err: Exception | None = None
        if (prefer_direct or not system_ips) and local_ip:
            ips = _direct_dns_a(host, local_ip)
            if ips:
                try:
                    m = _DirectIMAP4_SSL(host, port, ssl_context=ctx, timeout=20, ips=ips, source_ip=local_ip)
                    return m
                except Exception as e:  # noqa: BLE001
                    first_err = e
        try:
            m = imaplib.IMAP4_SSL(host, port, ssl_context=ctx, timeout=20)
            return m
        except Exception as e:  # noqa: BLE001
            if first_err is not None:
                raise e from first_err
            # 系统解析/连接失败时再尝试绕开 TUN
            if local_ip:
                ips = _direct_dns_a(host, local_ip)
                if ips:
                    try:
                        m = _DirectIMAP4_SSL(host, port, ssl_context=ctx, timeout=20, ips=ips, source_ip=local_ip)
                        return m
                    except Exception:  # noqa: BLE001
                        pass
            raise

    def _done(self, res, tb=False, *, idle=False):
        summary = []
        for user, host, uids, meta, err in res:
            identity = (user.casefold(), host.casefold())
            if uids is None:
                summary.append({"user": user, "host": host, "error": err or "连接失败", "unread": 0})
                continue
            summary.append({"user": user, "host": host, "unread": len(uids), "error": ""})
            first = identity not in self._known
            new = uids - self._known.get(identity, set())
            self._known[identity] = uids
            if not first and new:
                # 灵动岛邮件提示不依赖 Thunderbird 是否运行
                info = meta.get(max(new, key=int)) or {}
                self.new_mail_detail.emit({
                    "account": user, "from": info.get("from", ""),
                    "subject": info.get("subject", ""), "count": len(new),
                })
                if tb is None:
                    # 仅消息中心计数需要和 Thunderbird 去重，不让进程枚举阻塞弹窗。
                    worker = self._workers.get(identity)
                    def counted(running, k=identity, w=worker, u=user, n=len(new)):
                        if not running and not self._stopped and self._workers.get(k) is w:
                            self.new_mail.emit(u, n)
                    run_bg(thunderbird_running, on_done=counted, on_error=lambda _, fn=counted: fn(False))
                elif not tb:
                    self.new_mail.emit(user, len(new))
        self.checked.emit({"results": summary, "empty": False, "thunderbird": tb, "idle": idle, "time": time.time()})
