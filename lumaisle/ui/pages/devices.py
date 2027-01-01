"""只读设备报告。独立设备页和系统监控共用排序与阈值。"""
from PySide6 import QtCore

from ..horizon import Heading, Stream
from ..theme import G
from ..widgets import EmptyHint, IconButton, Label, vbox
from .base import Page
from ...core.config import cfg


def battery_rows(items):
    rows = []
    for d in items or []:
        level = d.get('level')
        if level is None:
            continue
        level = max(0, min(100, int(level)))
        name = d.get('name') or '无线设备'
        rows.append((level, (d.get('id') or name, G.BT, name, '建议充电' if level <= 20 else '设备上报电量',
                             f'{level}%', 'error' if level <= 20 else 'success', None)))
    return [row for _, row in sorted(rows, key=lambda pair: pair[0])]


class DeviceBatteryPage(Page):
    key, glyph, title, height = 'devices', G.POWER, '设备电量', 214

    def __init__(self, ctx):
        super().__init__(ctx)
        refresh = IconButton(G.REFRESH, 32, 15, '重新读取设备')
        refresh.clicked.connect(self._wake)
        self._restore = QtCore.QTimer(self, singleShot=True, timeout=lambda: self.set_items(ctx.devices.items))
        self.head = Heading('无线设备', '', refresh)
        self.rows = self.scroll = Stream('设备电量，电量低的排在前面')
        self.empty = EmptyHint('没有设备上报电量\n请检查蓝牙连接或设备是否支持标准电量报告', 12, level=2,
                           wrap=True, align=QtCore.Qt.AlignmentFlag.AlignCenter)
        self.setLayout(vbox(self.head, (self.rows, 1), (self.empty, 1),
                            Label('只读检测  /  蓝牙、HID 与手柄', 11, level=3), margins=(6, 0, 6, 6)))

    def _wake(self):
        self.head.hint.setText('正在读取…')
        self.ctx.devices.wake()
        self._restore.start(2000)

    def set_items(self, items):
        rows = battery_rows(items)
        self.rows.populate(rows)
        self.head.hint.setText(f'{len(rows)} 台  ·  按剩余电量排序')
        self.empty.setText('设备检测未启动 · 请到模块中心开启' if not cfg.get('access.devices') or cfg.get('public.pause') else '未发现可上报电量的设备 · 仅支持标准电量报告')
        self.empty.setVisible(not rows)
        self.rows.setVisible(bool(rows))
        self.set_height(max(214, 80 + 57 * min(6, len(rows))))

    def on_show(self):
        super().on_show()
        self.set_items(self.ctx.devices.items)
