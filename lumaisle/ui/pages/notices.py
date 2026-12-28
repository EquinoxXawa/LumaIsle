# -*- coding: utf-8 -*-
"""灵动岛状态提醒页：新邮件、本地 Agent 任务。"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui

from ..theme import G, W, icon_font, theme
from ..widgets import Label, vbox
from .base import Page


class NoticePage(Page):
    icon_glyph = ""
    accent_hex = "#38BDF8"
    close_method = "_close_notice"
    height = 236

    def __init__(self, ctx):
        super().__init__(ctx)
        self.kicker = Label("", 12.5, W.DemiBold)
        self.head = Label("", 20, W.Bold, wrap=True)
        self.sub = Label("", 12, W.DemiBold, level=2, wrap=True)
        self.line1 = Label("", 12.5, W.DemiBold, level=2, wrap=True)
        self.line2 = Label("", 11.5, level=2, wrap=True)
        self.foot = Label("仅作状态提醒。点击此卡片可收起。", 10.5, level=2, wrap=True)
        self.setLayout(vbox(self.kicker, self.head, self.sub, self.line1, self.line2, self.foot,
                            spacing=3, margins=(72, 10, 20, 9)))
        self.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.PointingHandCursor))
        self._pulse_timer = QtCore.QTimer(self)
        self._pulse_timer.setInterval(45)
        self._pulse_timer.timeout.connect(self.update)

    def on_show(self):
        super().on_show()
        self._pulse_timer.start()

    def on_hide(self):
        super().on_hide()
        self._pulse_timer.stop()

    def _accent(self) -> QtGui.QColor:
        color = QtGui.QColor(self.accent_hex)
        if not theme.dark:
            color = color.darker(140)
        return color

    def set_info(self, kicker: str, head: str, sub: str, line1: str, line2: str,
                 foot: str, accent_hex: str = "", icon: str = ""):
        if accent_hex:
            self.accent_hex = accent_hex
        if icon:
            self.icon_glyph = icon
        accent = self._accent()
        self.kicker.setText(kicker)
        self.kicker.set_color(accent)
        self.head.setText(head)
        self.head.set_color(accent)
        self.sub.setText(sub)
        self.line1.setText(line1)
        self.line2.setText(line2)
        self.foot.setText(foot)
        self.update()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QtGui.QPainterPath()
        path.addRoundedRect(r, 18, 18)
        pulse = abs(((time.monotonic() * 2.2) % 2.0) - 1.0)
        accent = self._accent()
        fill = QtGui.QColor(accent)
        fill.setAlpha(int(28 + 34 * pulse))
        border = QtGui.QColor(accent)
        border.setAlpha(int(120 + 90 * pulse))
        p.fillPath(path, fill)
        p.setPen(QtGui.QPen(border, 1.8 + 1.6 * pulse))
        p.drawPath(path)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QtCore.QPointF(37, 44), 20, 20)
        p.setFont(icon_font(23))
        p.setPen(QtGui.QColor("#FFFFFF"))
        p.drawText(QtCore.QRectF(17, 24, 40, 40), QtCore.Qt.AlignmentFlag.AlignCenter,
                   self.icon_glyph or G.MESSAGE)
        p.end()

    def mousePressEvent(self, e):
        isl = getattr(self.ctx, "island", None)
        if isl is not None:
            try:
                getattr(isl, self.close_method)()
                return
            except Exception:  # noqa: BLE001
                pass
        super().mousePressEvent(e)


class MailNoticePage(NoticePage):
    key, glyph, title, height = "mail_notice", G.MAIL, "邮件提醒", 236
    icon_glyph = G.MAIL
    accent_hex = "#F59E0B"
    close_method = "_close_mail_notice"

    @staticmethod
    def webmail_url(account: str) -> str:
        domain = (account or "").rsplit("@", 1)[-1].lower().strip()
        table = {
            "163.com": "https://mail.163.com/",
            "126.com": "https://mail.126.com/",
            "yeah.net": "https://mail.yeah.net/",
            "qq.com": "https://mail.qq.com/",
            "foxmail.com": "https://mail.qq.com/",
            "gmail.com": "https://mail.google.com/",
            "outlook.com": "https://outlook.live.com/mail/",
            "hotmail.com": "https://outlook.live.com/mail/",
            "live.com": "https://outlook.live.com/mail/",
            "icloud.com": "https://www.icloud.com/mail/",
        }
        return table.get(domain, "https://mail.163.com/")

    def set_item(self, item: dict):
        item = item if isinstance(item, dict) else {}
        sender = str(item.get("from") or "未知发件人")
        subject = str(item.get("subject") or "（无主题）")
        account = str(item.get("account") or "")
        count = max(1, int(item.get("count") or 1))
        self._account = account
        self.set_info(
            "● 新邮件提醒",
            f"收到 {count} 封新邮件" if count > 1 else "收到新邮件",
            f"发件人：{sender}",
            f"主题：{subject}",
            f"账户：{account}" if account else "",
            "点击此卡片一键打开邮箱网页版；仅作邮件提醒，不读取正文、不自动标记已读。",
            self.accent_hex, G.MAIL,
        )

    def mousePressEvent(self, e):
        url = self.webmail_url(getattr(self, "_account", ""))
        try:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))
        except Exception:  # noqa: BLE001
            pass
        isl = getattr(self.ctx, "island", None)
        if isl is not None:
            try:
                isl._close_mail_notice()
            except Exception:  # noqa: BLE001
                pass


class AgentNoticePage(NoticePage):
    key, glyph, title, height = "agent_notice", G.CHAT, "Agent 提醒", 236
    icon_glyph = G.CHAT
    accent_hex = "#8B5CF6"
    close_method = "_close_agent_notice"

    def set_state(self, kind: str, info: dict):
        info = info if isinstance(info, dict) else {}
        title = str(info.get("title") or "未命名 Agent")
        cwd = str(info.get("cwd") or "")
        task = str(info.get("task") or info.get("summary") or "等待处理")
        pending = int(info.get("pending") or 0)
        prov = str(info.get("provider") or "DSH")
        prov = {"DSH": "DSH", "Codex": "Codex", "Claude Code": "Claude Code"}.get(prov, prov)
        if kind == "need":
            head, kicker, accent, icon = f"{prov} 需要你处理", f"● {prov} · 等待你的确认", "#F59E0B", G.CHAT
            line2 = f"待处理事项：{pending} 项" if pending else "等待你的确认或回答"
        else:
            head, kicker, accent, icon = f"{prov} 已完成任务", f"● {prov} · 任务完成", "#34D399", G.CHECK
            line2 = "任务已结束，可以查看结果"
        self.set_info(kicker, head, f"任务标题：{title}" + (f" · {cwd}" if cwd else ""),
                      f"内容：{task}", line2,
                      f"本机 {prov} 任务提醒（只读检测）：不会自动修改会话或代回复。点击此卡片可收起。",
                      accent, icon)
