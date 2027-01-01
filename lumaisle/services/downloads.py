"""按实际保存路径跟踪下载；默认和指定目录提供无临时后缀的兼容模式。"""
from __future__ import annotations

from collections import deque
import os
import stat as filemode
import time

from PySide6 import QtCore

from ..core.bg import run_bg
from ..core.config import cfg
from .download_events import NameWatch, SUFFIXES, downloads_folder, fixed_roots


def _key(path):
    return os.path.normcase(os.path.normpath(path))


def extra_folders():
    folders = cfg.get('downloads.folders', [])
    if not isinstance(folders, list):
        return []
    return [s for s in folders if isinstance(s, str) and os.path.isabs(s)][:12]


class DownloadService(QtCore.QObject):
    updated = QtCore.Signal(list, list)
    finished = QtCore.Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dir = downloads_folder()
        self.active: list[dict] = []
        self.history: list[dict] = []
        self._generation = 0
        self._busy = False
        self._watches = {}
        self._timer = QtCore.QTimer(self, interval=1000)
        self._timer.timeout.connect(self._scan)
        self._reset()

    def _reset(self):
        self._events = deque(maxlen=2048)
        self._paths = {}
        self._final = {}
        self._known = set()
        self._sizes = {}
        self._cands = {}
        self._seeded = False
        self._last = time.monotonic()
        self._auto = cfg.get('downloads.auto', True)
        self._check_drives = 0
        self._index = {}

    def start(self):
        if self._timer.isActive():
            return
        self._generation += 1
        self._reset()
        self._timer.start()
        self._scan()

    def stop(self):
        self._generation += 1
        self._timer.stop()
        self._busy = False
        for watch in self._watches.values():
            watch.stop.set()
        self._watches.clear()

    @property
    def status(self):
        if not cfg.get('downloads.auto', True):
            return '仅系统下载目录与附加目录'
        roots = [root[:2] for root, w in self._watches.items() if w.ready.is_set()]
        return '自动识别 · ' + '  '.join(roots) if roots else '暂无可用盘符 · 仍监听指定目录'

    def reconfigure(self):
        if self._timer.isActive():
            # 调整附加目录不应遗失其他盘上已经进行中的下载。
            auto = cfg.get('downloads.auto', True)
            if auto != self._auto:
                self.stop()
                self.start()
            else:
                self._index = {}
                self._generation += 1
                self._busy = False
                self._scan()

    def _refresh_drives(self):
        roots = fixed_roots() if cfg.get('downloads.auto', True) else []
        for root, watch in list(self._watches.items()):
            if root not in roots or not watch.thread.is_alive():
                watch.stop.set()
                del self._watches[root]
        for root in roots:
            if root not in self._watches:
                self._watches[root] = NameWatch(root, self._events.append)

    def _drain(self, now):
        for _ in range(len(self._events)):
            action, path, dest = self._events.popleft()
            key = _key(path)
            if action == 'add':
                if len(self._paths) >= 512:
                    self._paths.pop(next(iter(self._paths)))
                self._paths[key] = path
            else:
                self._paths.pop(key, None)
                if action == 'finish' and not dest.lower().endswith(('.tmp', '.aria2', '.td.cfg', '.downloadinfo')):
                    key = _key(dest)
                    self._final[key] = (dest, now + 15)
                    self._cands.pop(key, None)

    @staticmethod
    def _snapshot(folder):
        rows = []
        with os.scandir(folder) as entries:
            for entry in entries:
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    stat = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                rows.append((entry.name, entry.path, stat.st_size, stat.st_mtime_ns))
        return rows

    @classmethod
    def _collect(cls, folders, paths, index, pending):
        # 只枚举用户指定的目录，不递归。盘符事件只 stat 已匹配的下载文件。
        # 历史文件名的比较也在后台完成。目录时间戳未变化时只追踪活跃文件。
        snapshots, matched = dict(index), {}
        for folder in folders:
            key = _key(folder)
            old = index.get(key)
            try:
                stamp = os.stat(folder).st_mtime_ns
                if old and stamp == old[0] and time.monotonic()-old[1] < 30:
                    paths.extend(old[3])
                    paths.extend(value[3] for value in pending.values() if _key(os.path.dirname(value[3])) == key)
                    continue
                rows = cls._snapshot(folder)
            except OSError:
                continue
            known, partials = set(), []
            for row in rows:
                name, path = row[:2]
                k = _key(path)
                known.add(k)
                if name.lower().endswith(SUFFIXES):
                    partials.append(path)
                elif not (old and k not in old[2]) and k not in pending:
                    continue
                matched[k] = row
            snapshots[key] = stamp, time.monotonic(), known, partials
        for path in paths:
            try:
                stat = os.stat(path, follow_symlinks=False)
                if not filemode.S_ISREG(stat.st_mode):
                    continue
            except OSError:
                continue
            matched[_key(path)] = (os.path.basename(path), path, stat.st_size, stat.st_mtime_ns)
        return snapshots, matched

    def _scan(self):
        if self._busy:
            return
        now = time.monotonic()
        if now >= self._check_drives:
            self._refresh_drives()
            self._check_drives = now + 30
        self._drain(now)
        self._busy = True
        generation = self._generation
        folders = [self.dir, *extra_folders()]
        paths = [*self._paths.values(), *(v[0] for v in self._final.values())]

        def done(result):
            if generation != self._generation:
                return
            self._busy = False
            if result is None:
                return
            self._index, matched = result
            now = time.monotonic()
            for key in list(self._paths):
                if key not in matched:
                    self._paths.pop(key)
            for key, (_, until) in list(self._final.items()):
                if now > until and key not in matched:
                    self._final.pop(key)
            self._apply(matched.values(), now)

        run_bg(self._collect, folders, paths, self._index, self._cands, on_done=done, on_error=lambda _: done(None))

    def _apply(self, rows, now):
        dt = max(.2, now - self._last)
        self._last = now
        active, completed = [], []
        known, sizes, pending = set(), {}, {}
        for name, path, size, mtime in rows:
            key = _key(path)
            if name.lower().endswith(SUFFIXES):
                speed = max(0., (size - self._sizes.get(key, size)) / dt)
                sizes[key] = size
                label = os.path.splitext(name)[0] or name
                active.append(dict(name=label, path=path, size=size, speed=speed))
                continue
            if name.lower().endswith(('.tmp', '.aria2', '.td.cfg', '.downloadinfo')):
                continue
            known.add(key)
            previous = self._cands.get(key)
            if key not in self._final and (not self._seeded or (key in self._known and previous is None)):
                continue
            if not previous or (size, mtime) != previous[:2]:
                pending[key] = (size, mtime, now, path)
            elif now - previous[2] < 1.2:
                pending[key] = previous
            else:
                self._final.pop(key, None)
                completed.append(dict(name=name, path=path, size=size, time=time.time()))
            if key in pending and key in self._final:
                # 最终文件正在落盘，保留任务直到稳定；不把它当作零速的下载。
                active.append(dict(name=name, path=path, size=size, speed=0., settling=True))
        self._seeded = True
        self._known, self._sizes, self._cands = known, sizes, pending
        active.sort(key=lambda row: row['path'])
        if active != self.active or completed:
            self.active = active
            fresh = {_key(row['path']) for row in completed}
            self.history = (completed + [r for r in self.history if _key(r['path']) not in fresh])[:8]
            self.updated.emit(list(active), list(self.history))
        for item in completed:
            self.finished.emit(item)
