# -*- coding: utf-8 -*-
"""不打开 Thunderbird 也能收到新邮件提醒：直接用 IMAP 查收件箱的未读邮件。

- 账户列表首次自动从 Thunderbird 的 prefs.js 读取（只有服务器和用户名，Thunderbird 不保存可读的密码），
  写入 config.json → mail.imap，每个账户需要你自己填入授权码 / 应用专用密码（password）后才会检查；
- Thunderbird 正在运行时不检查（由 Thunderbird 自己的通知负责，避免重复提醒）；
- 只统计数量，不读取邮件内容。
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
import traceback

import psutil
from PySide6 import QtCore

from ..core.bg import run_bg, ui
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
    new_mail = QtCore.Signal(str, int)        # 账户, 新邮件数
    new_mail_detail = QtCore.Signal(dict)     # 账户/发件人/主题/新邮件数
    checked = QtCore.Signal(dict)             # 本轮检查结果（后台完成后回到主线程）

    def __init__(self, parent=None):
        super().__init__(parent)
        ui(lambda: None)
        self._known: dict[str, set] = {}
        self._busy = False
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.check)

    def start(self):
        if not cfg.get("mail.imap"):
            accts = thunderbird_accounts()
            if accts:
                cfg.set("mail.imap", accts)
        # 及时提醒：默认 15 秒轮询；旧配置若仍是 120 等大值，也限制在 60 秒内
        sec = max(10, min(60, int(cfg.get("mail.interval_s") or 15)))
        self._timer.start(sec * 1000)
        QtCore.QTimer.singleShot(3500, self.check)

    def stop(self):
        self._timer.stop()

    def _accounts(self) -> list[dict]:
        out = []
        for a in (cfg.get("mail.imap") or []):
            if not isinstance(a, dict) or not a.get("enabled", True):
                continue
            pwd = a.get("password") or ""
            if not pwd and a.get("password_enc"):
                try:
                    pwd = unprotect(str(a.get("password_enc")))
                except Exception:  # noqa: BLE001
                    pwd = ""
            if not pwd:
                continue
            b = dict(a)
            b["password"] = pwd
            out.append(b)
        return out

    def check(self):
        accts = self._accounts()
        if self._busy:
            return
        if not accts:
            self.checked.emit({"results": [], "empty": True, "time": time.time()})
            return
        self._busy = True
        run_bg(self._check_all, accts, on_done=self._done, on_error=self._check_failed)

    @staticmethod
    def _decode_header(value) -> str:
        if not value:
            return ""
        try:
            return str(make_header(decode_header(str(value)))).strip()
        except Exception:  # noqa: BLE001
            return str(value).strip()

    @staticmethod
    def _read_unseen(m: imaplib.IMAP4_SSL, a: dict):
        try:
            m.login(a["user"], a["password"])
            # 部分服务商（163）要求先发送客户端 ID
            try:
                imaplib.Commands.setdefault("ID", ("AUTH", "SELECTED", "NONAUTH"))
                m._simple_command("ID", '("name" "lumaisle" "version" "1.0")')
            except Exception:  # noqa: BLE001
                pass
            m.select("INBOX", readonly=True)
            typ, data = m.uid("search", None, "UNSEEN")
            uids = set((data[0] or b"").split()) if typ == "OK" else set()
            meta = {}
            # 只取最新 5 封未读邮件的发件人/主题用于灵动岛提示，不读取正文
            for uid in sorted(uids, reverse=True)[:5]:
                try:
                    typ, parts = m.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                    if typ != "OK":
                        continue
                    for part in parts or []:
                        if isinstance(part, tuple) and len(part) >= 2:
                            msg = email.message_from_bytes(part[1])
                            meta[uid] = {
                                "from": MailCheckService._decode_header(msg.get("From", "")),
                                "subject": MailCheckService._decode_header(msg.get("Subject", "")),
                            }
                            break
                except Exception:  # noqa: BLE001
                    continue
            return uids, meta
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _unseen(a: dict):
        host = a["host"]
        port = int(a.get("port") or 993)
        ctx = ssl.create_default_context()
        # 先看系统 DNS 是否给出 fake-ip；是的话直接走物理网卡 + 真实 IP，避免 TUN 劫持 993 导致 EOF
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
                    return MailCheckService._read_unseen(m, a)
                except Exception as e:  # noqa: BLE001
                    first_err = e
        try:
            m = imaplib.IMAP4_SSL(host, port, ssl_context=ctx, timeout=20)
            return MailCheckService._read_unseen(m, a)
        except Exception as e:  # noqa: BLE001
            if first_err is not None:
                raise e from first_err
            # 系统解析/连接失败时再尝试绕开 TUN
            if local_ip:
                ips = _direct_dns_a(host, local_ip)
                if ips:
                    try:
                        m = _DirectIMAP4_SSL(host, port, ssl_context=ctx, timeout=20, ips=ips, source_ip=local_ip)
                        return MailCheckService._read_unseen(m, a)
                    except Exception:  # noqa: BLE001
                        pass
            raise

    def _check_all(self, accts: list[dict]) -> list[tuple[str, set | None]]:
        out = []
        for a in accts:
            try:
                uids, meta = self._unseen(a)
                out.append((a["user"], uids, meta, ""))
            except Exception as e:  # noqa: BLE001
                print(f"IMAP 检查失败 {a.get('host')}: {str(e)[:80]}")
                out.append((a["user"], None, {}, str(e)[:160] or e.__class__.__name__))
        return out

    def _check_failed(self, error):
        self._busy = False
        self.checked.emit({"results": [{"user": "", "error": str(error)[:160], "unread": 0}],
                           "error": str(error)[:160], "time": time.time()})

    def _done(self, res):
        self._busy = False
        tb = thunderbird_running()
        summary = []
        for user, uids, meta, err in res:
            if uids is None:
                summary.append({"user": user, "error": err or "连接失败", "unread": 0})
                continue
            summary.append({"user": user, "unread": len(uids), "error": ""})
            first = user not in self._known
            new = uids - self._known.get(user, set())
            self._known[user] = uids
            if not first and new:
                if not tb:
                    self.new_mail.emit(user, len(new))
                # 灵动岛邮件提示不依赖 Thunderbird 是否运行
                for uid in sorted(new, reverse=True)[:3]:
                    info = meta.get(uid) or {}
                    self.new_mail_detail.emit({
                        "account": user,
                        "from": info.get("from", ""),
                        "subject": info.get("subject", ""),
                        "count": len(new),
                    })
        self.checked.emit({"results": summary, "empty": False, "thunderbird": tb, "time": time.time()})


_ = (time, traceback)
