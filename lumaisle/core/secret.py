# -*- coding: utf-8 -*-
"""Windows DPAPI 本地凭据加密（绑定当前 Windows 用户，仅本机可解密）。"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _make(data: bytes):
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def protect(text: str) -> str:
    raw = str(text or "").encode("utf-8")
    if not raw:
        return ""
    blob, keep = _make(raw)
    out = _Blob()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob), "LumaIsle Mail", None, None, None, 0x01, ctypes.byref(out))
    if not ok:
        raise OSError("DPAPI CryptProtectData 失败")
    try:
        data = ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
        _ = keep
    return "dpapi:" + base64.b64encode(data).decode("ascii")


def unprotect(token: str) -> str:
    token = str(token or "")
    if not token:
        return ""
    if not token.startswith("dpapi:"):
        return token
    data = base64.b64decode(token[6:])
    blob, keep = _make(data)
    out = _Blob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob), None, None, None, None, 0x01, ctypes.byref(out))
    if not ok:
        raise OSError("DPAPI CryptUnprotectData 失败")
    try:
        raw = ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
        _ = keep
    return raw.decode("utf-8")
