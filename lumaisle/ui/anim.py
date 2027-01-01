# -*- coding: utf-8 -*-
"""弹簧动画：所有形变 / 位移都用阻尼弹簧，ratio < 1 时带弹性回弹。"""
from __future__ import annotations

import math
import time


class Motion:
    """统一的交互节拍：时间用秒，Qt 计时器用毫秒，弹簧为 (刚度, 阻尼比)。"""
    reduced = False  # 由应用入口同步系统和本地偏好
    @classmethod
    def configure(cls, preference):
        if isinstance(preference, bool):
            cls.reduced = preference
            return
        # 未手动选择时遵循 Windows 的“动画效果”开关。
        import ctypes
        enabled = ctypes.c_int(1)
        if hasattr(ctypes, "windll"):
            ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
        cls.reduced = not bool(enabled.value)

    FRAME_MS = 16
    PAGE_S = 0.18
    POPUP_MS = 125
    OPEN = (400, 1.0)
    CLOSE = (625, 1.0)
    RESIZE = (576, 1.0)
    HOVER = (720, 1.0)
    PRESS = (1350, 0.94)
    SELECT = (900, 1.0)
    TRACK = (1100, 0.84)
    DOCK = (380, 0.72)
    NECK = (640, 0.96)
    DRAG_PX = 6
    # 约 250 ms 以上通常是阻塞/唤醒，不在恢复时补绘几十帧。
    STALE_S = 0.25


class WheelSteps:
    """鼠标整刻度直接响应；精密滚轮和触控板只累计同方向的纵向输入。"""

    def __init__(self):
        self.reset()

    def reset(self):
        self.amount = 0.0
        self.last_input = self.last_step = 0.0
        self.pixels = False

    def feed(self, x, y, *, pixels=False):
        now = time.monotonic()
        if not y or abs(x) >= abs(y):
            self.amount = 0.0
            return 0
        if now - self.last_input > 0.22 or pixels != self.pixels or self.amount * y < 0:
            self.amount = 0.0
        self.last_input, self.pixels = now, pixels
        self.amount += y
        if abs(self.amount) < (48 if pixels else 120):
            return 0
        self.amount = 0.0
        if (pixels or abs(y) < 120) and now - self.last_step < 0.085:
            return 0
        self.last_step = now
        return 1 if y > 0 else -1

    def event(self, event):
        pixel = event.pixelDelta()
        delta = pixel if not pixel.isNull() else event.angleDelta()
        return self.feed(delta.x(), delta.y(), pixels=not pixel.isNull())


class Spring:
    __slots__ = ("x", "v", "target", "k", "c", "eps")

    def __init__(self, value: float = 0.0, stiffness: float = 300.0, ratio: float = 0.8, eps: float = 0.05):
        self.x = float(value)
        self.v = 0.0
        self.target = float(value)
        self.k = stiffness
        self.c = 2.0 * ratio * math.sqrt(stiffness)
        self.eps = eps

    def tune(self, stiffness: float, ratio: float):
        self.k = stiffness
        self.c = 2.0 * ratio * math.sqrt(stiffness)

    def to(self, target: float, stiffness: float | None = None, ratio: float | None = None):
        self.target = float(target)
        if stiffness is not None:
            self.tune(stiffness, ratio if ratio is not None else self.c / (2 * math.sqrt(self.k)))

    def glide(self, target: float, tuning):
        """从当前位置改道，不重置位置；消除反向惯性，限制短距离过冲。"""
        self.to(target, *tuning)
        distance = self.target - self.x
        if distance * self.v <= 0:
            self.v = 0.0
        else:
            limit = abs(distance) * math.sqrt(self.k)
            self.v = clamp(self.v, -limit, limit)

    def snap(self, value: float):
        self.x = self.target = float(value)
        self.v = 0.0

    def step(self, dt: float):
        if Motion.reduced or self.rest or dt >= Motion.STALE_S:
            self.snap(self.target)
            return
        if dt <= 0:
            return
        # 解析解按实际墙钟推进，一次长帧仍为常量成本，避免固定 16ms 慢放。
        damping = self.c / 2.0
        d = self.x - self.target
        v = self.v
        disc = self.k - damping * damping
        if abs(disc) < 1e-8:
            c, s = 1.0, dt
        elif disc > 0:
            w = math.sqrt(disc)
            c, s = math.cos(w * dt), math.sin(w * dt) / w
        else:
            w = math.sqrt(-disc)
            c, s = math.cosh(w * dt), math.sinh(w * dt) / w
        decay = math.exp(-damping * dt)
        self.x = self.target + decay * (d * c + (v + damping * d) * s)
        self.v = decay * (v * c - (self.k * d + damping * v) * s)
        if self.rest:
            self.snap(self.target)

    @property
    def rest(self) -> bool:
        return abs(self.x - self.target) < self.eps and abs(self.v) < self.eps * 8


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def smooth(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ease_out(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 1 - (1 - t) ** 3
