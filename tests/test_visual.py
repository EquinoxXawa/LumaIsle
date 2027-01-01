"""第三批主题系统、预览事务与键盘微交互回归。"""
import copy
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtTest, QtWidgets

from lumaisle.core.config import DEFAULTS, cfg
from lumaisle.ui.anim import Motion
from lumaisle.ui.theme import THEME_NAMES, PALETTES, relative_luminance, resolve_mode, theme
from lumaisle.ui.widgets import IconButton, Segmented, Slider, ToggleSwitch
from lumaisle.ui.pages.settings import SettingsPage
from lumaisle.ui.pages.info import WeatherPage
from lumaisle.ui.pages.tools import FileDropList

Qt = QtCore.Qt


def contrast(a, b):
    la, lb = relative_luminance(a), relative_luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


class VisualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_new_collection_and_legacy_resolution(self):
        self.assertEqual(len(THEME_NAMES), 12)
        self.assertEqual(len(PALETTES), 11)
        expected = {"dark": "harbor", "light": "mist", "sky": "glacier",
                    "rouge": "plum", "brim-dracula": "harbor"}
        for old, new in expected.items():
            self.assertEqual(resolve_mode(old), new)
        self.assertEqual(resolve_mode("not-a-theme"), "auto")

    def test_palette_ink_contrast(self):
        old = theme.mode
        try:
            for key, _ in THEME_NAMES[1:]:
                with self.subTest(theme=key):
                    theme.set_mode(key)
                    self.assertGreaterEqual(contrast(theme.on_fg(), theme.accent), 4.5)
                    self.assertGreaterEqual(contrast(theme.pill_text(), theme.active_pill()), 4.5)
                    self.assertGreaterEqual(contrast(theme.accent_text(), theme.tint()), 4.5)
                    self.assertGreaterEqual(contrast(theme.text(), theme.tint()), 4.5)
        finally:
            theme.set_mode(old)

    def test_gallery_cancel_discards_preview_and_apply_persists_choice(self):
        old = theme.mode
        self.addCleanup(theme.set_mode, old)
        with patch.object(cfg, "data", copy.deepcopy(DEFAULTS)), patch.object(cfg, "save"):
            cfg.set("island.theme", "auto")
            ctx = MagicMock()
            ctx.island = None
            ctx.pages = {}
            ctx.lyric_px.return_value = 13
            page = SettingsPage(ctx)
            self.addCleanup(page.deleteLater)

            page._open_gallery()
            page.gallery.preview("sand")
            self.assertEqual(theme.mode, "sand")
            self.assertEqual(cfg.get("island.theme"), "auto")
            page.gallery.finished.emit(False)
            self.assertEqual(theme.mode, "auto")
            self.assertEqual(cfg.get("island.theme"), "auto")

            page._open_gallery()
            page.gallery.preview("jade")
            page.gallery.finished.emit(True)
            self.assertEqual(theme.mode, "jade")
            self.assertEqual(cfg.get("island.theme"), "jade")

    def test_custom_controls_are_keyboard_operable(self):
        slider = Slider("x")
        segment = Segmented(["A", "B", "C"])
        switch = ToggleSwitch("测试开关")
        icon = IconButton("x", 34)
        for widget in (slider, segment, switch, icon):
            widget.show()
            self.addCleanup(widget.deleteLater)
        slider.resize(260, 34)
        slider.set_value(0.5, animate=False)
        QtTest.QTest.keyClick(slider, Qt.Key.Key_Right)
        self.assertGreater(slider.value, 0.5)
        QtTest.QTest.keyClick(slider, Qt.Key.Key_End)
        self.assertEqual(slider.value, 1.0)

        QtTest.QTest.keyClick(segment, Qt.Key.Key_Right)
        self.assertEqual(segment.index, 1)
        QtTest.QTest.keyClick(segment, Qt.Key.Key_End)
        self.assertEqual(segment.index, 2)
        QtTest.QTest.keyClick(segment, Qt.Key.Key_Home)
        self.assertEqual(segment.index, 0)

        QtTest.QTest.keyClick(switch, Qt.Key.Key_Space)
        self.assertTrue(switch.isChecked())
        QtTest.QTest.keyClick(switch, Qt.Key.Key_Return)
        self.assertFalse(switch.isChecked())

    def test_slider_icon_click_is_separate_from_value_drag(self):
        slider = Slider("x")
        slider.resize(260, 34)
        slider.show()
        self.addCleanup(slider.deleteLater)
        calls = []
        slider.icon_clicked.connect(lambda: calls.append(True))
        QtTest.QTest.mouseClick(slider, Qt.MouseButton.LeftButton,
                                pos=QtCore.QPoint(8, slider.height() // 2))
        self.assertEqual(calls, [True])
        self.assertEqual(slider.value, 0.0)

    def test_weather_loading_and_empty_state_replaces_stale_city_chips(self):
        ctx = MagicMock()
        page = WeatherPage(ctx)
        self.addCleanup(page.deleteLater)
        self.assertEqual(page.err.text(), "正在载入天气数据…")
        self.assertTrue(page.body.isHidden())
        page.set_cities([{"name": "演示城市", "temp": 21, "icon": "01d"}])
        self.assertEqual(len(page.chips), 1)
        self.assertFalse(page.body.isHidden())
        page.set_cities([])
        self.assertEqual(page.chips, [])
        self.assertTrue(page.body.isHidden())
        self.assertIn("还没有城市", page.err.text())

    def test_drop_list_style_tracks_theme_changes(self):
        old = theme.mode
        self.addCleanup(theme.set_mode, old)
        widget = FileDropList()
        self.addCleanup(widget.deleteLater)
        theme.set_mode("harbor")
        dark = widget.styleSheet()
        theme.set_mode("mist")
        light = widget.styleSheet()
        self.assertNotEqual(dark, light)
        self.assertIn(theme.qss_color(theme.pill_text()), light)

    def test_reduced_motion_snaps_toggle_without_running_animation(self):
        old = Motion.reduced
        self.addCleanup(setattr, Motion, "reduced", old)
        Motion.reduced = True
        toggle = ToggleSwitch("减少动态效果")
        toggle.show()
        self.addCleanup(toggle.deleteLater)
        toggle.click()
        self.assertTrue(toggle.isChecked())
        self.assertEqual(toggle._value, 1.0)
        self.assertFalse(toggle._slide.state() == QtCore.QAbstractAnimation.State.Running)


if __name__ == "__main__":
    unittest.main()
