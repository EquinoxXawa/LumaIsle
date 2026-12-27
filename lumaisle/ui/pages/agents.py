# -*- coding: utf-8 -*-
"""本地 Agent 任务页：只读展示 DSH 会话中等待处理/进行中/已完成的任务。"""
from __future__ import annotations

from PySide6 import QtCore, QtGui

from ..theme import G, W, ui_font
from ..widgets import paint_glass
from .base import Page


class AgentPage(Page):
    key, glyph, title, height = "agents", G.CHAT, "Agent", 430

    def __init__(self, ctx):
        super().__init__(ctx)
        self.items: list[dict] = []

    def set_data(self, items: list[dict]):
        self.items = list(items or [])
        self.update()

    def on_show(self):
        super().on_show()
        # 先让页面完成首帧绘制，再触发后台扫描，避免打开瞬间卡顿
        QtCore.QTimer.singleShot(220, self._request_scan)

    def _request_scan(self):
        try:
            if self.ctx is not None and getattr(self.ctx, "agents", None) is not None:
                self.ctx.agents.scan()
        except Exception:  # noqa: BLE001
            pass

    def preferred_height(self) -> int:
        return self.height if self.items else 220

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.preferred_height()
        p.setFont(ui_font(14, W.DemiBold))
        p.setPen(QtGui.QColor("#FFFFFF"))
        p.drawText(18, 28, "本地 Agent 任务")
        p.setFont(ui_font(10.5))
        p.setPen(QtGui.QColor(255, 255, 255, 160))
        svc = getattr(self.ctx, "agents", None) if self.ctx is not None else None
        tools = list(getattr(svc, "tools", []) or [])
        counts = dict(getattr(svc, "providers", {}) or {})
        found = " · ".join(f"{k} {v}" for k, v in counts.items() if v)
        extra = ("　发现：" + " / ".join(tools[:7])) if tools else ""
        p.drawText(18, 48, ("只读检索本机 Agent：" + (found or "扫描中") + extra)[:72])
        if not self.items:
            rect = QtCore.QRectF(10, 60, w - 20, h - 70)
            paint_glass(p, rect, rad=14)
            p.setFont(ui_font(12))
            p.setPen(QtGui.QColor(255, 255, 255, 170))
            p.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, "未发现本地 Agent 会话")
            p.end()
            return
        statuses = {
            "need": ("需处理", QtGui.QColor("#F59E0B")),
            "working": ("进行中", QtGui.QColor("#38BDF8")),
            "done": ("已完成", QtGui.QColor("#34D399")),
            "idle": ("空闲", QtGui.QColor("#94A3B8")),
        }
        y = 60.0
        for item in self.items[:7]:
            row = QtCore.QRectF(10, y, w - 20, 46)
            paint_glass(p, row, rad=12)
            st = str(item.get("status") or "idle")
            label, col = statuses.get(st, statuses["idle"])
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QtCore.QPointF(24, y + 23), 4, 4)
            p.setFont(ui_font(11.5, W.DemiBold))
            p.setPen(QtGui.QColor("#FFFFFF"))
            title = str(item.get("title") or "未命名 Agent")
            prov = str(item.get("provider") or "DSH")
            p.drawText(QtCore.QRectF(38, y + 5, w - 150, 18),
                       QtCore.Qt.AlignmentFlag.AlignVCenter, f"{prov} · {title}"[:34])
            p.setFont(ui_font(9.5))
            p.setPen(QtGui.QColor(255, 255, 255, 150))
            task = str(item.get("task") or "").replace("\n", " ")
            p.drawText(QtCore.QRectF(38, y + 23, w - 150, 18),
                       QtCore.Qt.AlignmentFlag.AlignVCenter, task[:52])
            p.setFont(ui_font(10, W.DemiBold))
            p.setPen(col)
            p.drawText(QtCore.QRectF(w - 110, y + 5, 92, 18),
                       QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, label)
            if item.get("pending"):
                p.setFont(ui_font(9))
                p.setPen(QtGui.QColor(255, 255, 255, 150))
                p.drawText(QtCore.QRectF(w - 110, y + 23, 92, 18),
                           QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter,
                           f"待处理 {item.get('pending')}")
            y += 52
        p.end()
