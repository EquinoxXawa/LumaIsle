# -*- coding: utf-8 -*-
"""统一服务生命周期管理。

负责所有后台服务的启动、停止、健康记录与分级暂停。
非核心服务在灵动岛收起或全屏隐藏时暂停轮询，展开时立即恢复。
"""
from __future__ import annotations

import time
import traceback

from PySide6 import QtCore


class ServiceManager(QtCore.QObject):
    changed = QtCore.Signal()
    health_changed = QtCore.Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries: dict[str, dict] = {}
        self._paused = False
        self._pause_reason = ""
        self._started = False

    def register(self, name: str, service, essential: bool = False, group: str = "background"):
        self._entries[name] = {
            "service": service, "essential": essential, "group": group,
            "status": "stopped", "init_ms": None, "started_at": None,
            "error": "", "paused": False, "timers": [],
        }

    def start(self, names=None):
        for name, entry in self._entries.items():
            if names is not None and name not in names:
                continue
            if entry["status"] in ("running", "paused", "degraded"):
                continue
            svc = entry["service"]
            t0 = time.perf_counter()
            try:
                if hasattr(svc, "start") and callable(svc.start):
                    svc.start()
                entry["status"] = "running"
                entry["error"] = ""
            except Exception as exc:  # noqa: BLE001
                entry["status"] = "degraded"
                entry["error"] = f"{type(exc).__name__}: {exc}"
                entry["traceback"] = traceback.format_exc()
            entry["init_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            entry["started_at"] = time.time() if entry["status"] != "degraded" else None
            self._started = True
        self._emit()

    def stop(self):
        for name in reversed(list(self._entries)):
            entry = self._entries[name]
            svc = entry["service"]
            if entry["status"] == "stopped":
                continue
            try:
                if hasattr(svc, "stop") and callable(svc.stop):
                    svc.stop()
            except Exception as exc:  # noqa: BLE001
                entry["error"] = f"{type(exc).__name__}: {exc}"
            entry["status"] = "stopped"
            entry["paused"] = False
            entry["started_at"] = None
        self._started = False
        self._emit()

    def set_enabled(self, name, enabled):
        entry=self._entries[name]
        if enabled:
            if entry['status']=='stopped':
                self.start([name])
                if self._paused and not entry['essential']:self._pause_service(entry)
            return
        if entry['status']=='stopped':return
        entry['service'].stop()
        entry.update(status='stopped',paused=False,started_at=None,timers=[])
        self._emit()

    def _pause_service(self, entry: dict):
        svc = entry["service"]
        if entry.get("paused"):
            return
        try:
            pause = getattr(svc, "pause", None)
            if callable(pause):
                pause()
                entry["paused"] = True
                return
            timers = list(svc.findChildren(QtCore.QTimer)) if hasattr(svc, "findChildren") else []
            saved = []
            for timer in timers:
                if timer.isActive():
                    timer.stop()
                    saved.append(timer)
            entry["timers"] = saved
            entry["paused"] = True
        except Exception as exc:  # noqa: BLE001
            entry["error"] = f"pause: {type(exc).__name__}: {exc}"

    def _resume_service(self, entry: dict):
        svc = entry["service"]
        if not entry.get("paused"):
            return
        try:
            resume = getattr(svc, "resume", None)
            if callable(resume):
                resume()
            else:
                for timer in entry.get("timers") or []:
                    timer.start()
                entry["timers"] = []
            entry["paused"] = False
        except Exception as exc:  # noqa: BLE001
            entry["error"] = f"resume: {type(exc).__name__}: {exc}"

    def pause(self, reason: str = "collapsed"):
        self._pause_reason = reason
        if self._paused:
            return
        self._paused = True
        for entry in self._entries.values():
            if entry["essential"] or entry["status"] not in ("running", "degraded"):
                continue
            self._pause_service(entry)
        self._emit()

    def resume(self, reason: str = "expanded"):
        if not self._paused:
            return
        self._paused = False
        self._pause_reason = ""
        for entry in self._entries.values():
            if entry.get("paused"):
                self._resume_service(entry)
        self._emit()

    def set_compact_demand(self, names):
        """仅唤醒收起态真正会用到的数据源；全屏隐藏仍暂停它们。"""
        if not self._paused:
            return
        for key in ('weather', 'perf', 'devices'):
            entry = self._entries.get(key)
            if not entry or entry['status'] not in ('running','degraded'):
                continue
            if key in names and self._pause_reason != 'fullscreen':
                self._resume_service(entry)
            else:
                self._pause_service(entry)

    def set_context(self, expanded: bool, hidden: bool = False):
        if hidden:
            self.pause("fullscreen")
        elif expanded:
            self.resume("expanded")
        else:
            self.pause("collapsed")

    def snapshot(self) -> list[dict]:
        out = []
        for name, e in self._entries.items():
            svc = e["service"]
            out.append({
                "name": name, "status": e["status"], "essential": e["essential"],
                "group": e["group"], "paused": e["paused"], "init_ms": e["init_ms"],
                "uptime": (time.time() - e["started_at"]) if e["started_at"] else 0.0,
                "error": e.get("error", ""),
                "has_start": callable(getattr(svc, "start", None)),
                "has_pause": callable(getattr(svc, "pause", None)),
            })
        return out

    def health(self) -> dict:
        snap = self.snapshot()
        bad = [x for x in snap if x["status"] in ("degraded", "failed")]
        return {
            "ok": not bad, "total": len(snap), "running": sum(1 for x in snap if x["status"] == "running"),
            "paused": sum(1 for x in snap if x["paused"]), "degraded": len(bad),
            "paused_mode": self._paused, "reason": self._pause_reason,
            "max_init_ms": max((x["init_ms"] or 0 for x in snap), default=0),
        }

    def retry_failed(self) -> list[str]:
        """只重试异常/降级服务，不打断正常服务；返回重试名单。"""
        names = []
        for name, entry in self._entries.items():
            if entry.get("status") in ("degraded", "failed"):
                entry["status"] = "stopped"
                entry["error"] = ""
                entry["started_at"] = None
                names.append(name)
        if names:
            self.start(names)
        return names

    def _emit(self):
        try:
            self.changed.emit()
            self.health_changed.emit(self.health())
        except Exception:
            pass
