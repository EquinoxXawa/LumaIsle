"""流光歌词：纯合成时间轴，不连接播放器或歌词服务。"""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from lumaisle.services.lyrics import Lyrics, parse_lrc_words
from lumaisle.services.media import MediaService
from lumaisle.ui import lyric_flow as flow
from lumaisle.ui.anim import Motion
from lumaisle.ui.compact import CompactView
from lumaisle.ui.pages.lyrics_view import LyricsPage
from lumaisle.ui.theme import theme, relative_luminance

Qt = QtCore.Qt


class FlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        pref = patch.object(Motion, 'reduced', False)
        pref.start()
        self.addCleanup(pref.stop)
        c = self.compact = CompactView()
        c.set_view('music')
        c.set_media(dict(title='Demo', playing=True, has_session=True, duration=30, can_seek=True))
        c.media_pos = Mock(return_value=2.)
        c.set_lyrics(Lyrics([(0., 'Demo'), (5., '示例二'), (10., '示例三')], [(5., 'Two')]))

    def test_enhanced_lrc_respects_release_and_gap(self):
        lines, words = parse_lrc_words('[00:01]<00:01>A<00:02><00:03>B<00:04>\n[00:10]C')
        self.assertEqual(words[0], [(1., 2., 'A'), (3., 4., 'B')])
        lyrics = Lyrics(lines, [], words)
        self.assertEqual(flow.cursor(lyrics, 0, 2., 19), flow.cursor(lyrics, 0, 2.8, 19))
        self.assertAlmostEqual(flow.cursor(lyrics, 0, 5., 19)[0], flow.width('AB', 19), delta=.1)

    def test_english_letter_timestamps_lift_whole_word(self):
        lyrics = Lyrics([(0., 'AV')], [], [[(0., 1., 'A'), (1., 2., 'V')]])
        a, lift1 = flow.cursor(lyrics, 0, .6, 18)
        b, lift2 = flow.cursor(lyrics, 0, 1.3, 18)
        self.assertLess(a, b)
        self.assertEqual(lift1[:2], lift2[:2])
        self.assertGreater(lift1[2], 0)
        self.assertAlmostEqual(lift1[1], flow.width('AV', 18), delta=.1)

    def test_untimed_and_mismatched_tokens_use_line_progress(self):
        for words in (None, [[(0., .5, 'other')]]):
            lyrics = Lyrics([(0., 'Demo'), (4., 'Test')], [], words)
            x, lift = flow.cursor(lyrics, 0, 1., 18)
            self.assertIsNone(lift)
            self.assertAlmostEqual(x, flow.width('Demo', 18)/4)
        self.assertLess(flow.transition(Lyrics([(0., 'A'), (.3, 'B')], []), 0), .15)

    def test_long_lines_follow_time_without_wrap(self):
        for Motion.reduced in [False, True]:
            offsets = [flow.follow(1100., 320., x) for x in range(1101)]
            self.assertEqual(offsets[0], 0.)
            self.assertEqual(offsets[-1], -780.)
            self.assertEqual(offsets, sorted(offsets, reverse=True))
            for x, offset in enumerate(offsets):
                self.assertTrue(0 <= x+offset <= 320)

    def test_width_leads_long_line_and_holds_before_shrinking(self):
        c = self.compact
        c.set_lyrics(Lyrics([(0., 'A'), (5., '测'*80), (9., 'B')], []))
        narrow = c._phrase_width(1., 10.)
        wide = c._phrase_width(4.6, 13.6)
        self.assertGreater(wide, narrow)
        self.assertEqual(c._phrase_width(9.1, 18.1), wide)
        self.assertEqual(c._phrase_width(10., 19.), narrow)

    def test_cover_color_is_readable_and_optional(self):
        c = self.compact
        Motion.reduced = True
        art = QtGui.QImage(48, 48, QtGui.QImage.Format.Format_RGB32)
        art.fill(QtGui.QColor('#ea5e34'))
        c.set_cover(art)
        self.assertIsNotNone(c.light.new)
        a, b = (relative_luminance(color) for color in (c.light.ink(), theme.tint()))
        self.assertGreaterEqual((max(a, b)+.05)/(min(a, b)+.05), 4.5)
        c.set_cover(None)
        self.assertIsNone(c.light.new)

    def test_click_and_keyboard_seek_require_capability_and_apply_offset(self):
        c = self.compact
        Motion.reduced = True
        c.lyric_offset_ms = 500
        ctx = SimpleNamespace(media=Mock(), island=SimpleNamespace(compact=c))
        page = LyricsPage(ctx)
        self.addCleanup(page.deleteLater)
        self.addCleanup(page.on_hide)
        page.resize(540, page.preferred_height())
        page.on_show()
        page.grab()
        point = page._rows[1].center().toPoint()
        QtTest.QTest.mouseClick(page, Qt.MouseButton.LeftButton, pos=point)
        ctx.media.seek.assert_called_once_with(4.5)
        QtTest.QTest.keyClick(page, Qt.Key.Key_Down)
        QtTest.QTest.keyClick(page, Qt.Key.Key_Return)
        self.assertEqual(ctx.media.seek.call_count, 2)
        c.media['can_seek'] = False
        page.refresh()
        QtTest.QTest.mouseClick(page, Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual(ctx.media.seek.call_count, 2)
        self.assertFalse(MediaService._can_seek(None))
        self.assertFalse(MediaService._can_seek(SimpleNamespace(controls=None)))
        self.assertTrue(MediaService._can_seek(SimpleNamespace(controls=SimpleNamespace(is_playback_position_enabled=True))))

    def test_preview_keeps_the_line_visible_at_the_first_timestamp(self):
        c = self.compact
        c.set_lyrics(Lyrics([(5., 'Preview')], []))
        image = QtGui.QImage(380, 46, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        with patch.object(c, '_paint_pair', wraps=c._paint_pair) as draw:
            with QtGui.QPainter(image) as painter:
                for t in [4.75, 4.9]:
                    c.media_pos.return_value = t
                    c._paint_media(painter, QtCore.QRectF(image.rect()), 1.)
                    self.assertGreater(draw.call_args.args[-2], .6)
