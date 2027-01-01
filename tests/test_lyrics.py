import os
import unittest
from unittest.mock import patch

import httpx

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtWidgets

from lumaisle.services.lyrics import Lyrics, LyricsService


TRACK = {"app_name": "Spotify", "title": "富士山下", "artist": "Eason Chan",
         "album": "What's Going On...?", "duration": 259}


class LyricsTests(unittest.TestCase):
    def fetch(self, media, netease, records):
        def respond(request):
            if request.url.host == "music.163.com":
                if isinstance(netease, int):
                    return httpx.Response(netease)
                return httpx.Response(200, json=netease)
            self.assertEqual(request.url.host, "lrclib.net")
            self.assertEqual(request.url.params["track_name"], TRACK["title"])
            self.assertEqual(request.url.params["artist_name"], TRACK["artist"])
            self.assertIsNotNone(records, "LRCLIB unexpectedly queried")
            return httpx.Response(200, json=records)

        service = LyricsService()
        service._client.close()
        service._proxy.close()
        service._proxy = None  # 单元测试只使用 MockTransport，禁止回退请求真实网络
        with httpx.Client(transport=httpx.MockTransport(respond)) as service._client:
            return service._fetch(media)

    def test_netease_id_retains_translation(self):
        lyrics = self.fetch(dict(TRACK, song_id="123"),
                            {"lrc": {"lyric": "[00:07]Song"}, "tlyric": {"lyric": "[00:07]翻译"}}, None)
        self.assertEqual(lyrics.at(8), (0, "Song", "翻译"))

    def test_yrc_uses_original_as_translation_anchor_and_prefers_word_track(self):
        media = dict(TRACK, song_id='17')
        data = {'lrc': {'lyric': '[00:05]First!\n[00:09]Second'},
                'yrc': {'lyric': '[7000,1200](7000,1200,0)First\n[11100,1600](11100,1600,0)Second'},
                'tlyric': {'lyric': '[00:05]第一句\n[00:09]旧译文'},
                'ytlrc': {'lyric': '[11100,1600]第二句'}}
        lyrics = self.fetch(media, data, None)
        self.assertEqual(lyrics.trans, ['第一句','第二句'])
        self.assertEqual(lyrics.times, [7.,11.1])
        self.assertTrue(lyrics.words)

    def test_lrc_translation_with_drift_and_missing_lines(self):
        lyrics = Lyrics([(0.,'A'),(1.,'B'),(2.,''),(4.,'C')],[(.8,'乙'),(2.,'间隔'),(4.65,'丙')])
        self.assertEqual(lyrics.trans, ['', '乙', '', '丙'])

    def test_bilingual_fallback_preserves_both_rows(self):
        record = dict(trackName=TRACK['title'], artistName=TRACK['artist'], duration=259,
                      syncedLyrics='[00:01]Demo\n[00:01]示例')
        lyrics = self.fetch(TRACK, 503, [record])
        self.assertEqual(lyrics.at(1.), (0, 'Demo', '示例'))
        self.assertFalse(lyrics.retry_translation)

    def test_fallback_selects_synced_recording(self):
        record = {"trackName": TRACK["title"], "artistName": TRACK["artist"], "albumName": TRACK["album"],
                  "duration": 259, "syncedLyrics": "[00:12]Matched"}
        records = [dict(record, syncedLyrics=None), dict(record, artistName="Cover", syncedLyrics="[00:00]Cover"),
                   dict(record, duration=299, syncedLyrics="[00:00]Live"), record]
        for media, response in [(TRACK, {"result": {"songs": []}}), (TRACK, 503),
                                (dict(TRACK, song_id="123"), {"uncollected": True})]:
            with self.subTest(response=response):
                lyrics = self.fetch(media, response, records)
                self.assertIsNotNone(lyrics)
                self.assertEqual(lyrics.at(13), (0, "Matched", ""))

    def test_unrelated_netease_hit_does_not_mask_lrclib(self):
        # A song of equal length alone is insufficient evidence to fetch its lyrics.
        response = {"result": {"songs": [{"id": 2, "name": "Different title", "duration": 259000}]},
                    "lrc": {"lyric": "[00:01]Wrong song"}}
        self.assertIsNone(self.fetch(TRACK, response, []))

    def test_timeline_jitter_keeps_same_key(self):
        # 播放器刚启动时 duration 偶发为 0，不能让同一首歌反复换 key、重新抓取并闪烁。
        self.assertEqual(LyricsService.key(dict(TRACK, duration=0)), LyricsService.key(TRACK))

    def test_transient_provider_error_is_not_a_negative_hit(self):
        for bad in ({"code": 502}, {}, {"result": None}):
            with self.subTest(response=bad), self.assertRaises(ValueError):
                self.fetch(TRACK, bad, [])
        record = dict(trackName=TRACK["title"], artistName=TRACK["artist"],
                      duration=259, syncedLyrics="[00:00]Demo")
        self.assertTrue(self.fetch(TRACK, {"code": 502}, [record]))


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.svc = s = LyricsService()
        self.addCleanup(s._direct.close)
        self.addCleanup(s._proxy.close)
        self.addCleanup(s.reset)
        self.jobs = []
        self.events = []
        self.key = s.key(TRACK)
        self.result = Lyrics([(0, "Demo")], [])
        s.ready.connect(lambda k: self.events.append(("ready", k)))
        s.failed.connect(lambda k: self.events.append(("failed", k)))
        jobs = patch("lumaisle.services.lyrics.run_bg", side_effect=lambda f, m, **kw: self.jobs.append((m, kw)))
        jobs.start()
        self.addCleanup(jobs.stop)
        cfg = patch("lumaisle.services.lyrics.cfg.get", return_value=True)
        cfg.start()
        self.addCleanup(cfg.stop)

    def test_auto_recovers_without_media_update(self):
        s = self.svc
        s.RETRY_MS = (10, 1000)
        s.get(TRACK)
        self.jobs[0][1]["on_error"](httpx.ReadTimeout("test"))
        self.assertFalse(s.cached(self.key))
        self.assertEqual(self.events, [])
        loop = QtCore.QEventLoop()
        s._retry_timer.timeout.connect(loop.quit)
        QtCore.QTimer.singleShot(500, loop.quit)
        loop.exec()
        self.assertEqual(len(self.jobs), 2)
        self.jobs[1][1]["on_done"](self.result)
        self.assertEqual(self.events, [("ready", self.key)])
        self.assertIs(s.get(TRACK), self.result)
        self.assertFalse(s._retry_timer.isActive())

    def test_manual_retry_coalesces_and_preserves_duration(self):
        s = self.svc
        s.get(TRACK)
        for n in (1, 2):
            self.jobs[-1][1]["on_error"](OSError())
            self.assertEqual(s._retry_timer.interval(), s.RETRY_MS[n - 1])
            s.get(dict(TRACK, duration=0))
            self.assertEqual(len(self.jobs), n)
            self.assertTrue(s.retry_now(self.key))
            s.retry_now(self.key)
            self.assertEqual(len(self.jobs), n + 1)
            self.assertEqual(self.jobs[-1][0]["duration"], TRACK["duration"])
        self.assertEqual(self.events, [("failed", self.key)])
        self.jobs[-1][1]["on_done"](self.result)
        self.assertFalse(s.retry_now(self.key))
        self.assertIs(s.get(TRACK), self.result)

    def test_switch_discards_old_error_and_cancels_backoff(self):
        s = self.svc
        s.get(TRACK)
        s.get(dict(TRACK, title="Next"))
        self.jobs[0][1]["on_error"](OSError())
        self.assertFalse(s._retry_timer.isActive())
        self.jobs[1][1]["on_error"](OSError())
        self.assertTrue(s._retry_timer.isActive())
        s.get(TRACK)
        self.assertFalse(s._retry_timer.isActive())
        self.assertEqual(len(self.jobs), 3)
        s.reset()
        self.jobs[2][1]["on_done"](self.result)
        self.assertEqual(self.events, [])

    def test_missing_duration_does_not_poison_cache(self):
        s = self.svc
        s.get(dict(TRACK, duration=0))
        self.assertFalse(s.cached(self.key))
        self.assertFalse(self.jobs)
        s.get(TRACK)
        self.jobs[0][1]["on_done"](None)
        s.get(TRACK)
        self.assertTrue(s.cached(self.key))
        self.assertEqual(len(self.jobs), 1)
        self.assertFalse(s._retry_timer.isActive())
        s.get(dict(TRACK, title="Next"))
        s.get(TRACK)
        self.assertEqual(len(self.jobs), 3)

    def test_duration_arrives_during_id_lookup(self):
        m = dict(TRACK, song_id="123")
        self.svc.get(dict(m, duration=0))
        self.svc.get(m)
        self.assertEqual(len(self.jobs), 1)
        self.jobs[0][1]["on_done"](None)
        self.assertEqual(self.events, [])
        self.assertEqual(self.jobs[1][0], m)
        self.jobs[1][1]["on_done"](self.result)
        self.assertIs(self.svc.get(m), self.result)

    def test_artist_arriving_after_id_miss_enables_fallback(self):
        m = dict(TRACK, song_id="123")
        self.svc.get(dict(m, artist=""))
        self.jobs[0][1]["on_done"](None)
        self.svc.get(m)
        self.assertEqual(self.jobs[1][0], m)
        self.jobs[1][1]["on_done"](self.result)
        self.assertIs(self.svc.get(m), self.result)

    def test_recover_translation_without_clearing_visible_lines(self):
        s = self.svc
        s.get(TRACK)
        self.result.retry_translation = True
        self.jobs[0][1]['on_done'](self.result)
        self.assertIs(s.get(TRACK), self.result)
        self.assertTrue(s._retry_timer.isActive())
        s._retry_timer.stop()
        s._retry()
        self.assertIs(s.get(TRACK), self.result)
        richer = Lyrics([(0., 'Demo')], [(0., '示例')])
        self.jobs[1][1]['on_done'](richer)
        self.assertIs(s.get(TRACK), richer)
        self.assertFalse(s._retry_timer.isActive())
        self.assertEqual(self.events, [('ready',self.key),('ready',self.key)])

    def test_old_translation_does_not_replace_next_track(self):
        s = self.svc
        s.get(TRACK)
        self.result.retry_translation = True
        self.jobs[0][1]['on_done'](self.result)
        s._retry_timer.stop()
        s._retry()
        s.get(dict(TRACK, title='Next'))
        self.jobs[1][1]['on_done'](Lyrics([(0., 'Demo')], [(0., '示例')]))
        self.assertEqual(self.events, [('ready',self.key)])
