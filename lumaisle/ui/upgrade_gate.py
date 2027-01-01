"""Mandatory releases use a non-blocking application modal. Other desktop apps remain usable."""

from PySide6 import QtCore, QtGui, QtWidgets
from ..core.update_policy import RELEASE_URL
from ..core.version import APP_VERSION
from .theme import theme, W, G
from .widgets import Label, PillButton, hbox, vbox
from .horizon import Cape


class UpgradeGate(QtWidgets.QDialog):
    def __init__(self, ctx):
        super().__init__(None, QtCore.Qt.WindowType.Dialog | QtCore.Qt.WindowType.WindowStaysOnTopHint)
        self.ctx = ctx
        self.service = ctx.update
        self.setWindowTitle("光屿 · 必要更新")
        self.setWindowModality(QtCore.Qt.WindowModality.ApplicationModal)
        self.setMinimumWidth(330)
        self.resize(478, 318)
        self.setStyleSheet(theme.dialog_style())
        cover = Cape(86)
        self.heading = Label("需要更新", 19, W.DemiBold)
        cover.setLayout(hbox(self.heading, None, margins=(16, 0, 0, 0)))
        self.reason = Label("", 13, wrap=True)
        self.status = Label("", 12, level=2, wrap=True)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.setStyleSheet(
            "QProgressBar{background:rgba(132,162,192,48);border:none;border-radius:3px}QProgressBar::chunk{background:"
            + theme.accent.name()
            + ";border-radius:3px}"
        )
        self.check = PillButton("重新检查", G.REFRESH)
        self.action = PillButton("重试下载", primary=True)
        self.exit = PillButton("退出光屿")
        self.web = PillButton("发布页", G.OPEN)
        self.setLayout(
            vbox(
                cover,
                self.reason,
                self.status,
                self.bar,
                None,
                Label("只更新光屿。请先保存正在编辑的内容，确认后才安装并重启。", 11, level=2, wrap=True),
                hbox(self.exit, self.web, None, self.check, self.action),
                margins=(16, 16, 16, 16),
            )
        )
        self.check.clicked.connect(lambda: self.service.check(manual=True))
        self.exit.clicked.connect(lambda: QtWidgets.QApplication.quit())
        self.action.clicked.connect(self.run)
        self.web.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(RELEASE_URL + "/latest")))
        self.service.required_changed.connect(self.change)
        self.service.checking.connect(lambda: self.busy("正在确认最低支持版本…"))
        self.service.download_progress.connect(self.progress)
        self.service.downloaded.connect(lambda _: self.ready())
        self.service.download_failed.connect(self.failed)
        self.service.failed.connect(self.failed)

    def change(self, info):
        if not info:
            self.hide()
            return
        self.heading.setText("必要更新   /   v" + info["version"])
        self.reason.setText(f"当前 v{APP_VERSION}，最低支持 v{info['minimum']}。\n{info['reason']}")
        if self.service.downloaded_path:
            self.ready()
        else:
            self.busy("正在准备已签名的安装包…")
        if not self.isVisible():
            self.show()

    def busy(self, text):
        self.check.setEnabled(False)
        self.action.set_text("请稍候")
        self.action.setEnabled(False)
        self.status.setText(text)
        self.bar.setRange(0, 0)

    def progress(self, received, total):
        if not self.service.required:
            return
        self.busy(f"下载中  {received / 1048576:.1f} / {total / 1048576:.1f} MB")
        self.bar.setRange(0, 100)
        self.bar.setValue(int(100 * received / max(total, 1)))

    def ready(self):
        if not self.service.required:
            return
        self.status.setText("安装包已通过签名与完整性检查。")
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.check.setEnabled(True)
        self.action.set_text("安装并重启")
        self.action.setEnabled(True)

    def failed(self, message):
        if not self.service.required:
            return
        self.status.setText(str(message)[:140])
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.check.setEnabled(True)
        self.action.set_text("安装并重启" if self.service.downloaded_path else "重试下载")
        self.action.setEnabled(True)

    def run(self):
        self.busy("正在校验…" if self.service.downloaded_path else "正在连接…")
        if self.service.downloaded_path:
            self.service.install()
        else:
            self.service.download()

    def reject(self):
        if self.service.required:
            QtWidgets.QApplication.quit()
        else:
            super().reject()
