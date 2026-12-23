# -*- coding: utf-8 -*-
"""文件暂存区与工作中转箱（本地 JSON 持久化，不包含剪贴板历史）。"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from PySide6 import QtCore

_PATH = Path(__file__).resolve().parents[2] / "data" / "stash.json"


class StashService(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.files: list[str] = []
        self.notes: list[dict] = []
        self._load()

    def _load(self):
        try:
            data = json.loads(_PATH.read_text(encoding="utf-8"))
            self.files = [p for p in data.get("files", []) if isinstance(p, str) and os.path.exists(p)]
            self.notes = [n for n in data.get("notes", []) if isinstance(n, dict) and n.get("text")]
        except Exception:
            self.files, self.notes = [], []

    def _save(self):
        try:
            _PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = _PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps({"files": self.files, "notes": self.notes}, ensure_ascii=False, indent=2),
                           encoding="utf-8")
            os.replace(tmp, _PATH)
        except Exception:
            pass

    def add_files(self, paths) -> list[str]:
        added = []
        for p in paths or []:
            try:
                path = os.path.abspath(os.fspath(p))
            except Exception:
                continue
            if os.path.isfile(path) and path not in self.files:
                self.files.append(path)
                added.append(path)
        if added:
            self._save()
            self.changed.emit()
        return added

    def remove_file(self, path: str):
        if path in self.files:
            self.files.remove(path)
            self._save()
            self.changed.emit()

    def clear_files(self):
        if self.files:
            self.files = []
            self._save()
            self.changed.emit()

    def add_note(self, text: str):
        text = (text or "").strip()
        if not text:
            return None
        item = {"id": uuid.uuid4().hex, "text": text, "time": time.time()}
        self.notes.insert(0, item)
        self.notes = self.notes[:200]
        self._save()
        self.changed.emit()
        return item

    def remove_note(self, iid: str):
        n = len(self.notes)
        self.notes = [x for x in self.notes if x.get("id") != iid]
        if len(self.notes) != n:
            self._save()
            self.changed.emit()

    def clear_notes(self):
        if self.notes:
            self.notes = []
            self._save()
            self.changed.emit()
