"""面板过渡和性能采样：不读取真实进程或桌面。"""
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtCore, QtWidgets, QtTest
from lumaisle.services.system import _ProcessCounters
from lumaisle.ui.history_plot import HistoryPlot, trend_path
from lumaisle.ui.island import _RevealEffect
from lumaisle.ui.pages.insight import SystemPage


class SmoothTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_counter_pairs_preserve_duplicate_names_and_reject_reused_slots(self):
        first = [('demo', 1), ('demo', 2), ('old', 3), ('_Total', 0)]
        second = [('demo', 1), ('demo', 2), ('old', 4), ('_Total', 0)]
        cpu = [('demo', 240), ('demo', 24), ('old', 80), ('_Total', 384)]
        mem = [('demo', 999), ('demo', 9999), ('old', 30), ('_Total', 11028)]
        rows = _ProcessCounters._join(first, second, cpu, mem, 8)
        self.assertEqual([(r['pid'], r['cpu'], r['mem']) for r in rows], [(1, 30, 999), (2, 3, 9999)])
        self.assertEqual(_ProcessCounters._join(first, second, cpu[1:], mem, 8), [])

    def test_process_switch_coalesces_sampling_and_does_not_steal_tab(self):
        ctx = MagicMock()
        ctx.perf.state = {'cpu': 10}
        ctx.devices.items = []
        page = SystemPage(ctx)
        self.addCleanup(page.deleteLater)
        self.addCleanup(page.on_hide)
        page.on_show()
        with patch('lumaisle.ui.pages.insight.run_bg') as worker:
            for j in [1, 0, 1, 2]:
                page.sections.set_index(j, True)
            self.assertEqual(worker.call_count, 1)
            worker.call_args.kwargs['on_done']([dict(name='demo', pid=5, cpu=1, mem=41)])
            self.assertEqual(page.sections.index, 2)
            page.sections.set_index(1, True)
            self.assertEqual(page.list.keys, [5])
            self.assertEqual(worker.call_count, 1)
            page.on_hide()
            self.assertFalse(page.ttimer.isActive())

    def test_first_expansion_frames_draw_content(self):
        for edge in ('left', 'right', 'top', 'bottom'):
            w = QtWidgets.QWidget()
            w.resize(320, 180)
            w.setStyleSheet('background: #ff0000')
            effect = _RevealEffect(w)
            w.setGraphicsEffect(effect)
            effect.edge = edge
            effect.body = QtCore.QRectF(60, 50, 200, 80)
            effect.clip.addRect(effect.body)
            effect.openness = .15
            frame = w.grab().toImage()
            dpr = frame.devicePixelRatio()
            pixel = frame.pixelColor(round(160*dpr), round(90*dpr))
            self.assertGreater(pixel.red(), pixel.green(), edge)
            self.assertGreater(pixel.alpha(), 60, edge)
            w.deleteLater()

    def test_chart_hits_samples_and_never_overshoots(self):
        values = [20, 20, 0, 90, 100, 35, 70, 0]
        path = trend_path([QtCore.QPointF(i, y) for i, y in enumerate(values)])
        for j in range(701):
            point = path.pointAtPercent(j / 700)
            index = min(6, max(0, int(point.x())))
            a, b = values[index:index+2]
            self.assertTrue(min(a,b)-1e-6 <= point.y() <= max(a,b)+1e-6)

    def test_chart_reuses_layer_for_cursor_and_handles_missing_samples(self):
        chart = HistoryPlot()
        self.addCleanup(chart.deleteLater)
        chart.resize(280, 113)
        chart.set_series('cpu', [0, None, 10, 90])
        chart.grab()
        cache = chart._chart.cacheKey()
        QtTest.QTest.keyClick(chart, QtCore.Qt.Key.Key_Left)
        self.assertEqual(chart._index, 1)
        chart.grab()
        self.assertEqual(chart._chart.cacheKey(), cache)
        chart.set_series('gpu', [])
        chart.grab()
        self.assertIsNone(chart._index)
        self.assertEqual(chart._points, [])
