"""登录任务与传统 Run 的互斥测试，不写本机自启设置。"""
import unittest
from unittest.mock import Mock, patch

from lumaisle import app


class AutostartTests(unittest.TestCase):
    def test_task_scope(self):
        definition = Mock()
        definition.Principal.configure_mock(UserId="tester", LogonType=3, RunLevel=0)
        definition.Actions.Count = definition.Triggers.Count = 1
        trigger = definition.Triggers.Item.return_value
        trigger.configure_mock(Type=9, Enabled=True, UserId=r"pc\tester")
        action = definition.Actions.Item.return_value
        exe, args = app._autostart_cmd()[1:].split('" ', 1)
        action.configure_mock(Type=0, Path=exe, Arguments=args, WorkingDirectory=str(app.ROOT))
        matches = lambda: app._matches_logon_task(definition, "tester", "PC")
        self.assertTrue(matches())
        for obj, field, value in ((action, "Path", "other.exe"), (action, "Arguments", "other.pyw"),
                                  (action, "WorkingDirectory", str(app.ROOT) + "-old"),
                                  (trigger, "UserId", r"pc\other"), (trigger, "Enabled", False),
                                  (definition.Actions, "Count", 2), (definition.Principal, "RunLevel", 1)):
            with self.subTest(field=field), patch.object(obj, field, value):
                self.assertFalse(matches())

    def test_disabled_task_survives_launch_and_toggle_does_not_write_run(self):
        task = Mock(Enabled=False)
        with patch.object(app, "_logon_task", return_value=task), patch.object(app.winreg, "OpenKey") as reg:
            app.fix_autostart()
            self.assertFalse(app.autostart_enabled())
            app.set_autostart(True)
            self.assertTrue(app.autostart_enabled())
            app.set_autostart(False)
            self.assertFalse(task.Enabled)
            reg.assert_not_called()

    def test_missing_task_uses_existing_registry_mode(self):
        with patch.object(app, "_logon_task", return_value=None), patch.object(app, "_registered_autostart") as read:
            read.return_value = app._autostart_cmd()
            self.assertTrue(app.autostart_enabled())
            read.return_value = ""
            self.assertFalse(app.autostart_enabled())

    def test_other_checkout_is_not_repaired(self):
        with patch.object(app, "_logon_task", return_value=None), patch.object(app, "_registered_autostart",
                return_value=f'"{app.ROOT}-old/run.pyw"'), patch.object(app, "set_autostart") as write:
            app.fix_autostart()
            write.assert_not_called()
