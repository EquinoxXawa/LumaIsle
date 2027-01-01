# -*- coding: utf-8 -*-
"""灵动岛邮箱托管：下拉选服务商 → 自动配置 → 一键保存；凭据用 DPAPI 加密。"""
from __future__ import annotations

import webbrowser
import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import cfg
from ...core.secret import protect
from ..theme import G, UI, W, theme, ui_font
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
        self.cb_provider.setFixedHeight(UI.FIELD_HEIGHT)
        self.cb_provider.setAccessibleName("邮箱服务商")
        self.cb_provider.setFont(ui_font(12))
        self.cb_provider.currentIndexChanged.connect(self._provider_changed)

        self.e_user = LineEdit("邮箱地址，例如 name@qq.com")
        self.e_pass = LineEdit("授权码 / 应用专用密码")
        self.e_pass.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.e_name = LineEdit("账户备注（可选）")
        self.e_host = LineEdit("IMAP 服务器")
        self.e_port = LineEdit("993")
        self.e_port.setFixedWidth(70)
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
        self.b_pick = QtWidgets.QComboBox()
        self.b_pick.setAccessibleName("切换托管账户或新增")
        self.b_pick.setFixedHeight(32)
        self.b_pick.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.b_pick.activated.connect(self._choose)
        self._results = {}
        self.b_del = PillButton("删除账户", G.TRASH, height=30)
        self.b_del.clicked.connect(self._delete)
        self.l_status = ElidedLabel("选择服务商，输入邮箱和授权码即可；服务器地址会自动配置。")
        self.l_status.setFont(ui_font(10.5))
        self.l_status.setWordWrap(False)
        self.l_status.setMinimumWidth(0)
        self.l_status.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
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
        self._buttons = QtWidgets.QGridLayout()
        self._buttons.addWidget(self.b_save, 0, 0)
        self._buttons.addWidget(self.b_del, 0, 2)
        self._buttons.setColumnStretch(1, 1)
        self._narrow = False
        lay = vbox(
            self.b_pick,
            row("服务商", self.cb_provider, self.b_adv),
            row("邮箱", self.e_user),
            self.row_pass,
            row("备注", self.e_name),
            self.row_host,
            self._buttons,
            self.l_status,
            None, spacing=UI.GAP, margins=(20, 76, 20, 34))
        self.setLayout(lay)
        self._provider_changed(0)
        theme.changed.connect(self._style)
        self._style()
        self.refresh()

    def adapt_width(self, width):
        narrow = width < UI.NARROW
        if narrow == self._narrow:
            return
        self._narrow = narrow
        self.height = 468 if narrow else 448
        self.layout().setContentsMargins(12 if narrow else 20, 76, 12 if narrow else 20, 34)
        for label in self._labels:
            label.setFixedWidth(47 if narrow else 66)
        self.b_adv.setMaximumWidth(106 if narrow else 170)

    def _style(self):
        fg = theme.qss_color(theme.text2())
        for lab in self._labels:
            lab.setStyleSheet(f"color:{fg};background:transparent;")
        self.l_status.setStyleSheet(f"color:{fg};background:transparent;")
        bg, ink, selected = theme.menu_qss()
        self.cb_provider.setStyleSheet(
            f"QComboBox{{background:{theme.qss_color(theme.card())};border:1px solid {theme.qss_color(theme.stroke(True))};"
            f"border-radius:{UI.FIELD_RADIUS}px;padding:0 12px;color:{theme.text().name()};}}"
            f"QComboBox:focus{{border-color:{theme.accent_text().name()}}}"
            f"QComboBox QAbstractItemView{{background:{bg};color:{ink};selection-color:{ink};selection-background-color:{selected};}}")
        self.b_pick.setStyleSheet(self.cb_provider.styleSheet())
        self.update()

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
        if "@" not in s or self._idx() == len(PROVIDERS)-1:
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
        if self.b_pick.view().isVisible():
            return
        self.b_pick.clear()
        self.b_pick.addItem("＋ 新增邮箱账户")
        for account in self._accounts:
            name = account.get('name') or account.get('user', '')
            result = self._results.get(self._identity(account), '未检查')
            self.b_pick.addItem(f"{result}   /   {name}   ·   {account.get('user', '')} @ {account.get('host', '')}")
            self.b_pick.setItemData(self.b_pick.count()-1, self.b_pick.itemText(self.b_pick.count()-1),
                                    QtCore.Qt.ItemDataRole.ToolTipRole)
        if self._accounts and not getattr(self, '_new', False):
            self.b_pick.setCurrentIndex(self._sel + 1)
            if not getattr(self, '_loaded', False):
                self._choose(self._sel + 1)
        self.b_del.setEnabled(self.b_pick.currentIndex() > 0)

    @staticmethod
    def _identity(item):
        return (str(item.get('user', '')).casefold(), str(item.get('host', '')).casefold())

    def _choose(self, index):
        self._loaded = True
        self._new = index == 0
        self.b_del.setEnabled(not self._new)
        self.e_pass.clear()
        self.e_name.clear()
        self.e_user.clear()
        if self._new:
            self.cb_provider.setCurrentIndex(0)
            self._provider_changed(0)
            self.l_status.setText("输入邮箱地址和应用授权码，保存后开始检查。")
            return
        self._sel = index - 1
        a = self._accounts[self._sel]
        idx = next((i for i, provider in enumerate(PROVIDERS) if provider[1] == a.get('host')), len(PROVIDERS)-1)
        self.cb_provider.setCurrentIndex(idx)
        self.e_user.setText(str(a.get("user") or ""))
        self.e_name.setText(str(a.get("name") or ""))
        self.e_host.setText(str(a.get("host") or ""))
        self.e_port.setText(str(a.get("port") or 993))
        self.e_pass.clear()
        self.e_pass.setPlaceholderText("已保存凭据（留空表示不修改）；输入新授权码可更新")
        self.l_status.setText(f"已选择：{a.get('user', '')} @ {a.get('host', '')}")

    def _save(self):
        user = self.e_user.text().strip()
        pwd = self.e_pass.text().strip()
        host = self.e_host.text().strip()
        name = self.e_name.text().strip()
        try:
            port = int(self.e_port.text().strip() or 993)
        except ValueError:
            port = 0
        if not 1 <= port <= 65535:
            self.l_status.setText("端口须为 1 到 65535 的整数")
            return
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
        self._sel = accts.index(old) if old else len(accts)-1
        self._new = False
        self._loaded = False
        cfg.set("mail.imap", accts, save=True)
        self.refresh()
        self.e_pass.clear()
        if not cfg.get('access.mailcheck') or cfg.get('public.pause'):
            self.l_status.setText('账户已保存 · 请到模块中心开启邮箱检查')
            return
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
            mode = '实时推送' if summary.get('idle') else '定时检查'
            self._results[self._identity(r)] = "连接失败" if r.get("error") else f"{mode} · 未读 {int(r.get('unread') or 0)}"
            if r.get("error"):
                lines.append(f"{user}：连接失败（{r['error'][:70]}）")
            else:
                n = int(r.get("unread") or 0)
                lines.append(f"{user}：未读 {n} 封" if n else f"{user}：暂无未读邮件")
        if (summary or {}).get("thunderbird"):
            lines.append("Thunderbird 正在运行，本轮仅检查不重复提醒")
        stamp = time.strftime("%H:%M:%S", time.localtime(float((summary or {}).get("time") or time.time())))
        self.refresh()
        if any(r.get('error') for r in results):
            mode = '检查异常'
        self.l_status.setText(f"{mode} {stamp} · " + "；".join(lines))

    def _delete(self):
        if not self._accounts or self.b_pick.currentIndex() <= 0:
            return
        a = self._accounts[self._sel]
        user = str(a.get("user", ""))
        host = str(a.get("host", ""))
        if not self.confirm("删除账户", f"移除 {user}（{host}）的本机配置和已保存的授权码？\n此操作不会删除服务器上的邮件。"):
            return
        cfg.set("mail.imap", [x for x in self._accounts_load()
                              if not (str(x.get("user", "")).lower() == user.lower()
                                      and str(x.get("host", "")) == host)], save=True)
        if self.e_user.text().strip().casefold() == user.casefold():
            self.e_user.clear()
            self.e_pass.clear()
            self.e_name.clear()
            self._provider_changed(self._idx())
        self._loaded = False
        self._results.pop(self._identity(a), None)
        self.refresh()
        self.ctx.mailcheck.check()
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
        p.setPen(theme.text())
        p.drawText(18, 30, "邮箱托管")
        p.setFont(ui_font(10.5))
        p.setPen(theme.text2())
        p.drawText(18, 50, f"已托管 {len(self._accounts)} 个账户 · 仅检查未读邮件标题")
        paint_glass(p, QtCore.QRectF(8, 62, w - 16, h - 96), rad=UI.CARD_RADIUS, alpha=0.75)
        p.setPen(theme.text2())
        p.drawText(16, h - 12, "凭据仅在本机加密保存 · 不读取正文，不标记已读")
        p.end()
