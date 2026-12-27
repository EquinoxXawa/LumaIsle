# -*- coding: utf-8 -*-
"""本地 DSH Agent 会话只读监视：任务状态转换 + 介入/完成提醒。"""
from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6 import QtCore

from ..core.config import cfg


def _val(rows: dict, key: str, default=None):
    item = rows.get(key)
    if isinstance(item, dict) and "val" in item:
        return item.get("val", default)
    return default


def _text(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("text", "question", "prompt", "title", "label", "message", "summary"):
            v = value.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""
    return ""


class AgentWatchService(QtCore.QObject):
    changed = QtCore.Signal(list)
    attention = QtCore.Signal(dict)
    finished = QtCore.Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root = Path.home() / ".dsh" / "storages" / "session_projcache" / "sessions"
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.scan)
        self._cache: dict[str, tuple[int, dict | None]] = {}
        self._known: dict[str, tuple[int, bool]] = {}
        self._notified: dict[str, str] = {}
        self._sig = ""
        self._busy = False

    def start(self):
        if not cfg.get("agents.enabled", True):
            return
        sec = max(2, int(cfg.get("agents.interval_s", 4) or 4))
        self._timer.start(sec * 1000)
        QtCore.QTimer.singleShot(2800, self.scan)

    def stop(self):
        self._timer.stop()

    def _load(self, path: Path):
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            return None
        cached = self._cache.get(path.name)
        if cached and cached[0] == mtime:
            return cached[1]
        data = None
        try:
            rows = json.loads(path.read_text(encoding="utf-8")).get("record", {}).get("rows", {})
            meta = _val(rows, "sessionListMetadata", {}) or {}
            if not meta.get("blank"):
                data = {"path": str(path), "sid": path.stem, "rows": rows,
                        "mtime": time.time(), "mtime_ns": mtime}
        except Exception:  # noqa: BLE001
            data = None
        self._cache[path.name] = (mtime, data)
        return data

    def _extract(self, info: dict) -> dict:
        rows = info["rows"]
        title = _val(rows, "title") or "未命名 Agent"
        cwd = str(_val(rows, "workingDirectory") or "")
        state = _val(rows, "approvalState", {}) or {}
        turn_open = bool(state.get("turnOpen"))
        tb = _val(rows, "turnBoundary", {}) or {}
        last_turn = int(tb.get("lastTurn") or 0)
        outline = ((_val(rows, "turnOutline", {}) or {}).get("turns") or [])
        last = outline[-1] if outline and isinstance(outline[-1], dict) else {}
        prompt = _text(last.get("prompt"))
        response = _text(last.get("response"))
        q = ((_val(rows, "userQuestions", {}) or {}).get("questions") or {})
        active_q = list(q.get("active") or [])
        inbox = _val(rows, "inbox", {}) or {}
        claims = ((inbox.get("claim") or {}).get("pending") or [])
        pending_items = []
        for item in active_q:
            pending_items.append({"kind": "question", "text": _text(item) or "等待你的回答"})
        for item in claims:
            pending_items.append({"kind": "claim", "text": _text(item) or "等待你的确认"})
        pending = len(pending_items)
        if pending:
            status = "need"
            task = pending_items[0]["text"][:120]
        elif turn_open:
            status = "working"
            task = prompt[:120] or "正在执行任务"
        elif last_turn > 0:
            status = "done"
            task = (response or prompt or "任务已完成").replace("\n", " ")[:120]
        else:
            status = "idle"
            task = "空闲"
        return {"sid": info["sid"], "title": str(title), "cwd": cwd, "status": status,
                "task": task, "pending": pending, "last_turn": last_turn,
                "turn_open": turn_open, "updated": info["mtime"],
                "pending_items": pending_items}

    def scan(self):
        if self._busy or not cfg.get("agents.enabled", True):
            return
        if not self.root.exists():
            self._emit_tasks([])
            return
        self._busy = True
        try:
            files = sorted(self.root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:24]
            extracted = []
            for f in files:
                info = self._load(f)
                if info is None:
                    continue
                row = self._extract(info)
                if row["status"] == "idle" and not row["title"]:
                    continue
                extracted.append(row)
                prev = self._known.get(row["sid"])
                if prev is None:
                    self._known[row["sid"]] = (row["last_turn"], row["turn_open"])
                    if row["pending"]:
                        self._notify_need(row)
                else:
                    prev_turn, prev_open = prev
                    if row["pending"]:
                        self._notify_need(row)
                    else:
                        self._notified.pop(row["sid"], None)
                    if (prev_open and not row["turn_open"] and row["last_turn"] >= prev_turn) or (
                            row["last_turn"] > prev_turn and not row["turn_open"] and row["last_turn"] > 0):
                        self.finished.emit(dict(row))
                    self._known[row["sid"]] = (row["last_turn"], row["turn_open"])
            order = {"need": 0, "working": 1, "done": 2, "idle": 3}
            extracted.sort(key=lambda r: (order.get(r["status"], 9), -r["updated"]))
            self._emit_tasks(extracted[:8])
        finally:
            self._busy = False

    def _notify_need(self, row: dict):
        fp = f"{row['pending']}:{row['task'][:80]}"
        if self._notified.get(row["sid"]) == fp:
            return
        self._notified[row["sid"]] = fp
        self.attention.emit(dict(row))

    def _emit_tasks(self, items: list[dict]):
        sig = "|".join(f"{i['sid']}:{i['status']}:{i['pending']}:{i['task'][:40]}" for i in items)
        if sig != self._sig:
            self._sig = sig
            self.changed.emit([{k: v for k, v in i.items() if k != "rows"} for i in items])
