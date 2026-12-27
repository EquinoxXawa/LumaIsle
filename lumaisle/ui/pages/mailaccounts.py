# -*- coding: utf-8 -*-
"""灵动岛邮箱账户管理：在岛内登录并托管多个 IMAP 邮箱。"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from ..theme import G, W, theme, ui_font
from ..widgets import LineEdit, PillButton, hbox, paint_glass, vbox
from .base import Page

PROVIDERS = [
    ("QQ邮箱", "imap.qq.com", 993, "QQ邮箱需在网页版设置 → 账户中开启 IMAP 并使用授权码"),
    ("163邮箱", "imap.163.com", 993, "163 需开启 IMAP 并使用客户端授权密码"),
    ("126邮箱", "imap.126.com", 993, "126 需开启 IMAP 并使用客户端授权密码"),
    ("Gmail", "imap.gmail.com", 993, "Gmail 需开启两步验证并使用应用专用密码"),
    ("Outlook", "outlook.office365.com", 993, "Outlook / Microsoft 365 需使用应用密码"),
    ("iCloud", "imap.mail.me.com", 993, "iCloud 需使用 App 专用密码"),
    ("自定义 IMAP", "", 993, "填写你的 IMAP 服务器地址与端口"),
]


class MailAccountsPage(Page):
    key, glyph, title, height = "mail_accounts", G.MAIL, "邮箱", 430

    def __init__(self, ctx):
        super().__init__(ctx)
        self._provider = 0
        self._accounts: list[dict] = []
        self._sel = 0
        self._bg = QtWidgets.QWidget(self)
        self._bg.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self.b_provider = PillButton("QQ邮箱", G.MAIL, height=30)
        self.b_provider.clicked.connect(self._next_provider)
        self.e_user = LineEdit("邮箱地址，例如 name@qq.com")
        self.e_pass = LineEdit("授权码 / 应用专用密码（不是登录密码）")
        self.e_pass.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.e_name = LineEdit("账户备注（可选，例如 工作邮箱）")
        self.e_host = LineEdit("IMAP 服务器")
        self.e_port = LineEdit("993")
        self.e_port.setFixedWidth(80)
        for e in (self.e_user, self.e_pass, self.e_name, self.e_host, self.e_port):
            e.focus_wanted.connect(self.want_focus)
        self.b_save = PillButton("保存并托管", G.CHECK, height=30, primary=True)
        self.b_save.clicked.connect(self._save)
        self.b_del = PillButton("删除账户", G.TRASH, height=30)
        self.b_del.clicked.connect(self._delete)
        self.b_pick = PillButton("已有账户", G.MAIL, height=30)
        self.b_pick.clicked.connect(self._next_account)
        self.l_status = QtWidgets.QLabel("")
        self.l_status.setFont(ui_font(10.5))
        self.l_status.setWordWrap(True)

        def row(label: str, *widgets):
            lab = QtWidgets.QLabel(label)
            lab.setFixedWidth(66)
            lab.setFont(ui_font(11))
            lab.setStyleSheet("background:transparent;")
            self._labels.append(lab)
            return hbox(lab, *widgets, spacing=6)

        self._labels = []
        lay = vbox(
            row("服务商", self.b_provider),
            row("邮箱", self.e_user),
            row("授权码", self.e_pass),
            row("备注", self.e_name),
            row("服务器", self.e_host, self.e_port),
            hbox(self.b_save, self.b_pick, self.b_del, None),
            self.l_status,
            None, spacing=7, margins=(20, 66, 20, 14))
        self.setLayout(lay)
        theme.changed.connect(self._style)
        self._style()
        self._apply_provider()
        self.refresh()

    def _style(self):
        fg = theme.qss_color(theme.text2())
        for lab in self._labels:
            lab.setStyleSheet(f"color:{fg};background:transparent;")
        self.l_status.setStyleSheet(f"color:{fg};background:transparent;")

    def _accounts_load(self) -> list[dict]:
        try:
            raw = self.ctx.cfg.get("mail.imap") if hasattr(self.ctx, "cfg") else None
        except Exception:  # noqa: BLE001
            raw = None
        if raw is None:
            from ...core.config import cfg
            raw = cfg.get("mail.imap")
        return [dict(a) for a in (raw or []) if isinstance(a, dict)]

    def _accounts_save(self, accounts: list[dict]):
        try:
            self.ctx.cfg.set("mail.imap", accounts, save=True)
        except Exception:  # noqa: BLE001
            from ...core.config import cfg
            cfg.set("mail.imap", accounts, save=True)

    def refresh(self):
        self._accounts = self._accounts_load()
        self._sel = max(0, min(self._sel, max(0, len(self._accounts) - 1)))
        self.b_del.setEnabled(bool(self._accounts))
        self._update_buttons()

    def _update_buttons(self):
        if self._accounts:
            a = self._accounts[self._sel]
            name = a.get("name") or a.get("user") or "未命名"
            self.b_pick.set_text(f"切换：{name}"[:18])
            self.b_del.setEnabled(True)
        else:
            self.b_pick.set_text("暂无已托管账户")
            self.b_del.setEnabled(False)

    def _apply_provider(self):
        name, host, port, hint = PROVIDERS[self._provider]
        self.b_provider.set_text(name)
        self.e_host.setText(host)
        self.e_port.setText(str(port))
        self.e_pass.setPlaceholderText(f"授权码 / 应用专用密码（{hint}）"[:46])

    def _next_provider(self):
        self._provider = (self._provider + 1) % len(PROVIDERS)
        self._apply_provider()

    def _next_account(self):
        if self._accounts:
            self._sel = (self._sel + 1) % len(self._accounts)
            a = self._accounts[self._sel]
            self.e_user.setText(str(a.get("user") or ""))
            self.e_pass.setText(str(a.get("password") or ""))
            self.e_name.setText(str(a.get("name") or ""))
            self.e_host.setText(str(a.get("host") or ""))
            self.e_port.setText(str(a.get("port") or 993))
            self._update_buttons()
            self.l_status.setText(f"已选择：{a.get('user', '')} @ {a.get('host', '')}")

    def _save(self):
        user = self.e_user.text().strip()
        pwd = self.e_pass.text().strip()
        host = self.e_host.text().strip()
        name = self.e_name.text().strip()
        try:
            port = int(self.e_port.text().strip() or 993)
        except ValueError:
            port = 993
        if not user or "@" not in user:
            self.l_status.setText("请填写完整邮箱地址")
            return
        if not pwd:
            self.l_status.setText("请填写授权码 / 应用专用密码（不是邮箱登录密码）")
            return
        if not host:
            self.l_status.setText("请填写 IMAP 服务器地址")
            return
        accts = self._accounts_load()
        for a in accts:
            if str(a.get("user", "")).lower() == user.lower() and str(a.get("host", "")).lower() == host.lower():
                a.update({"password": pwd, "name": name or user.split("@")[0], "port": port, "enabled": True})
                break
        else:
            accts.append({"user": user, "password": pwd, "host": host, "port": port,
                          "name": name or user.split("@")[0], "enabled": True})
        try:
            self._accounts_save(accts)
        except Exception as e:  # noqa: BLE001
            self.l_status.setText(f"保存失败：{e}")
            return
        self.refresh()
        self.l_status.setText("已保存并记住该邮箱，正在检查未读邮件…")
        self.e_pass.setText("")
        try:
            self.ctx.mailcheck.check()
        except Exception:  # noqa: BLE001
            pass

    def _delete(self):
        if not self._accounts:
            return
        a = self._accounts[self._sel]
        user = str(a.get("user", ""))
        accts = [x for x in self._accounts_load()
                 if not (str(x.get("user", "")).lower() == user.lower()
                         and str(x.get("host", "")) == str(a.get("host", "")))]
        self._accounts_save(accts)
        self.refresh()
        self.l_status.setText(f"已删除：{user}")

    def on_show(self):
        super().on_show()
        self.refresh()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.preferred_height()
        p.setFont(ui_font(15, W.DemiBold))
        p.setPen(QtGui.QColor("#FFFFFF"))
        p.drawText(18, 30, "邮箱托管")
        p.setFont(ui_font(10.5))
        p.setPen(QtGui.QColor(255, 255, 255, 170))
        p.drawText(18, 50, f"岛内登录并记住邮箱 · 已托管 {len(self._accounts)} 个账户 · 只读 UID 检查未读邮件")
        paint_glass(p, QtCore.QRectF(10, 60, w - 20, h - 70), rad=16, alpha=0.55)
        p.setPen(QtGui.QColor(255, 255, 255, 140))
        p.drawText(18, h - 8, "授权码只保存在本机 config.json，不读取正文、不标记已读、不打开邮箱客户端")
        p.end()

    def preferred_height(self) -> int:
        return self.height
