# -*- coding: utf-8 -*-
"""本地 DSH Agent 会话只读监视：任务状态转换 + 介入/完成提醒。"""
from __future__ import annotations

import json
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil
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
    _scan_result = QtCore.Signal(object)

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
        self.tools: list[str] = []
        self.providers: dict[str, int] = {}
        self._ext_known: dict[str, str] = {}
        self._worker_mode = False
        self._outbox: list[tuple[str, dict]] = []
        self._scan_result.connect(self._apply_scan)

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

    def _discover_tools(self):
        """主动发现本机可用的 Agent 工具：命令行入口 + 已知配置/数据目录 + 运行中进程。"""
        tools = []
        for label, exe in [("DSH", "dsh"), ("Codex", "codex"), ("Claude Code", "claude"),
                           ("Gemini CLI", "gemini"), ("OpenCode", "opencode"),
                           ("Cursor", "cursor"), ("Windsurf", "windsurf"), ("Aider", "aider")]:
            if shutil.which(exe):
                tools.append(label)
        home = Path.home()
        for label, rel in [("DSH", ".dsh"), ("Codex", ".codex"), ("Claude Code", ".claude"),
                           ("Gemini/Antigravity", ".gemini"), ("GitHub Copilot", ".copilot"),
                           ("Cursor", "AppData/Roaming/Cursor"), ("Windsurf", "AppData/Roaming/Windsurf")]:
            if (home / rel).exists() and label not in tools:
                tools.append(label)
        try:
            for p in psutil.process_iter(["name"]):
                n = (p.info.get("name") or "").lower()
                for key, label in [("deepseek harness", "DSH"), ("codex", "Codex"), ("claude", "Claude Code"),
                                   ("cursor", "Cursor"), ("windsurf", "Windsurf"), ("gemini", "Gemini CLI"),
                                   ("goose", "Goose"), ("ollama", "Ollama"), ("opencode", "OpenCode")]:
                    if key in n and label not in tools:
                        tools.append(label)
        except Exception:  # noqa: BLE001
            pass
        self.tools = tools

    def _codex_rows(self) -> list[dict]:
        """Codex CLI：读取 session_index.jsonl（id / thread_name / updated_at）。"""
        rows = []
        p = Path.home() / ".codex" / "session_index.jsonl"
        try:
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()[-10:]
        except OSError:
            return rows
        for ln in reversed(lines):
            try:
                obj = json.loads(ln)
            except Exception:  # noqa: BLE001
                continue
            sid = str(obj.get("id") or "").strip()
            if not sid:
                continue
            title = str(obj.get("thread_name") or "Codex 会话").strip() or "Codex 会话"
            ts = 0.0
            raw = str(obj.get("updated_at") or "")
            try:
                ts = datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
            except Exception:  # noqa: BLE001
                pass
            if not ts:
                ts = time.time()
            working = time.time() - ts < 600
            rows.append({"sid": "codex:" + sid, "provider": "Codex", "title": title[:80], "cwd": "",
                         "status": "working" if working else "done", "task": title[:120], "pending": 0,
                         "last_turn": 0, "turn_open": working, "updated": ts, "pending_items": []})
        return rows

    @staticmethod
    def _claude_text(content) -> str:
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    return part["text"].strip()
                if isinstance(part, str) and part.strip():
                    return part.strip()
        return ""

    def _claude_rows(self) -> list[dict]:
        """Claude Code：读取 ~/.claude/projects/**/*.jsonl 的最近消息。"""
        rows = []
        root = Path.home() / ".claude" / "projects"
        if not root.exists():
            return rows
        try:
            files = sorted(root.glob("*/*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)[:8]
        except OSError:
            return rows
        for f in files:
            try:
                lines = f.read_text(encoding="utf-8", errors="ignore").splitlines()[-60:]
            except OSError:
                continue
            cwd, task, updated = "", "", f.stat().st_mtime
            for ln in reversed(lines):
                try:
                    obj = json.loads(ln)
                except Exception:  # noqa: BLE001
                    continue
                if not isinstance(obj, dict):
                    continue
                cwd = cwd or str(obj.get("cwd") or "")
                if not task:
                    msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
                    txt = self._claude_text(msg.get("content")) or self._claude_text(obj.get("content"))
                    if txt:
                        task = txt.replace("\n", " ").strip()
                if cwd and task:
                    break
            working = time.time() - updated < 600
            title = Path(cwd).name if cwd else f.stem[:24]
            rows.append({"sid": "claude:" + f.stem, "provider": "Claude Code", "title": title or "Claude Code",
                         "cwd": cwd, "status": "working" if working else "done",
                         "task": (task or "Claude Code 会话")[:120], "pending": 0, "last_turn": 0,
                         "turn_open": working, "updated": updated, "pending_items": []})
        return rows

    def _dsh_rows(self) -> list[dict]:
        extracted = []
        if not self.root.exists():
            return extracted
        files = sorted(self.root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:24]
        for f in files:
            info = self._load(f)
            if info is None:
                continue
            row = self._extract(info)
            if row["status"] == "idle" and not row["title"]:
                continue
            row["provider"] = "DSH"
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
                    self._emit_or_queue("finished", row)
                self._known[row["sid"]] = (row["last_turn"], row["turn_open"])
        return extracted

    def _emit_or_queue(self, kind: str, row: dict):
        if self._worker_mode:
            self._outbox.append((kind, dict(row)))
        elif kind == "finished":
            self.finished.emit(dict(row))
        else:
            self.attention.emit(dict(row))

    def _compute(self):
        """在后台线程完成磁盘 / 进程扫描，不碰任何界面对象。"""
        self._discover_tools()
        dsh = self._dsh_rows()
        codex = self._codex_rows()
        claude = self._claude_rows()
        for r in codex + claude:
            prev = self._ext_known.get(r["sid"])
            if prev == "working" and r["status"] == "done":
                self._emit_or_queue("finished", r)
            self._ext_known[r["sid"]] = r["status"]
        self.providers = {"DSH": len(dsh), "Codex": len(codex), "Claude Code": len(claude)}
        order = {"need": 0, "working": 1, "done": 2, "idle": 3}
        selected = []
        for rows in (dsh, codex, claude):
            rows.sort(key=lambda r: (order.get(r["status"], 9), -r["updated"]))
            selected.extend(rows[:4])
        selected.sort(key=lambda r: (order.get(r["status"], 9), -r["updated"]))
        return self.tools, self.providers, selected[:12], list(self._outbox)

    def _apply_scan(self, result):
        tools, providers, tasks, outbox = result
        self.tools = list(tools or [])
        self.providers = dict(providers or {})
        self._emit_tasks(list(tasks or []))
        for kind, row in outbox or []:
            try:
                if kind == "finished":
                    self.finished.emit(dict(row))
                else:
                    self.attention.emit(dict(row))
            except Exception:  # noqa: BLE001
                pass
        self._busy = False

    def _scan_thread(self):
        try:
            self._worker_mode = True
            self._outbox = []
            result = self._compute()
        except Exception:  # noqa: BLE001
            result = (self.tools, self.providers, [], [])
        finally:
            self._worker_mode = False
        self._scan_result.emit(result)

    def scan(self):
        """非阻塞扫描：磁盘 / psutil 读取放到后台线程，结果回到主线程更新界面。"""
        if self._busy or not cfg.get("agents.enabled", True):
            return
        self._busy = True
        threading.Thread(target=self._scan_thread, name="lumaisle-agent-scan", daemon=True).start()

    def scan_sync(self):
        """同步扫描（测试 / 命令行用）。"""
        if self._busy or not cfg.get("agents.enabled", True):
            return
        self._busy = True
        self._worker_mode = False
        try:
            result = self._compute()
        finally:
            self._busy = False
        self._apply_scan(result)

    def _notify_need(self, row: dict):
        fp = f"{row['pending']}:{row['task'][:80]}"
        if self._notified.get(row["sid"]) == fp:
            return
        self._notified[row["sid"]] = fp
        self._emit_or_queue("attention", row)

    def _emit_tasks(self, items: list[dict]):
        sig = "|".join(f"{i['sid']}:{i['status']}:{i['pending']}:{i['task'][:40]}" for i in items)
        if sig != self._sig:
            self._sig = sig
            self.changed.emit([{k: v for k, v in i.items() if k != "rows"} for i in items])
