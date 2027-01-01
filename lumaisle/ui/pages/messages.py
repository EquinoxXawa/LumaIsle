"""光屿动态：按来源检索、选中阅读；打开来源与清除未读为独立操作。"""
from __future__ import annotations

import time
from pathlib import Path
from PySide6 import QtGui
from PySide6 import QtCore, QtWidgets

from ..horizon import Heading, Stream
from ..theme import G, theme, ui_font
from ..widgets import EmptyHint, Label, LineEdit, PillButton, Segmented, fmt_bytes, hbox, vbox
from .base import Page
from ...core.config import cfg

Qt = QtCore.Qt


def _when(row):
    stamp = row.get('time')
    return time.strftime('%m/%d  %H:%M', time.localtime(stamp)) if stamp else ''


class MessagesPage(Page):
    key, glyph, title, height = 'msg', G.MESSAGE, '消息', 414

    def __init__(self, ctx):
        super().__init__(ctx)
        self._rows = []
        self._downloads = []
        self._tab = 0
        self.open_btn = PillButton('打开来源', G.OPEN, height=28)
        self.clear_btn = PillButton('全部已读', G.CHECK, height=28)
        self.open_btn.clicked.connect(self._open)
        self.clear_btn.clicked.connect(self._read)
        self.heading = Heading('消息', '', self.clear_btn)
        self.search = LineEdit('搜索来源、发件人或内容')
        self.search.setClearButtonEnabled(True)
        self.search.focus_wanted.connect(self.want_focus)
        self.tabs = Segmented(['全部', '聊天', '邮件', '其他', '下载'], height=32)
        self.tabs.setMinimumWidth(0)
        self.tabs.changed.connect(self._filter)
        self.search.textChanged.connect(lambda _: self.refresh(reset=True))
        self.feed = Stream('消息列表')
        self.feed.currentRowChanged.connect(self._select)
        self.feed.itemActivated.connect(lambda _: self.detail.setFocus())
        self.empty = EmptyHint('', 13, level=2, align=Qt.AlignmentFlag.AlignCenter, wrap=True)
        self.detail = QtWidgets.QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setTabChangesFocus(True)
        self.detail.setAccessibleName('选中内容')
        self.detail.setFixedHeight(77)
        self.detail.setFont(ui_font(13))
        self.summary = Label('', 12, level=2)
        theme.changed.connect(self._style)
        self._style()
        self.setLayout(vbox(self.heading, self.search, self.tabs, (self.feed, 1), (self.empty, 1),
                            hbox((self.summary, 1), self.open_btn), self.detail, spacing=6, margins=(4, 0, 4, 2)))
        self.refresh()

    def _style(self):
        self.detail.setStyleSheet(f'QPlainTextEdit{{color:{theme.text().name()};background:{theme.qss_color(theme.card())};'
                                  f'border:1px solid {theme.qss_color(theme.stroke())};border-radius:12px;padding:6px}}'
                                  f'QPlainTextEdit:focus{{border-color:{theme.accent_text().name()}}}')

    def set_downloads(self, active, recent):
        rows = [dict(d, kind='download', ongoing=live) for group, live in ((active, True), (recent, False))
                for d in group or []]
        if self._downloads != rows:
            self._downloads = rows
            if self.active and self._tab in (0, 4):
                self.refresh()

    @staticmethod
    def _entry(row):
        kind = row.get('kind', 'other')
        name = row.get('name') or {'mail':'邮件', 'qq':'QQ', 'wechat':'微信'}.get(kind, '通知')
        if kind == 'download':
            live = row['ongoing']
            text = ('正在下载   ·   ' + fmt_bytes(row.get('speed') or 0, True)) if live else '下载完成'
            if row.get('settling'):
                text = '正在保存'
            text += '   ·   ' + fmt_bytes(row.get('size') or 0)
            return (('download', row.get('path') or name), G.DOWN if live else G.CHECK, name, text,
                    ('保存中' if row.get('settling') else '下载中') if live else _when(row), 'info' if live else 'success', None)
        sender = row.get('sender') or row.get('from') or row.get('title') or name
        text = row.get('text') or row.get('subject') or '没有内容摘要，请在来源应用中查看。'
        return (row.get('event_id', id(row)), G.MAIL if kind == 'mail' else G.CHAT if kind in ('qq','wechat') else G.BELL,
                f'{name}  /  {sender}' if sender != name else name, text, _when(row), 'warning' if kind == 'mail' else '', None)

    def _filter(self, tab):
        self._tab = tab
        self.refresh(reset=True)

    def refresh(self, reset=False):
        query = self.search.text().strip().casefold()
        history = list(self.ctx.notify.history or [])
        source = self._downloads + history if self._tab == 0 else self._downloads if self._tab == 4 else history
        self._rows = []
        rows = []
        for row in source:
            kind = row.get('kind')
            group = 1 if kind in ('qq', 'wechat') else 2 if kind == 'mail' else 3
            if self._tab in (1, 2, 3) and group != self._tab:
                continue
            entry = self._entry(row)
            if query and query not in ' '.join(entry[2:5]).casefold():
                continue
            self._rows.append(row)
            rows.append(entry)
        unread = sum(self.ctx.notify.counts.values())
        self.heading.hint.setText(f'{unread} 未读  ·  {len(rows)} 条结果')
        self.clear_btn.setEnabled(bool(unread))
        self.feed.populate(rows, reset=reset)
        self.feed.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.empty.setText('没有匹配的消息，试试更短的关键词' if query else
                           '没有下载记录' if self._tab == 4 else '这里暂时没有消息')
        if not rows and not query and (cfg.get('public.pause') or not cfg.get('access.downloads' if self._tab==4 else 'access.notify')):
            self.empty.setText('当前来源未开启 · 请在模块中心选择需要的服务')
        self._select(self.feed.currentRow())

    def visit_item(self, key):
        download = isinstance(key, tuple) and key[0] == 'download'
        self.search.clear()
        self.tabs.set_index(4 if download or key=='downloads' else 2 if key=='mail' else 0)
        self._filter(self.tabs.index)
        if key in ('downloads','mail'):
            return
        if key in self.feed.keys:
            self.feed.setCurrentRow(self.feed.keys.index(key))
            self.feed.scrollToItem(self.feed.currentItem())
        else:
            self.feed.setCurrentRow(-1)
            self.heading.hint.setText('这条记录已不在列表中')

    def _select(self, index):
        valid = 0 <= index < len(self._rows)
        self.detail.setVisible(valid)
        self.summary.setVisible(valid)
        download = valid and self._rows[index].get('kind') == 'download'
        self.open_btn.setVisible(valid and self._rows[index].get('kind')!='other' and (not download or Path(self._rows[index].get('path') or '').is_absolute()))
        self.open_btn.set_text('打开目录' if download else '打开来源')
        if valid:
            row = self._rows[index]
            _, _, title, body, _, _, _ = self._entry(row)
            self.summary.setText(title)
            content = (row.get('path') or body) if row.get('kind') == 'download' else body
            if content != self.detail.toPlainText():
                self.detail.setPlainText(content)
        else:
            self.detail.clear()

    def _open(self):
        index = self.feed.currentRow()
        if 0 <= index < len(self._rows):
            kind = self._rows[index].get('kind')
            if kind == 'download':
                path = Path(self._rows[index].get('path') or '')
                if not path.is_absolute() or not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path.parent))):
                    self.heading.hint.setText('无法打开目录，请检查保存位置')
            elif kind:
                self.ctx.notify.open(kind)
                if self.island:
                    self.island.collapse()

    def _read(self):
        for kind, count in list(self.ctx.notify.counts.items()):
            if count:
                self.ctx.notify.clear(kind)
        self.refresh()

    def on_show(self):
        super().on_show()
        self.refresh()
