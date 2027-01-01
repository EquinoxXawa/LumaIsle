"""公众版回归，仅使用合成数据、MockTransport 和一次性目录。"""

import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets
from lumaisle.core import config, secret
from lumaisle.core.config import cfg, DEFAULTS, _preferences
from lumaisle.core.preferences import sensitive, OPTIONAL
from lumaisle.services.media_profile import classify, nearby
from lumaisle.services.task_inbox import read_tasks
from lumaisle.services.media import MediaService, _PLAYING
from lumaisle.services.notify import NotifyService
from lumaisle.services.translation_profiles import translate, profile, validate
from lumaisle.ui.pages.music_room import load_local


class PublicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.d = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(cfg, "data", copy.deepcopy(DEFAULTS)))
        for name, file in [("CONFIG_PATH", "config.json"), ("CONFIG_BACKUP", "config.backup.json")]:
            self.enterContext(patch.object(config, name, self.d / file))

    def test_first_install_is_opt_in(self):
        new = config.Config()
        self.assertTrue(new.first_install)
        self.assertFalse(any(new.get("access." + k) for k in OPTIONAL))
        self.assertFalse(new.get("media.online") or new.get("media.netease_log") or new.get("agents.preview"))
        self.assertEqual(new.get("stocks.watchlist"), [])
        self.assertEqual(new.get("weather.city"), "")
        self.assertFalse(config.Config().first_install)

    def test_upgrading_does_not_reset_existing_users(self):
        config.CONFIG_PATH.write_text(
            json.dumps(dict(weather=dict(city="Demo"), agents=dict(enabled=False), hub=dict(layout="work")))
        )
        old = config.Config()
        self.assertEqual(old.get("weather.city"), "Demo")
        self.assertEqual(old.get("hub.layout"), "work")
        self.assertFalse(old.get("agents.enabled"))
        self.assertTrue(old.get("access.clipboard"))

    def test_import_public_export_has_no_credential_or_path(self):
        sample = dict(
            media=dict(library="private", ignored=["private"], netease_log=True),
            access=dict(agents=True),
            translate=dict(profile=dict(key_enc="private")),
            public=dict(sdk=True),
        )
        data = _preferences(sample)
        self.assertNotIn("private", str(data))
        self.assertNotIn("sdk", data["public"])
        self.assertNotIn("access", data)

    def test_protect_old_key(self):
        cfg.set("translate.api_key", "fictional-example", False)
        self.assertEqual(secret.migrate_keys(cfg), 1)
        self.assertEqual(secret.configured_key(cfg, "translate"), "fictional-example")
        self.assertNotIn("fictional-example", config.CONFIG_PATH.read_text(encoding="utf8"))

    def test_dpapi_failure_preserves_config(self):
        cfg.set("weather.api_key", "demo", False)
        with patch.object(secret, "unprotect", return_value="invalid"):
            with self.assertRaises(ValueError):
                secret.migrate_keys(cfg)
        self.assertEqual(cfg.get("weather.api_key"), "demo")

    def test_sensitive_filter(self):
        for s in ("验证码：123456", "password=example", "Bearer demo", "123456", "1234 5678 9012 3456"):
            self.assertTrue(sensitive(s))
        self.assertFalse(sensitive("明天在海边见。"))

    def test_media_type_and_override(self):
        for app, kind in [
            ("Spotify.exe", "music"),
            ("QQMusic.exe", "music"),
            ("AppleMusic", "music"),
            ("chrome.exe", "other"),
            ("Zoom.exe", "meeting"),
            ("bilibili", "video"),
        ]:
            self.assertEqual(classify(dict(app_id=app, title="Demo"), {}), kind)
        self.assertEqual(classify(dict(app_id="chrome.exe"), {"chrome.exe": "music"}), "music")
        self.assertEqual(classify(dict(title="Demo (Instrumental)"), {}), "instrumental")

    def test_player_handover(self):
        def session(app):
            return SimpleNamespace(
                source_app_user_model_id=app,
                get_playback_info=lambda: SimpleNamespace(playback_status=_PLAYING),
            )

        a, b = session("Spotify"), session("chrome")
        service = MediaService()
        service._session = a
        self.assertIs(service._choose([b, a]), a)
        cfg.set("media.priority", ["chrome"], False)
        self.assertIs(service._choose([b, a]), a)
        service._candidate_at -= 2
        self.assertIs(service._choose([b, a]), b)
        cfg.set("media.ignored", ["chrome"], False)
        self.assertIs(service._choose([b]), None)
        cfg.set("hub.pinned_player", "Spotify", False)
        self.assertIs(service._choose([a, b]), a)

    def test_user_provided_text_formats(self):
        cases = {
            "vtt": "WEBVTT\n\n00:01.500 --> 00:04.000\n<b>Test</b>",
            "srt": "1\r\n00:00:01,500 --> 00:00:04,000\r\nTest",
            "ttml": '<tt><body><p begin="1500ms"><span>Test</span></p></body></tt>',
            "lrc": "[00:01.50]Test",
            "yrc": "[1500,2000](1500,2000,0)Test",
        }
        for ext, s in cases.items():
            p = self.d / ("demo." + ext)
            p.write_text(s, encoding="utf8", newline="\n")
            result = load_local(p)
            self.assertEqual(result.at(1.6)[1], "Test", ext)
            self.assertEqual(result.at(0.8)[1], "", ext)
        p = self.d / "demo.txt"
        p.write_text("plain", encoding="utf-16")
        self.assertEqual(load_local(p), "plain")

    def test_directory_prefers_artist_and_rejects_ambiguous(self):
        m = {"title": "Demo", "artist": "Artist"}
        (self.d / "demo.lrc").touch()
        p = self.d / "Artist - Demo.srt"
        p.touch()
        self.assertEqual(nearby(self.d, m)["main"], str(p))
        p.with_suffix(".ttml").touch()
        with self.assertRaises(ValueError):
            nearby(self.d, m)
        self.assertFalse(nearby(self.d, dict(m, title="../Demo")))

    def test_inbox_is_bounded_data_only(self):
        p = self.d / "sample.json"
        p.write_text(json.dumps(dict(title="Build", status="working", progress=72)))
        self.assertEqual(read_tasks(self.d, time.time())[0]["title"], "Build · 72%")
        p.write_text(json.dumps(dict(title="Build", status="done", command="ignored")))
        self.assertFalse(read_tasks(self.d, time.time()))
        p.write_text(json.dumps(dict(title="Build", status="done")))
        self.assertFalse(read_tasks(self.d, time.time() + 86500))

    def test_notification_policy(self):
        svc = NotifyService()
        row = (1, "Discord", 123, "toast", "<toast><text>Test</text></toast>")
        self.assertNotIn("text", svc._event_from_row(row, {}))
        cfg.set("notify.policies", {"Discord": "off"}, False)
        self.assertIsNone(svc._event_from_row(row, {}))
        cfg.set("notify.policies", {"Discord": "full"}, False)
        self.assertEqual(svc._event_from_row(row, {})["text"], "Test")

    def test_no_credential_reuse(self):
        for url in ["http://example.org", "https://user@example.org", "https://example.org?token=no"]:
            with self.assertRaises(ValueError):
                validate("compat", url, "demo")
        with self.assertRaises(ValueError):
            profile(
                {"provider": "compat", "base": "https://old", "key_enc": "demo"},
                "compat",
                "https://new",
                "demo",
                "",
                "en",
            )

    def test_translation_adapters_offline(self):
        def response(r):
            if "deepl" in r.url.host:
                return httpx.Response(200, json={"translations": [{"text": "ok"}]})
            if "googleapis" in r.url.host:
                return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
            if r.url.host == "127.0.0.1":
                self.assertNotIn("Authorization", r.headers)
            return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            for provider in ("compat", "ollama", "gemini", "deepl"):
                settings = profile({}, provider, "https://example.org", "demo", "example", "en")
                self.assertEqual(translate(client, settings, "test"), "ok")

    def test_missing_winrt_enum_does_not_interrupt_player(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock

        class Props:
            title = "Demo"
            artist = "Test"
            album_title = "Sample"

            @property
            def playback_type(self):
                raise ModuleNotFoundError("optional media enum unavailable")

        svc = MediaService()
        session = MagicMock(source_app_user_model_id="MusicBee.exe")
        session.try_get_media_properties_async = AsyncMock(return_value=Props())
        session.get_playback_info.return_value = SimpleNamespace(playback_status=_PLAYING, controls=None)
        session.get_timeline_properties.return_value = None
        svc._mgr = MagicMock()
        svc._mgr.get_sessions.return_value = [session]
        svc._read_cover = AsyncMock(return_value=None)
        cfg.set("media.netease_log", False, False)
        asyncio.run(svc._poll())
        self.assertEqual(svc.state["title"], "Demo")
        self.assertEqual(svc.state["kind"], "music")
        self.assertFalse(svc.state["can_toggle"] or svc.state["can_seek"])

    def test_installed_media_projection(self):
        from winrt.windows.media import MediaPlaybackType

        self.assertEqual((int(MediaPlaybackType.MUSIC), int(MediaPlaybackType.VIDEO)), (1, 2))

    def test_restore_groups_and_backup_do_not_drop_other_settings(self):
        profile = config.Config()
        profile.set("weather.city", "Demo")
        profile.set("hub.layout", "music")
        profile.reset_group("home")
        self.assertEqual(profile.get("weather.city"), "Demo")
        self.assertEqual(profile.get("hub.layout"), "companion")
        profile.restore_backup()
        self.assertEqual(profile.get("hub.layout"), "music")

    def test_dpapi_migration_covers_legacy_mail(self):
        cfg.set("mail.imap", [dict(user="example", password="synthetic")], False)
        self.assertEqual(secret.migrate_keys(cfg), 1)
        account = cfg.get("mail.imap")[0]
        self.assertNotIn("password", account)
        self.assertEqual(secret.unprotect(account["password_enc"]), "synthetic")
