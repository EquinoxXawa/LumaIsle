"""Offline First Landing regressions. No registration, deployment, or real startup."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lumaisle_installer_gui as gui
from PySide6 import QtWidgets, QtCore, QtGui, QtTest


class Landing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.enterContext(patch.object(gui, "reduce_motion", return_value=True))
        self.enterContext(patch.object(gui, "tone"))
        self.enterContext(patch.object(gui, "installed_directory", return_value=""))
        self.enterContext(patch.object(gui, "_silent_tasks", return_value="desktopicon"))
        self.spawn = self.enterContext(patch.object(gui.subprocess, "Popen"))
        self.backup = self.enterContext(patch.object(gui, "prepare_upgrade"))
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def window(self, preview=True, update_dir=""):
        win = gui.GlassInstaller(preview, update_dir)
        win.show()
        win.timer.stop()

        def close():
            win.phase = "done"
            win.close()
            win.deleteLater()

        self.addCleanup(close)
        return win

    def test_preview_never_deploys_or_starts(self):
        w = self.window()
        w.options.click()
        self.assertTrue(w.path_edit.isVisible())
        w.browse.click()
        w.checks[1].click()
        w.save.click()
        w.main_btn.click()
        self.assertEqual(w.phase, "installing")
        w.phase_at -= 6
        w.tick()
        self.assertEqual(w.phase, "done")
        w.main_btn.click()
        w.phase_at -= 1
        w.tick()
        w.tick()
        self.assertEqual(w.phase, "ready")
        self.spawn.assert_not_called()
        self.backup.assert_not_called()

    def test_protect_existing_files_and_reject_bad_paths(self):
        for bad in [".", "C:\\", "C:\\..\\dir", "C:\\COM1", r"\\server\LumaIsle", r"D:\a*"]:
            with self.assertRaises(ValueError):
                gui.check_target(bad, 0)
        if os.name != "nt":
            return
        (self.tmp / "important").write_text("keep")
        with self.assertRaises(ValueError):
            gui.check_target(str(self.tmp), 0)
        self.assertGreater(gui.check_target(str(self.tmp / "New"), 0), 0)
        with self.assertRaises(ValueError):
            gui.check_target(str(self.tmp / "New"), 10**17)

    def test_update_does_not_change_destination_or_startup(self):
        if os.name != "nt":
            self.skipTest("Windows paths")
        w = self.window(False, str(self.tmp))
        w.options.click()
        self.assertTrue(w.path_edit.isReadOnly())
        self.assertFalse(w.browse.isEnabled())
        self.assertFalse(w.checks[1].isEnabled())
        self.assertTrue(w.checks[0].isChecked())
        QtTest.QTest.keyClick(w, QtCore.Qt.Key_Escape)
        self.assertEqual(w.fold, 0)
        self.spawn.assert_not_called()

    def test_real_progress_never_substitutes_for_success(self):
        if os.name != "nt":
            self.skipTest("Windows installer")
        w = self.window(False)
        w.path_edit.setText(str(self.tmp / "fresh"))
        w.required = 0
        with patch.object(gui, "core_installer", return_value=self.tmp / "test.exe"):
            w.install()
            w.install()
            self.spawn.assert_called_once()
            self.backup.assert_called_once()
        self.assertIsNone(w.progress)
        self.assertFalse(w.close())
        w.progress = 1.0
        self.spawn.return_value.poll.return_value = 4
        w.poll_core()
        self.assertEqual(w.phase, "failed")
        self.assertIsNone(w.progress)
        self.assertTrue(w.main_btn.isEnabled())
        w._proc = MagicMock()
        w._proc.poll.return_value = 0
        w.poll_core()
        self.assertEqual(w.phase, "failed")

    def test_launch_failure_does_not_repeat_install(self):
        if os.name != "nt":
            self.skipTest("Windows shared memory")
        w = self.window(False)
        w.finish()
        self.spawn.side_effect = OSError("test")
        w.launch()
        self.assertEqual(w.phase, "launch_error")
        self.assertIsNone(w.slot)
        self.backup.assert_not_called()

    def test_windows_icon_frames(self):
        for name in ("lumaisle.ico", "lumaisle_tray.ico"):
            ico = QtGui.QIcon(str(gui.resource_dir() / "assets" / "brand" / name))
            self.assertTrue(
                {16, 20, 24, 32, 40, 48, 64, 128, 256}.issubset({s.width() for s in ico.availableSizes()})
            )
            for n in (16, 32, 256):
                self.assertFalse(ico.pixmap(n, n).isNull())


if __name__ == "__main__":
    unittest.main()
