"""Windows 下载文件名事件。仅订阅名称，不扫描磁盘，不访问浏览器数据库。"""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import struct
import threading
import winreg

# 不含 .tmp；普通软件创建的临时文件不是下载。仅匹配有最终重命名的格式。
SUFFIXES = ('.crdownload', '.part', '.partial', '.download', '.opdownload', '.td', '.!qb')


def downloads_folder():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
            value = winreg.QueryValueEx(key, '{374DE290-123F-4565-9164-39C4925E467B}')[0]
            return Path(os.path.expandvars(value))
    except OSError:
        return Path.home() / 'Downloads'


def changes(data, root):
    """同一通知内相邻的 OLD/NEW 才能配对；删除、取消、移出监控范围不是完成。"""
    offset = 0
    old = None
    while offset + 12 <= len(data):
        step, action, length = struct.unpack_from('<III', data, offset)
        start = offset + 12
        if length % 2 or start + length > len(data):
            break
        name = data[start:start + length].decode('utf-16-le', 'surrogatepass')
        temp = name.lower().endswith(SUFFIXES)
        if action == 5 and old:
            yield ('drop' if temp else 'finish', old, os.path.join(root, name))
        if temp and action in (1, 5):
            yield 'add', os.path.join(root, name), None
        elif temp and action == 2:
            yield 'drop', os.path.join(root, name), None
        old = os.path.join(root, name) if temp and action == 4 else None
        if not step or step < 12 + length:
            break
        offset += step


class _Overlapped(c.Structure):
    _fields_ = [('internal', c.c_size_t), ('high', c.c_size_t), ('offset', w.DWORD),
                ('offset_high', w.DWORD), ('event', w.HANDLE)]


_kernel = c.WinDLL('kernel32', use_last_error=True)


def _api(name, result, *args):
    fn = getattr(_kernel, name)
    fn.restype, fn.argtypes = result, args
    return fn


_open = _api('CreateFileW', w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
_event = _api('CreateEventW', w.HANDLE, c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR)
_read = _api('ReadDirectoryChangesW', w.BOOL, w.HANDLE, c.c_void_p, w.DWORD, w.BOOL, w.DWORD,
             c.c_void_p, c.POINTER(_Overlapped), c.c_void_p)
_result = _api('GetOverlappedResult', w.BOOL, w.HANDLE, c.POINTER(_Overlapped), c.POINTER(w.DWORD), w.BOOL)
_cancel = _api('CancelIoEx', w.BOOL, w.HANDLE, c.POINTER(_Overlapped))
_wait = _api('WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)
_close = _api('CloseHandle', w.BOOL, w.HANDLE)


def fixed_roots():
    mask = _kernel.GetLogicalDrives()
    drives = (chr(65+i) + ':\\' for i in range(26) if mask & (1 << i))
    return [d for d in drives if _kernel.GetDriveTypeW(d) == 3]


class NameWatch:
    """每个本地固定盘一个阻塞等待线程；取消时等内核释放缓冲区后再销毁句柄。"""
    def __init__(self, root, emit):
        self.root, self.emit = root, emit
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name='download-names')
        self.thread.start()

    def _run(self):
        # FILE_LIST_DIRECTORY, 共享读写删除, OPEN_EXISTING, OVERLAPPED | BACKUP_SEMANTICS
        handle = _open(self.root, 1, 7, None, 3, 0x42000000, None)
        if handle == c.c_void_p(-1).value:
            return
        event = _event(None, True, False, None)
        try:
            if not event:
                return
            buffer = c.create_string_buffer(65536)
            count = w.DWORD()
            while not self.stop.is_set():
                op = _Overlapped(event=event)
                if not _read(handle, buffer, len(buffer), True, 1, None, c.byref(op), None):
                    break
                self.ready.set()
                while not self.stop.is_set() and _wait(event, 500) == 258:
                    pass
                if self.stop.is_set():
                    _cancel(handle, c.byref(op))
                if not _result(handle, c.byref(op), c.byref(count), True) or self.stop.is_set():
                    break
                if count.value:
                    for change in changes(buffer[:count.value], self.root):
                        self.emit(change)
        finally:
            self.ready.clear()
            if event:
                _close(event)
            _close(handle)
