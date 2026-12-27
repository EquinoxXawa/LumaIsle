# -*- coding: utf-8 -*-
"""Windows 网络代理接管检测（不依赖 Clash / mihomo）。

检测四类信号：
1. WinINET 系统代理：HKCU Internet Settings 的 ProxyEnable / ProxyServer / AutoConfigURL。
2. WinHTTP 默认代理：WinHttpGetDefaultProxyConfiguration（Direct 不算启用）。
3. TUN / 虚拟网卡流量接管：用 GetBestInterface 查询公网目标实际出口，再检查该接口。
4. 本地代理端口监听：系统代理指向本机端口时，检查是否有进程在 LISTEN。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import re
import socket
import struct
import winreg


INET_KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
_TUN_TYPE = {53, 131}  # IF_TYPE_PROP_VIRTUAL / IF_TYPE_TUNNEL
_TUN_HINTS = (
    "tun", "tunnel", "wireguard", "wintun", "clash", "mihomo", "meta",
    "v2ray", "sing-box", "singbox", "nekobox", "nekoray", "tailscale",
    "zerotier", "openvpn", "tap-windows", "tap adapter", "vpn",
)
_TEST_IPS = ("1.1.1.1", "8.8.8.8", "223.5.5.5", "114.114.114.114")


class _MIB_IFROW(ctypes.Structure):
    _fields_ = [
        ("wszName", wt.WCHAR * 256), ("dwIndex", wt.DWORD), ("dwType", wt.DWORD),
        ("dwMtu", wt.DWORD), ("dwSpeed", wt.DWORD), ("dwPhysAddrLen", wt.DWORD),
        ("bPhysAddr", ctypes.c_ubyte * 8), ("dwAdminStatus", wt.DWORD),
        ("dwOperStatus", wt.DWORD), ("dwLastChange", wt.DWORD), ("dwInOctets", wt.DWORD),
        ("dwInUcastPkts", wt.DWORD), ("dwInNUcastPkts", wt.DWORD), ("dwInDiscards", wt.DWORD),
        ("dwInErrors", wt.DWORD), ("dwInUnknownProtos", wt.DWORD), ("dwOutOctets", wt.DWORD),
        ("dwOutUcastPkts", wt.DWORD), ("dwOutNUcastPkts", wt.DWORD), ("dwOutDiscards", wt.DWORD),
        ("dwOutErrors", wt.DWORD), ("dwOutQLen", wt.DWORD), ("dwDescrLen", wt.DWORD),
        ("bDescr", ctypes.c_ubyte * 256),
    ]


class _WINHTTP_PROXY_INFO(ctypes.Structure):
    _fields_ = [("dwAccessType", wt.DWORD), ("lpszProxy", ctypes.c_void_p),
                ("lpszProxyBypass", ctypes.c_void_p)]


def _winhttp_probe() -> tuple[bool, str]:
    try:
        wh = ctypes.WinDLL("winhttp", use_last_error=True)
        fn = wh.WinHttpGetDefaultProxyConfiguration
        fn.argtypes = [ctypes.POINTER(_WINHTTP_PROXY_INFO)]
        fn.restype = wt.BOOL
        info = _WINHTTP_PROXY_INFO()
        ok = bool(fn(ctypes.byref(info)))
        if not ok:
            return False, ""
        proxy = ctypes.wstring_at(info.lpszProxy) if info.lpszProxy else ""
        # WINHTTP_ACCESS_TYPE_NAMED_PROXY = 3
        enabled = info.dwAccessType == 3 and bool(proxy.strip())
        try:
            k32 = ctypes.WinDLL("kernel32")
            k32.GlobalFree.argtypes = [ctypes.c_void_p]
            if info.lpszProxy:
                k32.GlobalFree(info.lpszProxy)
            if info.lpszProxyBypass:
                k32.GlobalFree(info.lpszProxyBypass)
        except Exception:  # noqa: BLE001
            pass
        return enabled, proxy.strip() if enabled else ""
    except Exception:  # noqa: BLE001
        return False, ""


def parse_proxy_server(raw: str) -> tuple[str, int | None] | None:
    """解析 WinINET/WinHTTP 的 ProxyServer 字符串，返回首个代理 (host, port)。"""
    s = str(raw or "").strip()
    if not s:
        return None
    parts = [p.strip() for p in re.split(r"[;\s]+", s) if p.strip()]
    if not parts:
        return None
    chosen = parts[0]
    for pref in ("http=", "https=", "socks="):
        hit = next((p for p in parts if p.lower().startswith(pref)), None)
        if hit:
            chosen = hit
            break
    if "=" in chosen:
        chosen = chosen.split("=", 1)[1].strip()
    if "://" in chosen:
        chosen = chosen.split("://", 1)[1]
    chosen = chosen.split("/", 1)[0]
    host, port_s = "", ""
    if chosen.startswith("["):
        host, sep, rest = chosen[1:].partition("]:")
        if sep:
            port_s = rest
    elif chosen.count(":") == 1:
        host, port_s = chosen.rsplit(":", 1)
    else:
        host = chosen
    host = host.strip()
    try:
        port = int(port_s) if port_s else None
    except ValueError:
        port = None
    if not host:
        return None
    return host, port


def _is_local_host(host: str) -> bool:
    return (host or "").strip().lower() in ("127.0.0.1", "localhost", "::1", "0.0.0.0", "::")


def _listener_probe(host: str, port: int | None) -> dict:
    """检查本机监听端口；返回是否监听及进程信息。"""
    out = {"proxy_listening": None, "listener_pid": None, "listener_process": "", "listener_port": port}
    if not port or not _is_local_host(host):
        return out
    out["proxy_listening"] = False
    try:
        import psutil
        for c in psutil.net_connections(kind="tcp"):
            if c.status != psutil.CONN_LISTEN or not c.laddr or c.laddr.port != int(port):
                continue
            out["proxy_listening"] = True
            pid = c.pid or 0
            if pid:
                out["listener_pid"] = int(pid)
                try:
                    out["listener_process"] = psutil.Process(pid).name()
                except Exception:  # noqa: BLE001
                    pass
                break
    except Exception:  # noqa: BLE001
        out["proxy_listening"] = None
    return out


def _tun_probe() -> dict:
    out = {"tun": False, "tun_adapters": []}
    try:
        iph = ctypes.WinDLL("iphlpapi", use_last_error=True)
        best = iph.GetBestInterface
        best.argtypes = [wt.DWORD, ctypes.POINTER(wt.DWORD)]
        best.restype = wt.DWORD
        getif = iph.GetIfEntry
        getif.argtypes = [ctypes.POINTER(_MIB_IFROW)]
        getif.restype = wt.DWORD
        seen: set[int] = set()
        for ip in _TEST_IPS:
            try:
                n = struct.unpack("!I", socket.inet_aton(ip))[0]
            except OSError:
                continue
            idx = wt.DWORD(0)
            if best(n, ctypes.byref(idx)) != 0 or not idx.value or idx.value in seen:
                continue
            seen.add(int(idx.value))
            row = _MIB_IFROW()
            row.dwIndex = idx.value
            if getif(ctypes.byref(row)) != 0:
                continue
            try:
                descr = bytes(row.bDescr[: min(int(row.dwDescrLen), 255)]).decode("utf-8", "ignore").strip("\x00 ")
            except Exception:  # noqa: BLE001
                descr = ""
            low = descr.lower()
            is_virtual = (int(row.dwPhysAddrLen) == 0 or int(row.dwType) in _TUN_TYPE
                          or any(k in low for k in _TUN_HINTS))
            if is_virtual:
                out["tun"] = True
                out["tun_adapters"].append({
                    "index": int(idx.value), "name": descr or f"if{int(idx.value)}",
                    "if_type": int(row.dwType), "mac_len": int(row.dwPhysAddrLen),
                    "oper_status": int(row.dwOperStatus),
                })
    except Exception:  # noqa: BLE001
        pass
    return out


def probe_network_proxy() -> dict:
    """检测 Windows 当前实际启用的代理/TUN 接管状态。任何异常都降级为未启用。"""
    result = {
        "system_proxy": False, "sysproxy": False, "proxy_server": "", "pac": False, "pac_url": "",
        "winhttp": False, "winhttp_proxy": "", "tun": False, "tun_adapters": [],
        "proxy_listening": None, "listener_pid": None, "listener_process": "", "listener_port": None,
        "configured": False, "active": False, "reasons": [], "error": "",
    }
    try:
        en = False
        server = ""
        pac_url = ""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INET_KEY) as k:
                try:
                    en = bool(winreg.QueryValueEx(k, "ProxyEnable")[0])
                except OSError:
                    en = False
                try:
                    server = str(winreg.QueryValueEx(k, "ProxyServer")[0] or "")
                except OSError:
                    server = ""
                try:
                    pac_url = str(winreg.QueryValueEx(k, "AutoConfigURL")[0] or "").strip()
                except OSError:
                    pac_url = ""
        except OSError:
            pass
        result["proxy_server"] = server if en else ""
        result["pac_url"] = pac_url
        result["pac"] = bool(pac_url)
        result["system_proxy"] = bool(en and server.strip())
        result["sysproxy"] = result["system_proxy"]

        wh_enabled, wh_proxy = _winhttp_probe()
        result["winhttp"] = bool(wh_enabled)
        result["winhttp_proxy"] = wh_proxy

        tun = _tun_probe()
        result["tun"] = bool(tun.get("tun"))
        result["tun_adapters"] = tun.get("tun_adapters") or []

        # 本地端口监听：分别检查系统代理的目标端口（优先 http= 项）
        target = parse_proxy_server(server) if result["system_proxy"] else None
        listener = {"proxy_listening": None, "listener_pid": None, "listener_process": "", "listener_port": None}
        if target:
            listener = _listener_probe(target[0], target[1])
        result.update(listener)
        sys_effective = result["system_proxy"]
        if result["system_proxy"] and target and _is_local_host(target[0]) and result["proxy_listening"] is False:
            sys_effective = False

        wh_target = parse_proxy_server(wh_proxy) if result["winhttp"] else None
        wh_effective = result["winhttp"]
        if wh_effective and wh_target and _is_local_host(wh_target[0]) and wh_target[1]:
            wh_listen = _listener_probe(wh_target[0], wh_target[1])
            if wh_listen.get("proxy_listening") is False:
                wh_effective = False

        reasons: list[str] = []
        if sys_effective:
            reasons.append("system_proxy")
        if result["pac"]:
            reasons.append("pac")
        if wh_effective:
            reasons.append("winhttp")
        if result["tun"]:
            reasons.append("tun")
        result["reasons"] = reasons
        result["configured"] = bool(result["system_proxy"] or result["pac"] or result["winhttp"] or result["tun"])
        result["active"] = bool(reasons)
    except Exception as e:  # noqa: BLE001
        result["error"] = str(e)[:120]
    return result


if __name__ == "__main__":
    import json
    print(json.dumps(probe_network_proxy(), ensure_ascii=False, indent=2))
