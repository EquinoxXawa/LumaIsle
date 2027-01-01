"""Opt-in local task inbox. Data only: no command, URL, destination or callbacks."""

import json
import re
import time
from itertools import islice
from PySide6 import QtCore
from ..core.bg import run_bg
from ..core.config import cfg, DATA_DIR
from ..core.preferences import sensitive


def read_tasks(folder, now):
    if not folder.is_dir() or folder.is_symlink():
        return []
    rows = []
    for p in islice(folder.glob("*.json"), 128):
        try:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", p.stem) or p.is_symlink() or not p.is_file():
                continue
            stat = p.stat()
            if not 0 <= now - stat.st_mtime < 86400 or stat.st_size > 8192:
                continue
            with p.open("rb") as file:
                d = json.loads(file.read(8193))
            if not isinstance(d, dict) or set(d) - {"title", "status", "progress", "summary"}:
                continue
            state = d.get("status")
            if state not in ("working", "need", "done", "stopped", "failed"):
                continue

            def label(key):
                value = " ".join(str(d.get(key, "")).split())[:180]
                return "内容已保护" if sensitive(value) else value

            title = label("title")
            if not title:
                continue
            progress = d.get("progress")
            if type(progress) is int and 0 <= progress <= 100 and state == "working":
                title += f" · {progress}%"
            rows.append(
                dict(
                    sid="local:" + p.stem,
                    provider="本机接入",
                    status=state,
                    title=title,
                    result=label("summary"),
                    updated=stat.st_mtime,
                    turn_id=str(stat.st_mtime_ns),
                )
            )
        except (ValueError, OSError, UnicodeError):
            continue
    return sorted(rows, key=lambda r: -r["updated"])[:32]


class Inbox(QtCore.QObject):
    def __init__(self, ctx):
        super().__init__(ctx.island)
        self.ctx = ctx
        self.folder = DATA_DIR / "tasks"
        self.native = []
        self.rows = []
        self.generation = 0
        self.enabled = False
        self.busy = False
        self.timer = QtCore.QTimer(self, interval=2000, timeout=self.poll)

    def apply(self):
        enabled = bool(cfg.get("public.sdk") and not cfg.get("public.pause"))
        if not cfg.get("access.agents") or cfg.get("public.pause"):
            self.native = []
        if self.enabled == enabled:
            self.publish()
            return
        self.enabled = enabled
        self.generation += 1
        self.timer.stop()
        self.rows = []
        self.publish()
        if enabled:
            self.timer.start()
            self.poll()

    def accept(self, items):
        if cfg.get("access.agents") and not cfg.get("public.pause"):
            self.native = list(items or [])
            self.publish()

    def publish(self):
        all_rows = self.native + self.rows
        self.ctx.pages["agents"].set_data(all_rows)
        self.ctx.island.work.agents(all_rows)

    def poll(self):
        if self.busy:
            return
        ticket = self.generation
        self.busy = True

        def done(rows):
            self.busy = False
            if ticket != self.generation or self.rows == rows:
                return
            old = {r["sid"]: r["status"] for r in self.rows}
            self.rows = rows
            self.publish()
            for row in rows:
                if (
                    old.get(row["sid"]) in ("working", "need")
                    and row["status"] != old[row["sid"]]
                    and row["status"] in ("done", "failed", "need")
                ):
                    self.ctx.island.activity(
                        dict(
                            orbit="agents",
                            target="agents",
                            title={
                                "done": "本机任务完成",
                                "need": "本机任务等待确认",
                                "failed": "本机任务失败",
                            }[row["status"]],
                            tone="error" if row["status"] == "failed" else "info",
                            body=row["title"] if cfg.get("agents.preview") else "请在任务页查看。",
                        )
                    )

        run_bg(read_tasks, self.folder, time.time(), on_done=done, on_error=lambda _: done(self.rows))
