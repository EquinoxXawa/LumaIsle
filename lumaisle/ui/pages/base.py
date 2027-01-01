# -*- coding: utf-8 -*-
from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from ..theme import theme
from ..widgets import animate_popup


class Page(QtWidgets.QWidget):
    key = "page"
    glyph = ""
    title = "页面"
    height = 300

    def __init__(self, ctx=None):
        super().__init__()
        self.ctx = ctx
        self.island = None
        self.active = False
        self.decision = None

    def adapt_width(self, width: int):
        """目标页布局前调用；不在逐帧绘制期间重排。"""

    def preferred_height(self) -> int:
        return self.height

    def set_height(self, h: int):
        if h != self.height:
            self.height = h
            if self.island is not None and self.island.stack.currentWidget() is self:
                self.island.page_size_changed()

    def visit_item(self, key):
        """场景直达：由有子视图的页面按稳定标识定位，不依赖行号。"""

    def on_show(self):
        self.active = True

    def on_settled(self):
        """面板展开、切页或尺寸变化结束。只在这里唤醒昂贵的外设查询。"""

    def on_hide(self):
        self.active = False
        if self.decision:
            self.decision.finish(restore=False)

    def confirm_time(self, title, current, proposed, accept, extra=None):
        from ..time_decision import TimeDecision
        if self.active and not self.decision:
            self.decision = TimeDecision(self, title, current, proposed, accept, extra)

    def confirm(self, title: str, message: str) -> bool:
        """破坏性操作必须显式确认；用户输入的账户名按纯文本显示。"""
        box = QtWidgets.QMessageBox(self)
        animate_popup(box)
        box.setStyleSheet(theme.dialog_style())
        box.setWindowTitle(title)
        box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        box.setText(message)
        box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
        box.button(QtWidgets.QMessageBox.StandardButton.Ok).setText(title)
        box.button(QtWidgets.QMessageBox.StandardButton.Cancel).setText("取消")
        box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Cancel)
        if self.island:
            self.island.locks.add("dialog")
        try:
            return box.exec() == QtWidgets.QMessageBox.StandardButton.Ok
        finally:
            if self.island:
                self.island.locks.discard("dialog")
            box.deleteLater()

    def want_focus(self):
        if self.island is not None:
            self.island.request_focus()
