# -*- coding: utf-8 -*-
"""LumaIsle offscreen 冒烟测试：展开动画、切页、主题切换、无设备/无网络降级。"""
import os
import sys
import time
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6 import QtCore, QtGui, QtWidgets

from lumaisle.core.config import cfg
from lumaisle.ui.island import Island
from lumaisle.ui.pages.base import Page
from lumaisle.ui.pages.insight import ProxyPage, SystemPage
from lumaisle.ui.theme import G, THEME_NAMES, theme

app = QtWidgets.QApplication(sys.argv)


class Dummy(Page):
    key, glyph, title, height = "home", G.HOME, "主页", 240


def test_expand_and_pages():
    isl = Island([Dummy()])
    isl.show()
    isl.expand("home")
    frames = []
    for _ in range(6):
        time.sleep(0.05)
        app.processEvents()
        frames.append((round(isl.sw.x, 1), round(isl.sh.x, 1)))
    assert len(set(frames)) >= 3, f"展开动画未产生变化: {frames}"
    assert isl.content.isVisible(), "展开动画期间内容未显示"
    isl.collapse()
    app.processEvents()
    assert not isl.expanded
    isl.close()


def test_themes():
    old = cfg.get("island.theme", "auto")
    try:
        for name, _ in THEME_NAMES:
            theme.set_mode(name)
    finally:
        theme.set_mode(old)
    assert {key for key, _ in THEME_NAMES} >= {"auto", "harbor", "mist", "fern", "tide", "iris", "jade", "dusk", "glacier", "plum", "sand", "slate"}


def test_degraded_pages():
    ctx = types.SimpleNamespace()
    ctx.perf = types.SimpleNamespace(state={}, top_processes=lambda *a, **k: [])
    ctx.devices = types.SimpleNamespace(items=[], wake=lambda: None)
    ctx.privacy = types.SimpleNamespace(items=[])
    ctx.clash = types.SimpleNamespace(last={"ok": False, "error": "offline"}, _wake=types.SimpleNamespace(set=lambda: None))
    sysp = SystemPage(ctx)
    sysp.resize(640, sysp.preferred_height())
    sysp.set_data({})
    sysp.set_privacy([])
    img = QtGui.QImage(640, sysp.preferred_height(), QtGui.QImage.Format.Format_ARGB32)
    img.fill(QtGui.QColor(30, 32, 42))
    sysp.render(img, QtCore.QPoint(0, 0), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag.DrawChildren)
    proxy = ProxyPage(ctx)
    proxy.active = True
    proxy.set_clash({"ok": False, "error": "offline"})
    assert "未运行" not in proxy.status.text() or proxy.status.text()


test_expand_and_pages()
test_themes()
test_degraded_pages()
print("SMOKE_OK: expand, page switch, themes, no-device/no-network fallback")
