# -*- coding: utf-8 -*-
import hashlib
import json
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import httpx

from lumaisle.core import hotfix_loader, update_policy
from lumaisle.core.version import APP_VERSION
from lumaisle.services import hotfix
from lumaisle.services.lyrics import LyricsService


def make_hotfix_zip(path: Path, version: str) -> Path:
    rel = "lumaisle/fix_demo.py"
    data = b"VALUE = 1\n"
    manifest = {"version": version, "files": {rel: hashlib.sha256(data).hexdigest()}}
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("hotfix.json", json.dumps(manifest, ensure_ascii=False))
        zf.writestr(rel, data)
    return path


class HotfixCompatibilityTests(unittest.TestCase):
    def test_only_current_base_version_allowed(self):
        legacy=APP_VERSION in ('1.5.2-hotfix','1.6.0')
        self.assertEqual(hotfix.compatible_version(APP_VERSION + ".1"),not legacy)
        self.assertEqual(hotfix.compatible_version(APP_VERSION + ".2"),not legacy)
        self.assertTrue(hotfix.compatible_version(APP_VERSION + ".3"))
        self.assertTrue(hotfix.compatible_version("v" + APP_VERSION + ".12"))
        self.assertFalse(hotfix.compatible_version("1.5.1.1"))
        self.assertFalse(hotfix.compatible_version("1.6.0.1"))
        self.assertFalse(hotfix.compatible_version(APP_VERSION))
        self.assertFalse(hotfix.compatible_version(""))

    def test_stage_rejects_incompatible_base(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            zp = make_hotfix_zip(root / "old.zip", "1.5.1.1")
            with mock.patch.object(hotfix, "VERSIONS_DIR", root / "versions"), \
                    mock.patch.object(hotfix, "STATE_PATH", root / "state.json"):
                with self.assertRaises(ValueError):
                    hotfix.stage_hotfix(zp)
                self.assertFalse((root / "state.json").exists())

    @mock.patch.object(update_policy, 'PUBLIC_KEY', '')
    def test_stage_accepts_current_base(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            version = APP_VERSION + ".99"
            zp = make_hotfix_zip(root / "ok.zip", version)
            with mock.patch.object(hotfix, "VERSIONS_DIR", root / "versions"), \
                    mock.patch.object(hotfix, "STATE_PATH", root / "state.json"):
                got = hotfix.stage_hotfix(zp)
                self.assertEqual(got, version)
                state = json.loads((root / "state.json").read_text(encoding="utf-8"))
                self.assertEqual(state["version"], version)

    def test_loader_ignores_stale_state(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            version = "1.5.1.1"
            rel = "lumaisle/fix_demo.py"
            data = b"VALUE = 1\n"
            base = root / "versions" / version
            (base / "lumaisle").mkdir(parents=True)
            (base / rel).write_bytes(data)
            state = {"version": version, "dir": f"versions/{version}",
                     "files": {rel: hashlib.sha256(data).hexdigest()}}
            state_path = root / "state.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            with mock.patch.object(hotfix_loader, "HOTFIX_DIR", root), \
                    mock.patch.object(hotfix_loader, "STATE_PATH", state_path):
                self.assertEqual(hotfix_loader.active_version(), "")
                self.assertIsNone(hotfix_loader.load_manifest())

    @mock.patch.object(update_policy, 'PUBLIC_KEY', '')
    def test_loader_accepts_current_state(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            version = APP_VERSION + ".7"
            rel = "lumaisle/fix_demo.py"
            data = b"VALUE = 1\n"
            base = root / "versions" / version
            (base / "lumaisle").mkdir(parents=True)
            (base / rel).write_bytes(data)
            state = {"version": version, "dir": f"versions/{version}",
                     "files": {rel: hashlib.sha256(data).hexdigest()}}
            state_path = root / "state.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            with mock.patch.object(hotfix_loader, "HOTFIX_DIR", root), \
                    mock.patch.object(hotfix_loader, "STATE_PATH", state_path):
                self.assertEqual(hotfix_loader.active_version(), version)
                manifest = hotfix_loader.load_manifest()
                self.assertIsNotNone(manifest)
                self.assertEqual(manifest[2], version)


class LyricsFallbackTests(unittest.TestCase):
    def _service(self, direct_status: int, proxy_status: int = 200):
        direct = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(direct_status, text="direct", request=request)), trust_env=False)
        proxy = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(proxy_status, json={"ok": True}, request=request)), trust_env=False)
        return types.SimpleNamespace(_client=direct, _proxy=proxy), direct, proxy

    def test_fallback_on_403(self):
        svc, a, b = self._service(403, 200)
        with a, b:
            resp = LyricsService._get(svc, "https://example.test/lyrics")
            self.assertEqual(resp.status_code, 200)

    def test_fallback_on_500(self):
        svc, a, b = self._service(500, 200)
        with a, b:
            resp = LyricsService._get(svc, "https://example.test/lyrics")
            self.assertEqual(resp.status_code, 200)

    def test_404_does_not_fallback(self):
        svc, a, b = self._service(404, 200)
        with a, b:
            resp = LyricsService._get(svc, "https://example.test/lyrics")
            self.assertEqual(resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
