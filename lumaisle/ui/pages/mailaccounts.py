# -*- coding: utf-8 -*-
"""灵动岛邮箱托管：下拉选服务商 → 自动配置 → 一键保存；凭据用 DPAPI 加密。"""
from __future__ import annotations

import webbrowser
import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import cfg
from ...core.secret import protect
from ..theme import G, W, theme, ui_font
from ..widgets import LineEdit, PillButton, hbox, paint_glass, vbox
from .base import Page

# name, imap host, port, 授权码/应用密码页面, 字段标签
PROVIDERS = [
    ("QQ邮箱", "imap.qq.com", 993, "https://mail.qq.com/", "授权码"),
    ("163邮箱", "imap.163.com", 993, "https://mail.163.com/", "授权码"),
    ("126邮箱", "imap.126.com", 993, "https://mail.126.com/", "授权码"),
    ("Gmail", "imap.gmail.com", 993, "https://myaccount.google.com/apppasswords", "应用专用密码"),
    ("Outlook", "outlook.office365.com", 993, "https://account.microsoft.com/security", "应用密码"),
    ("iCloud", "imap.mail.me.com", 993, "https://appleid.apple.com/account/manage", "App 专用密码"),
    ("自定义 IMAP", "", 993, "", "IMAP 密码"),
]
DOMAINS = {"qq.com": 0, "foxmail.com": 0, "163.com": 1, "126.com": 2, "gmail.com": 3,
           "outlook.com": 4, "hotmail.com": 4, "live.com": 4, "msn.com": 4,
           "icloud.com": 5, "me.com": 5, "mac.com": 5}


class ElidedLabel(QtWidgets.QLabel):
    """单行状态栏：超长自动省略，完整文字放进 tooltip，避免撑出固定高度页面。"""

    def setText(self, text):
        text = str(text or "")
        super().setText(text)
        self.setToolTip(text)

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(QtGui.QPalette.ColorRole.WindowText))
        fm = QtGui.QFontMetrics(self.font())
        text = fm.elidedText(self.text(), QtCore.Qt.TextElideMode.ElideRight, max(10, self.width() - 4))
        p.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, text)
        p.end()


