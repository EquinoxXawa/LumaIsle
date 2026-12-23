# -*- coding: utf-8 -*-
"""禁用 comtypes 指针的隐式跨线程 Release，彻底避免 COM 终结器导致进程崩溃。

Windows 的 COM 接口指针与创建它的线程/套间绑定；Python GC 可能在任意线程回收对象，
此时 comtypes 的 __del__ 调用 Release 会触发 access violation。LumaIsle 的 COM 对象
数量很少且生命周期长（音量/表计），让进程退出时由系统统一回收即可；代价只是极少量
引用计数在退出前不释放，远低于让进程随机闪退的风险。
"""
from __future__ import annotations

import queue
import threading
import traceback

_MAIN_TID = threading.main_thread().ident
_QUEUE: "queue.SimpleQueue" = queue.SimpleQueue()
_INSTALLED = False


def install() -> None:
    """在导入 pycaw / comtypes 指针之前（主线程早期）调用一次。"""
    global _INSTALLED
    if _INSTALLED:
        return
    try:
        import comtypes  # noqa: F401
        from comtypes._post_coinit.unknwn import _compointer_base
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_APARTMENTTHREADED)
        except Exception:
            pass
    except Exception:
        return

    def _safe_del(self):
        # 故意不调用 Release：指针所属套间可能不是当前线程，任何跨线程/GC 线程
        # 的 COM Release 都可能导致原生崩溃。进程退出时系统会回收 COM 引用。
        return

    try:
        _compointer_base.__del__ = _safe_del
        _INSTALLED = True
    except Exception:
        pass


def drain() -> None:
    """由主线程定时调用，释放工作线程中被 GC 的 COM 指针。"""
    for _ in range(256):
        try:
            ptr = _QUEUE.get_nowait()
        except Exception:
            return
        try:
            if ptr:
                ptr.Release()
        except Exception:
            traceback.print_exc()
