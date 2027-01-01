"""主进程守卫。早于可覆盖补丁导入；锁由 Windows 在进程结束时回收。"""
from __future__ import annotations
import ctypes
import json
import os
from pathlib import Path
import time

started = time.perf_counter()
_handle = None
_pending = None
recovery = ''


def acquire(name=r'Local\LumaIsle.Desktop.2'):
    global _handle
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    create = k.CreateMutexW
    create.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    create.restype = ctypes.c_void_p
    ctypes.set_last_error(0)
    h = create(None, False, name)
    error = ctypes.get_last_error()
    if not h:
        raise ctypes.WinError(error)
    if error == 183:
        k.CloseHandle(ctypes.c_void_p(h))
        return False
    _handle = h
    return True


def allow_patch(folder, version):
    global _pending, recovery
    if not version:
        return True
    marker = Path(folder)/'boot-health.json'
    try:
        record = json.loads(marker.read_text(encoding='utf8'))
        failures = int(record['attempts']) if record['version'] == version else 0
    except (OSError, ValueError, TypeError, KeyError):
        failures = 0
    if failures >= 2:
        recovery = '已跳过连续两次未能完成启动的热修复，使用内置版本。'
        return False
    try:
        tmp = marker.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(version=version, attempts=failures+1)), encoding='utf8')
        os.replace(tmp, marker)
        _pending = marker, version
    except OSError:
        recovery = '启动诊断目录不可写，本次使用内置版本。'
        return False
    return True


def healthy():
    global _pending
    if _pending:
        marker, version = _pending
        try:
            tmp = marker.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(version=version, attempts=0)), encoding='utf8')
            os.replace(tmp, marker)
            _pending = None
        except OSError:
            pass
