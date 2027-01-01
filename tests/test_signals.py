"""本地潮讯回归。全部使用虚构数据，不操作设备、真实账户或剪贴板。"""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6 import QtWidgets, QtCore, QtGui

from lumaisle.core.config import DEFAULTS, cfg, _preferences
from lumaisle.services.desktop_events import DesktopEvents
from lumaisle.ui.signal_flow import Badge, SignalFeed, protected, enabled
from lumaisle.ui.signal_preview import SignalPreview, SAMPLES
from lumaisle.ui.symbiosis import notice_row
from lumaisle.ui.theme import G


def badge(kind='message',text='示例消息',tone='info',**kw):
    return Badge(G.BELL,'示例',text,('msg',None),tone,source=kind,body=text,**kw)


class FlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for op in (patch.object(cfg,'data',deepcopy(DEFAULTS)),patch.object(cfg,'save')):
            op.start();self.addCleanup(op.stop)
        self.feed=SignalFeed()
        self.event=DesktopEvents()
        self.history=[]
        self.event.changed.connect(lambda *args:self.history.append(args))
        self.event.running=True

    def step(self,now,reading=False):
        self.feed.advance(now,reading,True,lambda b:b.body)
        return self.feed.current

    def test_privacy_interrupts_and_resumes_paused_message(self):
        f=self.feed
        f.submit(badge('mail','原通知'),3,0.)
        self.step(0);self.step(.5,True)
        f.submit(badge('agents','等待确认','warning'),3,1.)
        self.assertEqual(self.step(1.,True).body,'原通知')
        f.submit(badge('privacy'),3,1.1)
        self.assertEqual(self.step(1.2).source,'privacy')
        f.discard('privacy')
        self.assertEqual(self.step(1.3).source,'agents')
        f.dismiss()
        self.assertEqual(self.step(1.4).body,'原通知')

    def test_burst_is_bounded_and_not_replayed(self):
        f=self.feed
        for j in range(300):
            f.submit(badge('download',f'file-{j}.zip'),4,j/100.)
        self.assertEqual(len(f.queue),1)
        current=self.step(3.)
        self.assertEqual(current.count,300)
        self.assertEqual(len(current.samples),3)
        self.assertIn('file-299.zip',current.body)
        self.assertEqual(current.route,('msg','downloads'))
        cfg.set('signals.merge',False)
        for j in range(80):
            f.submit(badge('mail',str(j)),3,4.)
        f.submit(badge('privacy'),5,4.1)
        self.assertLessEqual(len(f.queue),16)
        self.assertEqual(self.step(4.2).source,'privacy')
        self.assertEqual(self.step(111.).source,'download')  # 被抢占的阅读项恢复一次。
        self.assertIsNone(self.step(129.))

    def test_no_merging_while_reading(self):
        self.feed.submit(badge('mail','A'),3,0.)
        self.step(0);self.step(.2,True)
        self.feed.submit(badge('mail','B'),3,1.)
        self.assertEqual(self.step(1.,True).body,'A')
        self.feed.dismiss()
        self.assertEqual(self.step(2.).body,'B')

    def test_mask_scrubs_queued_data_and_routes(self):
        f=self.feed
        self.assertTrue(protected([dict(kind='screen')]))
        self.assertFalse(protected([dict(kind='mic')]))
        for k in ['translate','mail','download','capture','agents']:
            f.submit(badge(k,'Personal content',payload='Personal content',actions=(('copy','copy'),)),4,1.)
        self.step(1.);f.redact()
        for b in [f.current,*[x.badge for x in f.queue]]:
            self.assertNotIn('Personal content',str(b))
            self.assertEqual(b.route,('@close',None))
            self.assertFalse(b.actions)
            self.assertEqual(notice_row(b,True).label,'已保护')

    def test_vip_preference_does_not_leave_device(self):
        cfg.set('signals.vip','example@invalid.test')
        self.assertNotIn('vip',_preferences(cfg.data)['signals'])
        cfg.set('signals.enabled',False)
        self.assertTrue(enabled('privacy'))
        self.assertFalse(enabled('proxy'))
        self.assertFalse(enabled('volume'))

    def test_per_source_switches(self):
        for group,source in [('tools','translate'),('network','proxy'),('controls','brightness'),('update','hotfix'),('download','transfer')]:
            self.assertTrue(enabled(source))
            cfg.set('signals.'+group,False)
            self.assertFalse(enabled(source))

    def test_hardware_changes_not_initial_snapshots(self):
        device={'E:\\': (32*2**30,64*2**30)}
        battery=SimpleNamespace(percent=21,power_plugged=False,secsleft=600)
        self.event._done((3,{}, {},battery))
        self.assertFalse(self.history)
        self.event._done((1,device, {'C:':(2**30,99)},SimpleNamespace(percent=19,power_plugged=False,secsleft=560)))
        self.assertEqual([r[0] for r in self.history],['network','storage','storage','power'])
        self.history.clear()
        self.event._done((3,{}, {'C:':(2**30,99)},None))
        self.assertEqual([r[0] for r in self.history],['network','storage'])
        self.assertIn('互联网已连接',self.history[0])

    def test_high_load_requires_continuity_and_hysteresis(self):
        with patch('lumaisle.services.desktop_events.time.monotonic') as clock:
            for t in (0,1,31,36,41,46,51,56):
                clock.return_value=t;self.event.perf({'cpu':97})
            self.assertFalse(self.history)
            for t in (61,65,69):
                clock.return_value=t;self.event.perf({'cpu':99})
            self.assertEqual(len(self.history),1)
            self.event.perf({'cpu':50});self.assertFalse(self.event.warnings)

    def test_weather_mail_and_network_dedupe(self):
        with patch('lumaisle.services.desktop_events.time.time',return_value=1000):
            for value in (.2,.85,.85):
                self.event.weather(dict(ok=True,city='城市',hourly=[dict(time=1800,pop=value)]))
        for error in ('断开','断开',''):
            self.event.mail({'results':[dict(user='demo',host='test',error=error)]})
        for v in (True,False,False):
            self.event.radio(dict(wifi_available=True,wifi_on=v))
        self.assertEqual([r[0] for r in self.history],['weather','error','mail','wifi'])

    def test_preview_has_no_external_actions(self):
        widget=SignalPreview();widget.resize(560,156)
        self.addCleanup(widget.deleteLater)
        image=QtGui.QImage(560,156,QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        with patch('winsound.PlaySound') as sound,patch.object(QtGui.QDesktopServices,'openUrl') as url:
            for n in range(len(SAMPLES)):
                widget.replay(n);widget.since-=1;widget.render(image)
                self.assertFalse(widget.timer.isActive())
            sound.assert_not_called();url.assert_not_called()

    def test_windows_power_messages_ignore_baseline_and_duplicates(self):
        import ctypes
        from lumaisle.services.power_events import PowerEvents,BRIGHTNESS,SAVER
        events=PowerEvents()
        def send(key,value):
            data=ctypes.create_string_buffer(key+(4).to_bytes(4,'little')+value.to_bytes(4,'little'))
            return events.handle(ctypes.addressof(data))
        self.assertIsNone(send(BRIGHTNESS,60))
        self.assertIsNone(send(BRIGHTNESS,60))
        self.assertEqual(send(BRIGHTNESS,74),('brightness',74))
        self.assertIsNone(send(SAVER,0))
        self.assertEqual(send(SAVER,1),('saver',1))

    def test_copy_existing_destination_not_overwritten(self):
        import tempfile
        from pathlib import Path
        from lumaisle.services.file_copy import FileCopy
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'例子.txt';dest=Path(directory)/'副本.txt'
            source.write_bytes(b'one')
            self.assertTrue(FileCopy.copy(source,dest,lambda _:None)[0])
            source.write_bytes(b'two')
            self.assertFalse(FileCopy.copy(source,dest,lambda _:None)[0])
            self.assertEqual(dest.read_bytes(),b'one')
            self.assertEqual(source.read_bytes(),b'two')

    def test_qr_and_ocr_boundary(self):
        from lumaisle.services.short_qr import matrix
        from lumaisle.services.local_ocr import recognize
        from pathlib import Path
        for n,size in ((16,21),(31,25),(52,29),(77,33),(105,37)):
            qr=matrix('x'*n)
            self.assertEqual(len(qr),size)
            self.assertFalse(any(None in row for row in qr))
        with self.assertRaises(ValueError):
            matrix('x'*106)
        with self.assertRaises(ValueError):
            recognize(__file__,Path(__file__).parent)
