"""流境动效矩阵：离屏组件、虚构事件及真实绘制路径，不发系统动作。"""
import os
import unittest
from unittest.mock import patch
from copy import deepcopy

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6 import QtCore,QtGui,QtWidgets,QtTest
from lumaisle.core.config import cfg,DEFAULTS
from lumaisle.ui.anim import Motion
from lumaisle.ui.fluid_controls import paint_card
from lumaisle.ui.interaction_state import Interaction,FrameHandle
from lumaisle.ui.meter import Meter
from lumaisle.ui.reading import plan_for
from lumaisle.ui.signal_layout import button_rects,close_rect
from lumaisle.ui.signal_preview import SignalPreview,SAMPLES
from lumaisle.ui.symbiosis import Row
from lumaisle.ui.theme import G,theme
from lumaisle.ui.widgets import PillButton,IconButton,Slider,Segmented,EmptyHint

R=QtCore.QRectF


class FluidTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        for p in (patch.object(Motion,'reduced',False),patch.object(cfg,'data',deepcopy(DEFAULTS)),patch.object(cfg,'save')):
            p.start();self.addCleanup(p.stop)
        self.row=Row('privacy','\ue722','隐私保护','使用中',('settings','privacy'),'error',
                     'Windows 相机正在使用摄像头',(('访问记录','privacy'),('系统权限','permissions')))
        self.im=QtGui.QImage(900,350,QtGui.QImage.Format.Format_ARGB32_Premultiplied)

    def test_width_breakpoints_no_overlap_or_blank(self):
        for w in (226,280,320,359,360,410,519,520,580,700,768,872):
            plan=plan_for(self.row,w,False,True)
            r=R(0,0,w,plan.height)
            boxes=button_rects(r,plan,self.row.actions)
            self.assertEqual(plan.wide,w>=520)
            self.assertFalse(boxes[0][0].intersects(boxes[1][0]))
            for rect,key in boxes:
                self.assertTrue(r.contains(rect))
                self.assertFalse(close_rect(r,plan).intersects(rect))
            if not plan.wide:
                self.assertLessEqual(boxes[0][0].top()-(26+21*len(plan.lines)),11)
            else:
                self.assertLess(r.right()-boxes[-1][0].right(),60)

    def test_hover_press_and_retry_produce_different_frames(self):
        fx=Interaction();plan=plan_for(self.row,740,False,True);r=R(0,0,740,plan.height)
        boxes=button_rects(r,plan,self.row.actions);pos=boxes[0][0].center()
        def draw(now,ptr=None):
            fx.step(boxes,ptr,.085,True,now);self.im.fill(0)
            with QtGui.QPainter(self.im) as p:
                paint_card(p,r,self.row,plan,close_rect(r,plan),ptr,1.,1.,True,.55,fx=fx)
            return self.im.copy(boxes[0][0].toRect())
        a=draw(1.)
        b=draw(1.1,pos)
        fx.press('privacy',pos);c=draw(1.2,pos)
        fx.release();fx.feedback('privacy','error','重试');d=draw(1.3,pos)
        fx.feedback('privacy','success','已完成');e=draw(1.4,pos)
        for x,y in ((a,b),(b,c),(c,d),(d,e)):
            self.assertNotEqual(x,y)

    def test_lab_all_variants_are_local(self):
        lab=SignalPreview();self.addCleanup(lab.deleteLater);lab.resize(572,218)
        with patch.object(QtGui.QDesktopServices,'openUrl') as url,patch('winsound.PlaySound') as sound:
            for j in range(len(SAMPLES)):
                for w in range(3):
                    lab.layout_index=w
                    for action in ('enter','press','failure','success','exit','series'):
                        lab.replay(j,action);lab.since-=.41
                        self.im.fill(0);lab.render(self.im)
                        self.assertFalse(lab.timer.isActive())
            url.assert_not_called();sound.assert_not_called()

    def test_meter_animation_and_reduced_still(self):
        for kind in ('volume','brightness'):
            bar=Meter();bar.post(dict(type=kind,value=.68,name='测试'))
            def frame(t,animate):
                bar.step(t,.4,None,animate);bar.attach(R(0,0,600,50),False,R(0,0,600,220))
                self.im.fill(0)
                with QtGui.QPainter(self.im) as p:bar.paint(p)
                return self.im.copy()
            a=frame(bar.at+.2,True);b=frame(bar.at+.45,True)
            self.assertNotEqual(a,b)
            self.assertEqual(frame(bar.at+.7,False),frame(bar.at+1.1,False))
            frame(bar.at+3.,True);self.assertFalse(bar.kind)

    def test_shared_clock_stops_and_all_widgets_can_render(self):
        parent=QtWidgets.QWidget()
        layout=QtWidgets.QVBoxLayout(parent)
        controls=[PillButton('操作'),IconButton(G.GEAR),Slider(G.SUN),Slider(G.VOLUME),Segmented(['A','B']),EmptyHint('示例',wrap=True)]
        for w in controls:layout.addWidget(w)
        parent.resize(430,320);parent.show();self.addCleanup(parent.deleteLater)
        controls[0]._hover.to(1);controls[0]._kick();controls[2].set_value(.64);controls[4].set_index(1)
        QtTest.QTest.qWait(60);parent.render(self.im)
        self.assertTrue(controls[0]._timer.isActive())
        self.assertIs(controls[0]._timer._clock,controls[4]._t._clock)
        parent.hide();QtTest.QTest.qWait(65)
        self.assertFalse(any(w in FrameHandle._running for w in (controls[0]._timer,controls[2]._t,controls[4]._t)))
