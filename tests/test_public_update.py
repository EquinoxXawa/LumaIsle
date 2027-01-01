"""Offline publisher/consumer integration. Never uses the maintainer's private key."""

import base64
import json
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore, QtNetwork
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from lumaisle.core import update_policy as policy
from lumaisle.core.config import DEFAULTS, cfg
from lumaisle.services import updater
from lumaisle.ui.upgrade_gate import UpgradeGate


class Reply(QtCore.QObject):
    finished = QtCore.Signal()
    readyRead = QtCore.Signal()
    downloadProgress = QtCore.Signal(int, int)
    body = b""

    def readAll(self):
        content, self.body = self.body, b""
        return content

    def error(self):
        return QtNetwork.QNetworkReply.NetworkError.NoError

    def attribute(self, _):
        return 200

    def setReadBufferSize(self, _):
        pass

    def abort(self):
        self.finished.emit()


class PublicUpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes_raw().hex()
        for obj, field, value in [
            (policy, "PUBLIC_KEY", public),
            (updater, "PUBLIC_KEY", public),
            (updater, "DATA_DIR", self.root),
            (updater, "APP_VERSION", "2.1.2"),
            (cfg, "data", copy.deepcopy(DEFAULTS)),
        ]:
            self.enterContext(patch.object(obj, field, value))
        self.service = s = updater.UpdateService()
        s.installed = True
        self.addCleanup(s.stop)
        self.content = b"Synthetic installer, not executable"
        self.asset = self.root / "sample.bin"
        self.asset.write_bytes(self.content)
        self.reply = Reply()
        self.enterContext(patch.object(s._mgr, "get", return_value=self.reply))
        self.sign = lambda k, v: base64.b64encode(self.key.sign(policy.canonical(k, v))).decode()

    def release(self, minimum="0.0.0", target="3.0.0"):
        sha = policy.checksum(self.asset)
        name = f"LumaIsle-{target}-windows-x64.exe"
        fields = policy.policy_fields(target, minimum, sha, len(self.content), "兼容性更新")
        asset = dict(
            name=name,
            size=len(self.content),
            digest="sha256:" + sha,
            browser_download_url=f"{policy.RELEASE_URL}/download/v{target}/{name}",
        )
        return dict(
            tag_name="v" + target, body="更新内容\n" + policy.encode(fields, self.sign), assets=[asset]
        )

    def test_normal_major_change_remains_optional(self):
        self.service.accept(self.release())
        self.assertFalse(self.service.required or self.service._downloading)
        self.assertEqual(self.service.latest_info["notes"], "更新内容")

    def test_mandate_ignores_skips_and_optional_switch(self):
        cfg.data["update"].update(auto_check=False, skipped_version="3.0.0")
        self.service.accept(self.release("2.2.0"))
        self.assertTrue(self.service.required and self.service._downloading)
        self.reply.body = self.content
        self.reply.readyRead.emit()
        self.reply.finished.emit()
        self.assertEqual(Path(self.service.downloaded_path).read_bytes(), self.content)
        self.service.accept(self.release())
        self.assertFalse(self.service.required)

    def test_exact_threshold_and_checkout(self):
        self.assertFalse(policy.parse_release(self.release("2.1.2"), "2.1.2", True)["required"])
        self.assertFalse(policy.parse_release(self.release("3.0.0"), "2.0.0", False)["required"])
        self.assertEqual(policy.parse_release(self.release(), "3.1.0", True), {})

    def test_untrusted_payloads_fail_closed(self):
        for key, value in [
            ("body", "force=true"),
            ("prerelease", True),
            ("draft", True),
            ("tag_name", "v3.0.0.1"),
            ("tag_name", "v3.0.1"),
        ]:
            row = self.release()
            row[key] = value
            with self.assertRaises(ValueError):
                self.service.accept(row)
        for key, value in [
            ("size", 1234),
            ("name", "test.exe"),
            ("browser_download_url", "https://example.org/test.exe"),
            ("digest", "sha256:" + "0" * 64),
        ]:
            row = self.release()
            row["assets"][0][key] = value
            with self.assertRaises(ValueError):
                self.service.accept(row)
        self.assertFalse(self.service.required)

    def test_tampering_is_not_installed(self):
        self.service.accept(self.release("3.0.0"))
        self.reply.body = b"x" * len(self.content)
        self.reply.finished.emit()
        self.assertFalse(self.service.downloaded_path)
        self.assertTrue(self.service.required)
        self.assertFalse(list(self.root.rglob("*.part")))

    def test_recheck_before_launch(self):
        self.service.accept(self.release("3.0.0"))
        self.reply.body = self.content
        self.reply.finished.emit()
        Path(self.service.downloaded_path).write_bytes(b"changed")
        with (
            patch.object(updater, "run_bg", lambda fn, v, on_done, on_error: on_done(fn(v))),
            patch.object(updater.subprocess, "Popen") as popen,
        ):
            self.service.install()
            popen.assert_not_called()
            self.assertFalse(self.service.downloaded_path)

    def test_offline_expiry_and_gate(self):
        ctx = MagicMock()
        ctx.update = self.service
        gate = UpgradeGate(ctx)
        self.addCleanup(gate.deleteLater)
        self.service.accept(self.release("3.0.0"), cached_at=updater.time.time() - 120)
        self.assertTrue(gate.isVisible())
        self.assertFalse(gate.action.isEnabled())
        self.service.failed.emit("网络离线")
        self.assertTrue(gate.check.isEnabled())
        self.service._expire()
        self.assertFalse(gate.isVisible() or self.service.required)

    def test_invalid_policy(self):
        for minimum in ["bad", "v3.0.0", "4.0.0", "-1.0.0", "03.0.0"]:
            with self.assertRaises(ValueError):
                self.release(minimum)
        with self.assertRaises(ValueError):
            policy.policy_fields("3.0.0", "2.9.0", "a" * 64, 100, "")

    def test_signed_hotfix_stage_and_loader_reverify(self):
        import hashlib, zipfile
        from lumaisle.services import hotfix
        from lumaisle.core import hotfix_loader

        relative = "lumaisle/sample.py"
        content = b"EXAMPLE = True\n"
        fields = dict(
            version=hotfix.APP_VERSION + ".77", files={relative: hashlib.sha256(content).hexdigest()}
        )
        fields["signature"] = self.sign("hotfix", fields)
        archive = self.root / "sample.zip"

        def write():
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("hotfix.json", json.dumps(fields))
                z.writestr(relative, content)

        write()
        state = self.root / "state.json"
        with (
            patch.multiple(hotfix, STATE_PATH=state, VERSIONS_DIR=self.root / "versions"),
            patch.multiple(hotfix_loader, STATE_PATH=state, HOTFIX_DIR=self.root),
        ):
            hotfix.stage_hotfix(archive, "sha256:" + policy.checksum(archive), fields["version"])
            self.assertEqual(hotfix_loader.load_manifest()[2], fields["version"])
            altered = json.loads(state.read_text())
            altered["signature"] = "invalid"
            state.write_text(json.dumps(altered))
            self.assertIsNone(hotfix_loader.load_manifest())
            fields["signature"] = "invalid"
            write()
            with self.assertRaises(ValueError):
                hotfix.stage_hotfix(archive)

    def test_policy_must_be_signed_for_installed_build(self):
        with patch.object(policy, "PUBLIC_KEY", ""):
            release = self.release()
            release["body"] = "unsigned"
            with self.assertRaises(ValueError):
                policy.parse_release(release, "2.0.0", True)

    def test_replay_older_release_does_not_remove_requirement(self):
        self.service.accept(self.release("3.0.0"), cached_at=updater.time.time())
        with self.assertRaises(ValueError):
            self.service.accept(self.release(target="2.5.0"))
        self.assertTrue(self.service.required)

    def test_validated_installer_waits_for_user(self):
        with (
            patch.object(updater, "run_bg", lambda fn, v, on_done, on_error: on_done(fn(v))),
            patch.object(updater.subprocess, "Popen") as popen,
        ):
            self.service.accept(self.release("3.0.0"))
            self.reply.body = self.content
            self.reply.finished.emit()
            popen.assert_not_called()
            self.assertTrue(self.service.install())
            popen.assert_called_once()
            self.assertIn("--update", popen.call_args.args[0])
