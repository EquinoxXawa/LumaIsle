# -*- coding: utf-8 -*-
"""下载目录监听：显示正在下载的文件，并在新文件下载完成时提醒。"""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6 import QtCore

_TEMP_EXT = {".crdownload", ".part", ".download", ".partial", ".tmp"}


class DownloadService(QtCore.QObject):
    updated = QtCore.Signal(list, list)
    finished = QtCore.Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dir = Path.home() / "Downloads"
        self.active: list[dict] = []
        self.history: list[dict] = []
        self._known: set[str] = set()
        self._sizes: dict[str, int] = {}
        self._cands: dict[str, dict] = {}
        self._last = time.monotonic()
        self._timer = QtCore.QTimer(self, interval=1500)
        self._timer.timeout.connect(self._scan)

    def start(self):
        self._known = set()
        try:
            for e in os.scandir(self.dir):
                if e.is_file():
                    self._known.add(e.name)
        except OSError:
            pass
        self._last = time.monotonic()
        self._timer.start()

    def stop(self):
        self._timer.stop()

    def _scan(self):
        now = time.monotonic()
        dt = max(0.2, now - self._last)
        self._last = now
        active: list[dict] = []
        present: set[str] = set()
        changed = False
        try:
            entries = [e for e in os.scandir(self.dir) if e.is_file()]
        except OSError:
            entries = []
        for e in entries:
            present.add(e.name)
            ext = Path(e.name).suffix.lower()
            try:
                st = e.stat()
            except OSError:
                continue
            if ext in _TEMP_EXT:
                prev = self._sizes.get(e.path)
                speed = max(0.0, (st.st_size - prev) / dt) if prev is not None else 0.0
                self._sizes[e.path] = st.st_size
                active.append({"name": e.name, "path": e.path, "size": st.st_size, "speed": speed})
                continue
            if e.name not in self._known:
                self._known.add(e.name)
                self._cands[e.path] = {"path": e.path, "name": e.name, "size": st.st_size,
                                       "mtime": st.st_mtime, "first": now}
                changed = True
                continue
            c = self._cands.get(e.path)
            if c is None:
                continue
            if st.st_size != c["size"] or st.st_mtime != c["mtime"]:
                c.update(size=st.st_size, mtime=st.st_mtime, first=now)
                continue
            if now - c["first"] >= 1.2:
                item = {"name": e.name, "path": e.path, "size": st.st_size, "time": time.time()}
                self.history.insert(0, item)
                self.history = self.history[:8]
                self._cands.pop(e.path, None)
                changed = True
                self.finished.emit(item)
        for path in list(self._cands):
            if not os.path.exists(path):
                self._cands.pop(path, None)
        for path in list(self._sizes):
            if not os.path.exists(path):
                self._sizes.pop(path, None)
        if active != self.active or changed or True:
            self.active = active
            self.updated.emit(list(active), list(self.history))
