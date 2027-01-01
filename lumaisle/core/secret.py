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


def configured_key(cfg, group):
    token=cfg.get(group+'.key_enc','')
    if token:
        try:return unprotect(token)
        except (ValueError,OSError,TypeError):return ''
    return str(cfg.get(group+'.api_key') or '').strip()


def migrate_keys(cfg):
    # 两个密钥先验证能否解密，再一起提交；不修改用户指定的导入文件。
    changes={}
    for group in ('weather','translate'):
        raw=cfg.get(group+'.api_key')
        if raw and isinstance(raw,str):
            encoded=protect(raw)
            if unprotect(encoded)!=raw:raise ValueError('本机凭据校验失败')
            changes[group]=encoded
    import copy
    accounts=copy.deepcopy(cfg.get('mail.imap',[]))
    count=0
    for account in accounts:
        if isinstance(account,dict) and account.get('password'):
            raw=account.pop('password')
            encoded=protect(raw)
            if unprotect(encoded)!=raw:raise ValueError('账户保护失败')
            account['password_enc']=encoded
            count+=1
    if not changes and not count:return 0
    previous=copy.deepcopy(cfg.data)
    try:
        if count:cfg.set('mail.imap',accounts,False)
        for group,value in changes.items():
            cfg.set(group+'.key_enc',value,False)
            cfg.set(group+'.api_key','',False)
        cfg.save()
    except Exception:
        cfg.data=previous
        raise
    return len(changes)+count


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
