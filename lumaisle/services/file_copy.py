"""只跟踪用户从文件暂存区发起的复制。禁止覆盖、移动原文件。"""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import time

from PySide6 import QtCore
from ..core.bg import run_bg


class FileCopy(QtCore.QObject):
    progress = QtCore.Signal(object)
    completed = QtCore.Signal(str, bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy=False

    @staticmethod
    def copy(source, destination, report):
        # Windows 负责复制数据、时间与文件属性。回调只传输计数，不读取文件内容。
        tick = c.WINFUNCTYPE(w.DWORD,c.c_longlong,c.c_longlong,c.c_longlong,c.c_longlong,
                             w.DWORD,w.DWORD,w.HANDLE,w.HANDLE,c.c_void_p)
        start = last = time.monotonic()
        @tick
        def update(total,done,*_):
            nonlocal last
            now = time.monotonic()
            if total and now-last >= .25:
                last = now
                report((done,total,done/max(.01,now-start)))
            return 0
        fn = c.WinDLL('kernel32',use_last_error=True).CopyFileExW
        fn.argtypes = [w.LPCWSTR,w.LPCWSTR,tick,c.c_void_p,c.POINTER(w.BOOL),w.DWORD]
        fn.restype = w.BOOL
        if not fn(str(source),str(destination),update,None,None,1):  # COPY_FILE_FAIL_IF_EXISTS
            code=c.get_last_error()
            if code in (80,183):
                return False,'目标已存在，未覆盖文件。'
            return False,f'复制失败 · Windows 错误 {code}'
        return True,'已复制到所选目录'

    def start(self,source,folder):
        if self.busy:
            return False
        destination=Path(folder)/Path(source).name
        self.busy=True
        def finish(result):
            self.busy=False
            self.completed.emit(str(destination),*result)
        run_bg(self.copy,source,destination,self.progress.emit,on_done=finish,
               on_error=lambda _:finish((False,'复制失败，请检查文件与目标目录。')))
        return True
