"""自绘开场/退场与可随时中断的演示，不调节真实设备。"""

from __future__ import annotations
from PySide6 import QtCore, QtGui, QtWidgets
from ..core.config import cfg
from .anim import Motion, smooth
from . import deck
from .lyric_flow import alpha, pool
from .theme import theme, G, UI
from .shape import body_path, edge_corners, neck_path
from .signal_flow import Badge, protected


class Presence(QtCore.QObject):
    def __init__(self, island):
        super().__init__(island)
        self.i = island
        self.leaving = False
        self.guide_pending = False
        self.handoff = False
        self.replay_timer = QtCore.QTimer(self, singleShot=True, interval=500, timeout=self._replay_now)
        self.active = False
        self.bypass = False
        self.progress = 0.0
        self.animation = QtCore.QVariantAnimation(self, startValue=0.0, endValue=1.0)
        self.animation.valueChanged.connect(self.step)
        self.animation.finished.connect(self.finish)
        self.demo = QtCore.QTimer(self, interval=3300, timeout=self.next_sample)
        self.sample = None
        self.sequence = []
        island.expanded_changed.connect(self.interrupt)

    def enabled(self):
        return (
            not Motion.reduced
            and cfg.get("effects.enabled", True)
            and cfg.get("effects.level", 2) > 0
            and cfg.get("public.intro", True)
            and cfg.get("public.performance") != "minimal"
            and not self.i.edge_strip
            and not self.i._fs_hidden
        )

    def begin(self, leaving=False):
        if self.leaving:
            return
        if not self.enabled() or self.i.expanded:
            if leaving:
                QtWidgets.QApplication.quit()
            return
        self.animation.stop()
        self.leaving = leaving
        self.active = True
        self.bypass = False
        self.progress = 0.0
        self.animation.setDuration(410 if leaving else 1040)
        self.animation.start()
        self.i.update()

    def guide_after_intro(self):
        self.guide_pending = True
        if not self.active:
            QtCore.QTimer.singleShot(0, self._open_guide)

    def _open_guide(self):
        if not self.guide_pending:
            return
        self.guide_pending = False
        i = self.i
        if not (self.leaving or i.expanded or i.orbit.current or protected(i.compact.privacy)):
            self.handoff = self.enabled() and not self.bypass
            i.follow("welcome")
            self.handoff = self.handoff and i.expanded

    def replay(self):
        i = self.i
        if not self.enabled() or i.pinned() or i.orbit.current or protected(i.compact.privacy):
            i.follow("welcome")
            return
        i.collapse()
        i._await_leave = True
        self.replay_timer.start()

    def _replay_now(self):
        if self.i.expanded or self.leaving or self.i.mode != "anchored":
            return
        self.begin()
        self.guide_after_intro()

    def quit(self):
        if self.leaving:
            return
        if self.i.expanded and self.enabled():
            self.i._leave_panel(animate=False)
            self.i.sw.snap(self.i.target_size()[0])
            self.i.sh.snap(self.i.target_size()[1])
            self.i._update_geometry(force=True)
        self.begin(True)

    def step(self, value):
        self.progress = value
        self.i.update()

    def finish(self):
        self.active = False
        self.i.update()
        if self.leaving:
            QtWidgets.QApplication.quit()
        elif self.guide_pending:
            self._open_guide()

    def interrupt(self, expanded):
        if not expanded:
            self.handoff = False
            return
        self.replay_timer.stop()
        self.guide_pending = False
        if self.active:
            self.animation.stop()
            self.finish()
        self.stop_demo()

    def paint(self, p):
        if not self.active:
            return False
        i = self.i
        if i.compact.privacy or i.orbit.current or i.mode != "anchored" or not self.enabled():
            # Keep the animation completion callback (including quit), never obscure a live alert.
            self.bypass = True
        if self.bypass:
            return False
        t = 1.0 - self.progress if self.leaving else self.progress
        if t >= 0.76:
            return False
        r = i.body
        center = r.center()
        # First the light gathers, then the glass follows it to the real island edges.
        bud = min(86.0, r.width())
        spread = smooth((t - 0.32) / 0.44)
        w = 8 + (bud - 8) * smooth(t / 0.33) + (r.width() - bud) * spread
        h = 3 + (r.height() - 3) * smooth((t - 0.065) / 0.31)
        box = QtCore.QRectF(0, 0, w, h)
        box.moveCenter(center)
        # Only the two attached corners flatten. Grow the same concave neck as the idle shell.
        radius = min(w / 2, h / 2, theme.studio("radius", UI.PANEL_RADIUS))
        contact = smooth((spread - 0.26) / 0.55)
        edge = i.neck_edge
        radii = tuple(radius * (1 - contact) if attached else radius for attached in edge_corners(edge))
        shape = body_path(box, radii)
        if edge and spread > 0.81:
            from .island import FILLET

            horizontal = edge in ("top", "bottom")
            line = {"top": box.top(), "bottom": box.bottom(), "left": box.left(), "right": box.right()}[edge]
            neck = neck_path(
                edge,
                line,
                center.x() if horizontal else center.y(),
                w if horizontal else h,
                0.0,
                0.0,
                1.0,
                FILLET * smooth((spread - 0.81) / 0.19),
                0.0,
            )
            shape = shape.united(neck)
        p.save()
        i._paint_glass(p, shape, crossfade=False)
        p.strokePath(shape, QtGui.QPen(alpha(theme.accent, 0.88 - 0.66 * smooth(t / 0.7)), 1.2))
        p.setClipPath(shape)
        glow = 1.0 - smooth((t - 0.24) / 0.52)
        for side in (-1, 1):
            pt = center + QtCore.QPointF(side * (w / 2 - 4), 0)
            pool(p, pt, 24 + 22 * spread, theme.accent, glow * 0.9)
            pool(p, pt, 7, theme.text(), glow * 0.72)
        self._face(p, t, 1.0)
        p.restore()
        return True

    def _face(self, p, t, opacity):
        if t <= 0.13 or opacity <= 0.0:
            return
        r, c = self.i.body, self.i.compact
        start = r.center()
        mode = c.mode()
        target = start
        if mode == "pet":
            shift = c._work_width("pet") / 2 if c._extra_work("pet") else c.pet_offset()
            target = start - QtCore.QPointF(shift, 1)
        elif mode in ("idle", "media"):
            cells = deck.layout(c, "music" if mode == "media" else "idle", r)
            if "pet" in cells:
                target = cells["pet"].center() - QtCore.QPointF(0, 0.5)
        travel = 0.0 if self.guide_pending else smooth((t - 0.40) / 0.38)
        here = start * (1.0 - travel) + target * travel
        lift = 0.12 + smooth((t - 0.16) / 0.185) * 1.02 - 0.14 * smooth((t - 0.345) / 0.105)
        p.save()
        p.setOpacity(opacity * smooth((t - 0.13) / 0.1))
        p.translate(here)
        p.scale(1.0, lift)
        c.pet.paint(p, 0.0, 0.0, 1.0, 1.0, c.look, c.near)
        p.restore()

    def reveal(self, p):
        # Cross-fade in place with the actual compact layout, including custom arrangements.
        if self.bypass:
            return 1.0
        t = 1.0 - self.progress if self.leaving else self.progress
        if self.guide_pending and not self.leaving:
            # Keep the face on screen for the hand-off instead of flashing the clock.
            self._face(p, t, 1.0)
            return 0.0
        opacity = smooth((t - 0.76) / 0.24)
        self._face(p, t, 1.0 - opacity)
        return opacity

    def start_demo(self):
        i = self.i
        if (
            i.pinned()
            or i.edge_strip
            or i.quiet
            or protected(i.compact.privacy)
            or i.scene_silent
            or cfg.get("orbit.mode") != "auto"
            or not cfg.get("signals.enabled", True)
        ):
            return False
        self.sequence = [
            (G.DOWN, "下载", "示例文件已保存 · 24 MB"),
            (G.CHECK, "任务", "地图整理完成，等待查看。"),
            (G.IMAGE, "截图", "可在设备上选择识字、暂存或复制。"),
            (G.BELL, "计时", "专注时间结束，休息一下吧。"),
        ]
        i.collapse()
        i._await_leave = True
        self.demo.start(550)
        return True

    def stop_demo(self):
        self.demo.stop()
        self.sequence = []
        orbit = self.i.orbit
        if self.sample is not None:
            orbit.queue[:] = [q for q in orbit.queue if q.badge is not self.sample]
            if orbit.current is self.sample:
                orbit.dismiss()
        self.sample = None

    def next_sample(self):
        i = self.i
        if (
            not self.sequence
            or i.expanded
            or i.quiet
            or i._fs_hidden
            or i.scene_silent
            or i.orbit.queue
            or not cfg.get("signals.enabled", True)
            or cfg.get("orbit.mode") != "auto"
            or i.edge_strip
            or (i.orbit.current and i.orbit.current is not self.sample)
            or protected(i.compact.privacy)
        ):
            self.stop_demo()
            return
        if i.orbit.current is self.sample:
            i.orbit.dismiss()
        glyph, title, body = self.sequence.pop(0)
        self.sample = Badge(
            glyph,
            "演示 · " + title,
            "",
            ("@close", None),
            source="demo",
            body=body,
            actions=(("结束演示", "stop_demo"),),
        )
        i.orbit.submit(self.sample, 3.3)
        i._kick()
        self.demo.start(3300)
