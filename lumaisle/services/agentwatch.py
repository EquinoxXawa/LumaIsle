# -*- coding: utf-8 -*-
"""本地 DSH、Codex 与 Claude Code 会话只读监视：任务状态转换 + 介入/完成提醒。"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path

import psutil
from PySide6 import QtCore

from ..core.config import cfg
from .session_events import EventTail, codex_signal, claude_signal, codex_titles, recent_files, session_id, result_excerpt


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
        self._sig = None
        self._results = {}
        self._busy = False
        self.tools: list[str] = []
        self._next_inventory = 0.0
        self.providers: dict[str, int] = {}
        self.codex_root = Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')
        self.claude_root = Path.home()/'.claude'/'projects'
        self._tails = {}
        self._seen_events = {}
        self._started_at = time.time()
        self._baseline = set()
        self._previous = {}
        self._stopped = False
        self._worker_mode = False
        self._outbox: list[tuple[str, dict]] = []
        self._scan_result.connect(self._apply_scan)

    def start(self):
        if not cfg.get("agents.enabled", True):
            return
        self._stopped = False
        sec = max(2, int(cfg.get("agents.interval_s", 4) or 4))
        self._timer.start(sec * 1000)
        QtCore.QTimer.singleShot(250, self.scan)

    def stop(self):
        self._stopped = True
        self._sig = None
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
                        "mtime": mtime / 1e9, "mtime_ns": mtime}
        except (ValueError, OSError, AttributeError, TypeError):
            return cached[1] if cached else None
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
                "result": result_excerpt(response if status == "done" else task if pending else ""),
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

    def _event_rows(self, root, pattern, provider, parser, titles):
        """只读真实轮次；索引时间仅用于排序，不能代表任务完成。"""
        rows, paths = {}, set()
        first = provider not in self._baseline
        for path, st in recent_files(root, pattern):
            paths.add(path)
            try:
                sid = session_id(path) if provider == 'Codex' else path.stem
                if not sid or sid in rows:
                    continue
                tail = self._tails.setdefault(path, EventTail())
                fresh = tail.stamp is None
                events = tail.update(path, st, parser)
            except OSError:
                continue
            cwd = tail.current.cwd if tail.current else ''
            title = titles.get(sid, ('', 0))[0] or (Path(cwd).name if cwd else '') or (provider+' · '+sid[:8])
            key = ('codex:' if provider == 'Codex' else 'claude:') + sid

            def make_row(event):
                state = event.status if event else 'idle'
                label = event.label if event else '暂无轮次状态'
                if state in ('working', 'need') and time.time()-st.st_mtime > 12*3600:
                    state, label = 'idle', '长时间无更新，未收到结束事件'
                pending = int(state == 'need')
                return dict(sid=key, provider=provider, title=title, cwd=cwd, status=state,
                            task=label, pending=pending, last_turn=0, turn_open=state in ('working', 'need'),
                            updated=event.when if event and event.when else st.st_mtime,
                            turn_id=event.token if event else '', pending_items=[],
                            result=event.result if event else '', duration_ms=event.duration_ms if event else None)

            rows[sid] = make_row(tail.current)
            for event in events:
                if event.status not in ('done', 'need'):
                    continue
                signature = (key, event.status, event.token or event.when or st.st_mtime_ns)
                if signature in self._seen_events:
                    continue
                self._seen_events[signature] = True
                if len(self._seen_events) > 1024:
                    self._seen_events.pop(next(iter(self._seen_events)))
                row = make_row(event)
                if event.status == 'need':
                    if event == tail.current and row['status'] == 'need':
                        self._emit_or_queue('attention', row)
                elif not fresh or (not first and (event.when or st.st_mtime) > self._started_at):
                    self._emit_or_queue('finished', row)
        self._baseline.add(provider)
        for path in list(self._tails):
            if root in path.parents and path not in paths:
                self._tails.pop(path)
        return list(rows.values())

    def _codex_rows(self) -> list[dict]:
        root = self.codex_root
        titles = codex_titles(root)
        rows = self._event_rows(root/'sessions', '**/*.jsonl', 'Codex', codex_signal, titles)
        if not rows:
            # 只有标题索引的旧安装仍可查看会话，但绝不冒充成功或正在运行。
            for sid, (title, stamp) in list(titles.items())[:8]:
                rows.append(dict(sid='codex:'+sid, provider='Codex', title=title, cwd='', status='idle',
                                 task='仅有会话索引，暂无轮次状态', pending=0, last_turn=0,
                                 turn_open=False, updated=stamp, pending_items=[]))
        return rows

    def _claude_rows(self) -> list[dict]:
        return self._event_rows(self.claude_root, '*/*.jsonl', 'Claude Code', claude_signal, {})

    def _dsh_rows(self) -> list[dict]:
        extracted = []
        if not self.root.exists():
            self._baseline.add("DSH")
            return extracted
        files = recent_files(self.root, '*.json')
        self._cache = {f.name: self._cache[f.name] for f, _ in files if f.name in self._cache}
        for f, _ in files:
            info = self._load(f)
            if info is None:
                continue
            try:
                row = self._extract(info)
            except (ValueError, TypeError, AttributeError):
                continue
            if row["status"] == "idle" and not row["title"]:
                continue
            row["provider"] = "DSH"
            extracted.append(row)
            prev = self._known.get(row["sid"])
            if prev is None:
                self._known[row["sid"]] = (row["last_turn"], row["turn_open"] or bool(row["pending"]))
                if row["pending"]:
                    self._notify_need(row)
                elif ("DSH" in self._baseline and row["status"] == "done"
                      and row["updated"] > self._started_at):
                    self._emit_or_queue("finished", row)
            else:
                prev_turn, prev_open = prev
                if row["pending"]:
                    self._notify_need(row)
                else:
                    self._notified.pop(row["sid"], None)
                if row["status"] == "done" and (prev_open or row["last_turn"] > prev_turn):
                    self._emit_or_queue("finished", row)
                self._known[row["sid"]] = (row["last_turn"], row["turn_open"] or bool(row["pending"]))
        self._baseline.add("DSH")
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
        # 会话状态仍逐轮更新；不在每一次面板切换时重复枚举已安装工具和全部进程。
        if time.monotonic() >= self._next_inventory:
            try:
                self._discover_tools()
            except OSError:
                pass
            self._next_inventory = time.monotonic() + 60.0
        groups = {}
        for provider, reader in (("DSH", self._dsh_rows), ("Codex", self._codex_rows),
                                 ("Claude Code", self._claude_rows)):
            try:
                groups[provider] = reader()
            except (OSError, ValueError, TypeError, AttributeError, OverflowError):
                groups[provider] = self._previous.get(provider, [])
        self._previous = groups
        self.providers = {provider: len(rows) for provider, rows in groups.items()}
        order = {"need": 0, "working": 1, "done": 2, "stopped": 2, "idle": 3}
        selected = []
        for rows in groups.values():
            # 活跃任务不能被历史列表限额挤掉，刚结束的条目也要能从提醒卡直达。
            recent = sorted(rows, key=lambda r: -r['updated'])
            selected.extend(row for j, row in enumerate(recent) if j < 8 or row['status'] in ('working', 'need'))
        selected.sort(key=lambda r: (order.get(r['status'], 9), -r['updated']))
        return self.tools, self.providers, selected, list(self._outbox)

    def result_for(self, info):
        return self._results.get((info.get('sid'), info.get('turn_id')), '')

    def _apply_scan(self, result):
        self._busy = False
        if self._stopped or result is None:
            return
        tools, providers, tasks, outbox = result
        self.tools = list(tools or [])
        self.providers = dict(providers or {})
        self._results = {(row.get('sid'), row.get('turn_id')): row.get('result', '') for row in tasks}
        self._emit_tasks(list(tasks or []))
        for kind, row in outbox or []:
            # 只在本地面板内按轮次关联摘要，不把正文广播给所有完成事件监听者。
            row = dict(row)
            self._results[(row.get('sid'), row.get('turn_id'))] = row.pop('result', '')
            try:
                if kind == "finished":
                    self.finished.emit(dict(row))
                else:
                    self.attention.emit(dict(row))
            except Exception:  # noqa: BLE001
                pass

    def _scan_thread(self):
        try:
            self._worker_mode = True
            self._outbox = []
            result = self._compute()
        except Exception:  # noqa: BLE001
            result = None
        finally:
            self._worker_mode = False
        self._scan_result.emit(result)

    def scan(self):
        """非阻塞扫描：磁盘 / psutil 读取放到后台线程，结果回到主线程更新界面。"""
        if self._stopped or self._busy or not cfg.get("agents.enabled", True):
            return
        self._busy = True
        threading.Thread(target=self._scan_thread, name="lumaisle-agent-scan", daemon=True).start()

    def scan_sync(self):
        """同步扫描（测试 / 命令行用）。"""
        if self._stopped or self._busy or not cfg.get("agents.enabled", True):
            return
        self._busy = True
        self._worker_mode = True
        self._outbox = []
        try:
            result = self._compute()
        finally:
            self._worker_mode = False
            self._busy = False
        self._apply_scan(result)

    def _notify_need(self, row: dict):
        fp = f"{row['pending']}:{row['task'][:80]}"
        if self._notified.get(row["sid"]) == fp:
            return
        self._notified[row["sid"]] = fp
        self._emit_or_queue("attention", row)

    def _emit_tasks(self, items: list[dict]):
        sig = tuple((i['sid'], i['status'], i['pending'], i['task'], i['title'],
                     i.get('turn_id'), i['last_turn'], i.get('result'), i.get('duration_ms')) for i in items)
        if sig != self._sig:
            self._sig = sig
            self.changed.emit([{k: v for k, v in i.items() if k != "rows"} for i in items])