class MailAccountsPage(Page):
    key, glyph, title, height = "mail_accounts", G.MAIL, "邮箱", 448

    def __init__(self, ctx):
        super().__init__(ctx)
        self._accounts: list[dict] = []
        self._sel = 0
        self._labels: list[QtWidgets.QLabel] = []
        sig = getattr(ctx.mailcheck, "checked", None)
        if sig is not None:
            sig.connect(self._on_checked)

        self.cb_provider = QtWidgets.QComboBox()
        self.cb_provider.addItems([p[0] for p in PROVIDERS])
        self.cb_provider.setFixedHeight(32)
        self.cb_provider.setFont(ui_font(12))
        self.cb_provider.currentIndexChanged.connect(self._provider_changed)

        self.e_user = LineEdit("邮箱地址，例如 name@qq.com")
        self.e_pass = LineEdit("授权码 / 应用专用密码")
        self.e_pass.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.e_name = LineEdit("账户备注（可选）")
        self.e_host = LineEdit("IMAP 服务器")
        self.e_port = LineEdit("993")
        self.e_port.setFixedWidth(78)
        for e in (self.e_user, self.e_pass, self.e_name, self.e_host, self.e_port):
            e.focus_wanted.connect(self.want_focus)
        self.e_user.editingFinished.connect(self._detect_provider)

        self.b_auth = PillButton("获取授权码", G.GLOBE, height=30)
        self.b_auth.clicked.connect(self._open_auth_page)
        self.b_adv = PillButton("高级设置", G.SLIDERS, height=30)
        self.b_adv.clicked.connect(self._toggle_adv)
        self._adv_open = False
        self.b_save = PillButton("一键保存并托管", G.CHECK, height=30, primary=True)
        self.b_save.clicked.connect(self._save)
        self.b_pick = PillButton("已有账户", G.MAIL, height=30)
        self.b_pick.clicked.connect(self._next_account)
        self.b_del = PillButton("删除账户", G.TRASH, height=30)
        self.b_del.clicked.connect(self._delete)
        self.l_status = ElidedLabel("选择服务商，输入邮箱和授权码即可；服务器地址会自动配置。")
        self.l_status.setFont(ui_font(10.5))
        self.l_status.setWordWrap(False)
        self.l_status.setFixedHeight(24)

        def row(label, *ws, gap=6):
            lab = QtWidgets.QLabel(label)
            lab.setFixedWidth(66)
            lab.setFont(ui_font(11))
            self._labels.append(lab)
            return hbox(lab, *ws, spacing=gap)

        self.row_pass = row("授权码", self.e_pass, self.b_auth, gap=6)
        self.row_host = row("服务器", self.e_host, self.e_port)
        self.row_port = self.e_port
        lay = vbox(
            row("服务商", self.cb_provider, self.b_adv),
            row("邮箱", self.e_user),
            self.row_pass,
            row("备注", self.e_name),
            self.row_host,
            hbox(self.b_save, self.b_pick, self.b_del, None),
            self.l_status,
            None, spacing=6, margins=(20, 62, 20, 18))
        self.setLayout(lay)
        self._provider_changed(0)
        self._style()
        self.refresh()

    def _style(self):
        fg = theme.qss_color(theme.text2())
        for lab in self._labels:
            lab.setStyleSheet(f"color:{fg};background:transparent;")
        self.l_status.setStyleSheet(f"color:{fg};background:transparent;")
        self.cb_provider.setStyleSheet(
            f"QComboBox{{background:rgba(255,255,255,20);border:1px solid rgba(255,255,255,35);"
            f"border-radius:14px;padding:0 12px;color:{theme.qss_color(theme.text())};}}"
            f"QComboBox QAbstractItemView{{background:#1d2142;color:#fff;selection-background-color:{theme.qss_color(theme.tint())};}}")

    def _idx(self) -> int:
        return max(0, min(self.cb_provider.currentIndex(), len(PROVIDERS) - 1))

    def _provider_changed(self, idx: int):
        name, host, port, url, field = PROVIDERS[self._idx()]
        self.e_host.setText(host)
        self.e_port.setText(str(port))
        self._labels[0].setText("授权码" if field == "授权码" else "登录凭据")
        self.e_pass.setPlaceholderText(f"{field}（{name}：不是邮箱登录密码）")
        self.b_auth.set_text("获取授权码" if field == "授权码" else "去开启应用密码")
        self.b_auth.setVisible(bool(url))
        self._apply_adv()

    def _apply_adv(self):
        custom = self._idx() == len(PROVIDERS) - 1
        show = custom or self._adv_open
        self.row_host.setEnabled(show)
        for i in range(self.row_host.count()):
            w = self.row_host.itemAt(i).widget()
            if w is not None:
                w.setVisible(show)
        self.b_adv.set_text("收起高级" if self._adv_open else "高级设置")

    def _toggle_adv(self):
        self._adv_open = not self._adv_open
        self._apply_adv()

    def _detect_provider(self):
        s = self.e_user.text().strip().lower()
        if "@" not in s:
            return
        dom = s.rsplit("@", 1)[-1]
        if dom in DOMAINS:
            idx = DOMAINS[dom]
            if self.cb_provider.currentIndex() != idx:
                self.cb_provider.setCurrentIndex(idx)

    def _open_auth_page(self):
        url = PROVIDERS[self._idx()][3]
        if url:
            webbrowser.open(url)
            self.l_status.setText("已打开官方网页：开启 IMAP/IMAP 访问并生成授权码或应用专用密码后，粘贴回此处。")

    def _accounts_load(self) -> list[dict]:
        return [dict(a) for a in (cfg.get("mail.imap") or []) if isinstance(a, dict)]

    def refresh(self):
        self._accounts = self._accounts_load()
        self._sel = max(0, min(self._sel, max(0, len(self._accounts) - 1)))
        if self._accounts:
            a = self._accounts[self._sel]
            self.b_pick.set_text(f"切换：{a.get('name') or a.get('user')}"[:18])
            self.b_del.setEnabled(True)
        else:
            self.b_pick.set_text("暂无已托管账户")
            self.b_del.setEnabled(False)

    def _next_account(self):
        if not self._accounts:
            return
        self._sel = (self._sel + 1) % len(self._accounts)
        a = self._accounts[self._sel]
        self.e_user.setText(str(a.get("user") or ""))
        self.e_name.setText(str(a.get("name") or ""))
        self.e_host.setText(str(a.get("host") or ""))
        self.e_port.setText(str(a.get("port") or 993))
        self.e_pass.clear()
        self.e_pass.setPlaceholderText("已保存凭据（留空表示不修改）；输入新授权码可更新")
        self.b_pick.set_text(f"切换：{a.get('name') or a.get('user')}"[:18])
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
        if not host:
            self.l_status.setText("该服务商未配置 IMAP，请填写服务器地址或联系支持")
            return
        accts = self._accounts_load()
        old = next((a for a in accts if str(a.get("user", "")).lower() == user.lower()
                    and str(a.get("host", "")).lower() == host.lower()), None)
        if not pwd and not (old and (old.get("password_enc") or old.get("password"))):
            self.l_status.setText("请填写授权码 / 应用专用密码（不是邮箱登录密码）")
            return
        if pwd:
            try:
                enc = protect(pwd)
            except Exception as e:  # noqa: BLE001
                self.l_status.setText(f"凭据加密失败：{e}")
                return
        else:
            enc = str(old.get("password_enc") or old.get("password") or "")
        item = {"user": user, "host": host, "port": port, "name": name or user.split("@")[0],
                "password_enc": enc, "enabled": True}
        if old:
            old.update(item)
            old.pop("password", None)
        else:
            accts.append(item)
        cfg.set("mail.imap", accts, save=True)
        self.refresh()
        self.e_pass.clear()
        self.l_status.setText("已加密保存并开始托管，正在后台检查未读邮件…")
        try:
            self.ctx.mailcheck.check()
        except Exception:  # noqa: BLE001
            pass

    def _on_checked(self, summary: dict):
        """MailCheckService 后台检查完成后回到主线程更新状态文字。"""
        results = list((summary or {}).get("results") or [])
        if (summary or {}).get("empty"):
            self.l_status.setText("尚未配置可用邮箱账户。")
            return
        if not results:
            return
        lines = []
        for r in results:
            user = str(r.get("user") or "邮箱")
            if r.get("error"):
                lines.append(f"{user}：连接失败（{r['error'][:70]}）")
            else:
                n = int(r.get("unread") or 0)
                lines.append(f"{user}：未读 {n} 封" if n else f"{user}：暂无未读邮件")
        if (summary or {}).get("thunderbird"):
            lines.append("Thunderbird 正在运行，本轮仅检查不重复提醒")
        stamp = time.strftime("%H:%M:%S", time.localtime(float((summary or {}).get("time") or time.time())))
        self.l_status.setText(f"检查完成 {stamp} · " + "；".join(lines))

    def _delete(self):
        if not self._accounts:
            return
        a = self._accounts[self._sel]
        user = str(a.get("user", ""))
        host = str(a.get("host", ""))
        cfg.set("mail.imap", [x for x in self._accounts_load()
                              if not (str(x.get("user", "")).lower() == user.lower()
                                      and str(x.get("host", "")) == host)], save=True)
        self.refresh()
        self.l_status.setText(f"已删除：{user}")

    def on_show(self):
        super().on_show()
        self.refresh()

    def preferred_height(self) -> int:
        return self.height

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.preferred_height()
        p.setFont(ui_font(15, W.DemiBold))
        p.setPen(QtGui.QColor("#FFFFFF"))
        p.drawText(18, 30, "邮箱托管")
        p.setFont(ui_font(10.5))
        p.setPen(QtGui.QColor(255, 255, 255, 170))
        p.drawText(18, 50, f"分级一键登录 · 已托管 {len(self._accounts)} 个账户 · 只检查未读邮件标题")
        paint_glass(p, QtCore.QRectF(10, 58, w - 20, h - 66), rad=16, alpha=0.55)
        p.setPen(QtGui.QColor(255, 255, 255, 140))
        p.drawText(18, h - 8, "凭据使用 Windows DPAPI 加密，仅当前用户可解密；不读取正文、不标记已读")
        p.end()
