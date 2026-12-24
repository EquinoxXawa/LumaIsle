# -*- coding: utf-8 -*-
"""异常退出恢复与诊断：崩溃日志轮转、Qt 警告记录、系统壳层恢复。"""
from __future__ import annotations

import atexit
import ctypes
import faulthandler
import logging
import logging.handlers
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

_u32 = ctypes.windll.user32
_LOG = Path(__file__).resolve().parents[2] / "data" / "crash.log"
_APP_LOG = _LOG.with_name("app.log")
_LOG_MAX_BYTES = 384 * 1024
_fh = None
_lock = threading.RLock()
_qt_installed = False
_last_qt_msg = ""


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


def _rotate_if_needed(force_reopen: bool = False):
    """只保留一份旧崩溃日志，防止日志无限增长。"""
    global _fh
    try:
        if not _LOG.exists() or _LOG.stat().st_size <= _LOG_MAX_BYTES:
            return
    except Exception:
        return
    with _lock:
        try:
            if _fh is not None:
                try:
                    faulthandler.disable()
                except Exception:
                    pass
                try:
                    _fh.close()
                except Exception:
                    pass
                _fh = None
            old = _LOG.with_name("crash.log.1")
            try:
                old.unlink(missing_ok=True)
            except Exception:
                pass
            _LOG.replace(old)
            _fh = _LOG.open("a", encoding="utf-8", buffering=1)
            try:
                faulthandler.enable(_fh, all_threads=True)
            except Exception:
                pass
        except Exception:
            pass


def _write_crash(kind: str, text: str):
    global _fh
    try:
        with _lock:
            _LOG.parent.mkdir(parents=True, exist_ok=True)
            try:
                if _LOG.exists() and _LOG.stat().st_size > _LOG_MAX_BYTES and _fh is None:
                    _LOG.replace(_LOG.with_name("crash.log.1"))
            except Exception:
                pass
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


def _qt_handler(mode, context, message):
    """记录 Qt 警告/严重错误，避免 Qt 异常静默丢失。"""
    global _last_qt_msg
    try:
        text = str(message or "")
        if not text or text == _last_qt_msg:
            return
        # 仅记录 Warning / Critical / Fatal（qt.core.QtMsgType 的数值为 1..3）
        try:
            level = int(mode)
        except Exception:
            level = 0
        if level not in (1, 2, 3):
            return
        _last_qt_msg = text
        with _lock:
            try:
                if _LOG.exists() and _LOG.stat().st_size > _LOG_MAX_BYTES:
                    _LOG.replace(_LOG.with_name("crash.log.1"))
            except Exception:
                pass
            with _LOG.open("a", encoding="utf-8") as f:
                f.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] qt level={level}\n{text[:4000]}\n")
    except Exception:
        pass


def install_recovery():
    global _fh, _qt_installed
    try:
        _LOG.parent.mkdir(parents=True, exist_ok=True)
        _rotate_if_needed()
        if _fh is None:
            _fh = _LOG.open("a", encoding="utf-8", buffering=1)
            faulthandler.enable(_fh, all_threads=True)
        root = logging.getLogger()
        if not any(isinstance(h, logging.handlers.RotatingFileHandler) for h in root.handlers):
            handler = logging.handlers.RotatingFileHandler(
                str(_APP_LOG), maxBytes=512_000, backupCount=2, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
            root.addHandler(handler)
            root.setLevel(logging.WARNING)
        sys.excepthook = _sys_hook
        threading.excepthook = _thread_hook
        atexit.register(restore_system_state)
        if not _qt_installed:
            try:
                from PySide6 import QtCore
                QtCore.qInstallMessageHandler(_qt_handler)
                _qt_installed = True
            except Exception:
                pass
    except Exception:
        pass
