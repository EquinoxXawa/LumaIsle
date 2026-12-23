# -*- coding: utf-8 -*-
"""设备电量页：展示蓝牙/HID 外设报告的电量，只读。"""
from __future__ import annotations

from ..theme import G, W
from ..widgets import Label, vbox
from .base import Page


class DeviceBatteryPage(Page):
    key, glyph, title, height = "devices", G.POWER, "设备电量", 214

    def __init__(self, ctx):
        super().__init__(ctx)
        self.head = Label("无线设备电量", 15, W.DemiBold)
        self.sub = Label("读取蓝牙 / HID 外设上报的电量，只读不改设备设置", 10.5, level=2, wrap=True)
        self.rows = Label("正在读取设备电量…", 13, W.DemiBold, level=1, wrap=True)
        self.foot = Label("支持在 Windows 中报告标准电池服务的蓝牙 / HID 设备；手机、2.4G 私有协议需额外适配。",
                          10, level=3, wrap=True)
        self.setLayout(vbox(self.head, self.sub, self.rows, self.foot,
                            spacing=7, margins=(22, 16, 22, 14)))
        self._items: list[dict] = []

    def set_items(self, items):
        self._items = list(items or [])
        if not self._items:
            self.rows.setText("未发现支持电量的无线设备")
            return
        lines = []
        for x in self._items[:5]:
            lvl = max(0, min(100, int(x.get("level", 0))))
            full = round(lvl / 10)
            bar = "●" * full + "○" * (10 - full)
            lines.append(f"{x.get('name', '设备')[:22]}   {lvl}%\n{bar}")
        self.rows.setText("\n".join(lines))

    def on_show(self):
        super().on_show()
        self.set_items(getattr(getattr(self.ctx, "devices", None), "items", []))
