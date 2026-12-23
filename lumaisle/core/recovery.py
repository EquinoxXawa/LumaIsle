# -*- coding: utf-8 -*-
"""异常退出恢复：确保系统任务栏/桌面壳层不会被遗留的隐藏状态卡住。"""
from __future__ import annotations

import atexit
import ctypes
import faulthandler
import logging
import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

_u32 = ctypes.windll.user32
_LOG = Path(__file__).resolve().parents[2] / "data" / "crash.log"
_fh = None


def restore_system_state():
    """恢复 Windows 任务栏/Explorer 窗口状态（幂等、绝不抛异常）。"""
    try:
        h = _u32.FindWindowW("Shell_TrayWnd", None)
        if h:
            _u32.ShowWindow(h, 5)
    except Exception:
        pass
    try:
        proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def cb(hwnd, _):
            b = ctypes.create_unicode_buffer(64)
            _u32.GetClassNameW(hwnd, b, 64)
            if b.value == "Shell_SecondaryTrayWnd":
                _u32.ShowWindow(hwnd, 5)
            return True

        _u32.EnumWindows(proc(cb), 0)
    except Exception:
        pass


def _write_crash(kind: str, text: str):
    try:
        _LOG.parent.mkdir(parents=True, exist_ok=True)
        with _LOG.open("a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] {kind}\n{text}\n")
    except Exception:
        pass


def _sys_hook(tp, value, tb):
    _write_crash("uncaught exception", "".join(traceback.format_exception(tp, value, tb)))
    restore_system_state()
    sys.__excepthook__(tp, value, tb)


def _thread_hook(args):
    _write_crash("thread exception", "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
    restore_system_state()


def install_recovery():
    global _fh
    try:
        logging.basicConfig(level=logging.WARNING)
        _LOG.parent.mkdir(parents=True, exist_ok=True)
        if _fh is None:
            _fh = _LOG.open("a", encoding="utf-8", buffering=1)
            faulthandler.enable(_fh, all_threads=True)
        sys.excepthook = _sys_hook
        threading.excepthook = _thread_hook
        atexit.register(restore_system_state)
    except Exception:
        pass
