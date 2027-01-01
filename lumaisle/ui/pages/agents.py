"""本地任务信号流，只读查看，不代替用户操作会话。"""
from PySide6 import QtCore, QtWidgets

from ..horizon import Heading, Stream
from ..theme import G, theme, ui_font
from ..workfeed import task_key
from ..widgets import EmptyHint, IconButton, Label, Segmented, vbox
from .base import Page


class AgentPage(Page):
    key, glyph, title, height = 'agents', G.CHAT, 'Agent', 220
    statuses = {'need': ('需处理', 'warning'), 'working': ('进行中', 'info'),
                'done': ('已完成', 'success'), 'stopped': ('已停止', 'warning'), 'failed': ('失败', 'error'), 'idle': ('空闲', '')}

    def __init__(self, ctx):
        super().__init__(ctx)
        self.items = []
        self.filtered = []
        scan = IconButton(G.REFRESH, 32, 15, '扫描本机任务')
        scan.clicked.connect(self._request_scan)
        self.head = Heading('任务', '只读 · 本机', scan)
        self.tabs = Segmented(['全部', '需处理', '进行中', '已完成'])
        self.tabs.setMinimumWidth(0)
        self.tabs.changed.connect(lambda _: self._filter(reset=True))
        self.rows = self.scroll = Stream('本地任务')
        self.rows.currentRowChanged.connect(self._select)
        self.detail = QtWidgets.QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName('任务摘要')
        self.detail.setTabChangesFocus(True)
        self.detail.setFont(ui_font(12))
        self.detail.setFixedHeight(108)
        self.empty = EmptyHint('', 13, level=2, align=QtCore.Qt.AlignmentFlag.AlignCenter, wrap=True)
        self._scan_timer = QtCore.QTimer(self, singleShot=True, timeout=self._request_scan)
        self.setLayout(vbox(self.head, self.tabs, (self.rows, 1), (self.empty, 1), self.detail,
                            spacing=6, margins=(4, 0, 4, 3)))
        theme.changed.connect(self._style)
        self._style()
        self._filter()

    def _style(self):
        self.detail.setStyleSheet(f'QPlainTextEdit{{background:{theme.qss_color(theme.card())};color:{theme.text().name()};'
                                  f'padding:7px;border-radius:12px;border:1px solid {theme.qss_color(theme.stroke())}}}'
                                  f'QPlainTextEdit:focus{{border-color:{theme.accent.name()}}}')

    def set_data(self, items):
        order = {key: j for j, key in enumerate(self.statuses)}
        self.items = sorted(items or [], key=lambda d: order.get(d.get('status'), 3))
        self.set_height(430 if self.items else 220)
        self._filter()

    def _filter(self, reset=False):
        selected = (None, 'need', 'working', 'done')[self.tabs.index]
        self.filtered = [d for d in self.items if not selected or d.get('status') == selected]
        rows = []
        for d in self.filtered:
            label, tone = self.statuses.get(d.get('status'), self.statuses['idle'])
            provider = str(d.get('provider') or '本机')
            title = str(d.get('title') or '未命名任务')
            uid = task_key(d)
            if d.get('pending'):
                label += f" · {d['pending']}"
            rows.append((uid, G.CHAT, title, provider + '   /   ' + str(d.get('result') or d.get('task') or d.get('summary') or label).splitlines()[0],
                         label, tone, None))
        self.rows.populate(rows, reset=reset)
        self.head.hint.setText(f'只读  ·  {len(rows)} 项  /  {sum(d.get("status") == "need" for d in self.items)} 项需处理')
        self.empty.setVisible(not rows)
        self.empty.setText('没有符合条件的任务' if self.items else '暂无本地任务 · 在模块中心授权 Agent 或开启本机任务接入')
        self.rows.setVisible(bool(rows))
        self.detail.setVisible(bool(rows))
        self._select(self.rows.currentRow())

    def has_turn(self, info):
        key = task_key(info)
        turn = info.get('turn_id') or info.get('last_turn')
        return bool(turn and any(task_key(d) == key and (d.get('turn_id') or d.get('last_turn')) == turn
                                 and d.get('status') == info.get('status') for d in self.items))

    def visit_item(self, key):
        self.tabs.set_index(0)
        self._filter(reset=True)
        if key in self.rows.keys:
            self.rows.setCurrentRow(self.rows.keys.index(key))
            self.rows.scrollToItem(self.rows.currentItem())
        else:
            self.rows.setCurrentRow(-1)
            self.head.hint.setText('该任务已不在当前列表')

    def _select(self, j):
        d = self.filtered[j] if 0 <= j < len(self.filtered) else {}
        duration = d.get('duration_ms')
        timing = f'  ·  耗时 {duration/1000:.1f} 秒' if duration is not None else ''
        content = '\n'.join(str(s) for s in (d.get('result') or d.get('task') or d.get('summary'),
                              (d.get('title') or '')+timing, d.get('cwd')) if s)
        if self.detail.toPlainText() != content:
            self.detail.setPlainText(content)

    def on_settled(self):
        self._scan_timer.start(30)

    def on_hide(self):
        self._scan_timer.stop()
        super().on_hide()

    def _request_scan(self):
        if self.active:
            self.ctx.agents.scan()
