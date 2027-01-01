"""First Landing / 初次登屿. Vector scene used by the standalone setup shell.

The fixed logical canvas is scaled by the host. Sky and coastline are drawn once
per DPI; only the beacon, atmosphere, water, progress and eyes move.
"""

from __future__ import annotations

from functools import lru_cache
from math import cos, pi, sin
from random import Random

from PySide6.QtCore import QPointF as V
from PySide6.QtCore import QRectF as R
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor as C
from PySide6.QtGui import (
    QFont,
    QLinearGradient,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtGui import QPainter as P
from PySide6.QtGui import QPainterPath as Path

W, H = 860, 540
SEA = 313
AA = P.RenderHint.Antialiasing


def clamp(v):
    return max(0.0, min(1.0, v))


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def color(c, a=1.0):
    result = C(c)
    result.setAlphaF(clamp(a))
    return result


def stops(g, *colors):
    for i, stop in enumerate(colors):
        k, c = stop if isinstance(stop, tuple) else (i / (len(colors) - 1), stop)
        g.setColorAt(k, C(c))
    return g


def grad(x, y, xx, yy, *colors):
    return stops(QLinearGradient(x, y, xx, yy), *colors)


def brush(c):
    return C(c) if isinstance(c, str) else c


def pen(c, w=1.0):
    return QPen(brush(c), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def rect(p, r, c, radius=0, border=None):
    q = Path()
    q.addRoundedRect(r, radius, radius)
    p.fillPath(q, brush(c))
    if border is not None:
        p.strokePath(q, pen(border))
    return q


def blob(p, x, y, r, c, ry=None):
    p.setBrush(brush(c))
    p.setPen(Qt.NoPen)
    p.drawEllipse(V(x, y), r, ry or r)


def glow(p, x, y, r, c, a=1.0):
    g = stops(QRadialGradient(x, y, r), color(c, a), (0.44, color(c, a * 0.32)), color(c, 0))
    blob(p, x, y, r, g)


def stroke(p, pts, c, w=1.0):
    p.setPen(pen(c, w))
    p.setBrush(Qt.NoBrush)
    p.drawPolyline(QPolygonF([V(*pt) for pt in pts]))


def poly(p, pts, c):
    p.setPen(Qt.NoPen)
    p.setBrush(brush(c))
    p.drawPolygon(QPolygonF([V(*pt) for pt in pts]))


def star(p, x, y, r, c):
    q = Path(V(x, y - r))
    q.cubicTo(x + 0.13 * r, y - 0.16 * r, x + 0.18 * r, y - 0.11 * r, x + r * 0.75, y)
    q.cubicTo(x + 0.16 * r, y + 0.13 * r, x + 0.1 * r, y + 0.21 * r, x, y + r)
    q.cubicTo(x - 0.14 * r, y + 0.17 * r, x - 0.16 * r, y + 0.1 * r, x - 0.75 * r, y)
    q.cubicTo(x - 0.2 * r, y - 0.09 * r, x - 0.1 * r, y - 0.23 * r, x, y - r)
    p.fillPath(q, brush(c))


@lru_cache(100)
def font(px, bold=False, latin=False):
    f = QFont("Segoe UI" if latin else "Microsoft YaHei UI")
    f.setPixelSize(px)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def label(p, x, y, text, size, c="#f6faff", bold=False, latin=False):
    p.setFont(font(size, bold, latin))
    p.setPen(pen(c))
    p.drawText(V(x, y), text)


def lighthouse(p):
    p.save()
    p.translate(767, 249)
    # Ivory stone on the illuminated face. Roof and windows read as a single silhouette at small sizes.
    poly(
        p,
        [(-17, 61), (-8, 9), (8, 9), (16, 61)],
        grad(-15, 3, 14, 5, "#ffdead", "#efaa74", "#653e58", "#172041"),
    )
    poly(
        p, [(-11, 25), (10, 20), (11, 29), (-13, 35)], grad(-13, 22, 11, 24, "#f06e58", "#ac5059", "#292340")
    )
    rect(p, R(-14, 7, 28, 3), "#10172e")
    rect(p, R(-10, -7, 20, 14), "#241939")
    poly(p, [(-13, -7), (0, -16), (13, -7)], "#1b1837")
    stroke(p, [(0, -13), (0, -21)], "#141934", 1.5)
    rect(p, R(-7, -5, 14, 10), "#fffbdc")
    stroke(p, [(1, -5), (1, 5)], "#815652", 0.9)
    rect(p, R(-5, 14, 3, 5), "#292140")
    rect(p, R(-8, 41, 4, 7), "#34223d")
    for i in range(-3, 4):
        stroke(p, [(4 * i, 3), (4 * i, 7)], "#191733", 0.72)
    stroke(p, [(-13, 3), (13, 3)], "#201b30", 0.85)
    glow(p, 0, 0, 24, "#ffb363", 0.8)
    glow(p, 0, 0, 7, "#fff4bf", 1)
    p.restore()


def terrain(p, warm):
    rng = Random(287)
    sky = (
        ("#1a214e", "#674988", "#e6878f", "#ffcb83") if warm else ("#060f26", "#102653", "#4158a0", "#f4a897")
    )
    p.fillRect(
        R(-18, -15, W + 36, SEA + 16), grad(0, -4, 0, SEA, sky[0], (0.42, sky[1]), (0.76, sky[2]), sky[3])
    )
    sx, sy, sr = (630, 286, 66) if warm else (677, 147, 34)
    glow(p, 677, 303, 328, "#ffae66" if warm else "#ff9d91", 0.65 if warm else 0.4)
    if not warm:
        # Aurora curtains crossing in the high atmosphere.
        for j in range(2):
            for n in range(570):
                k = n / 569
                x = 221 + 710 * k
                y = 45 + 103 * k + 52 * sin(5 * k + j * 0.48) + 25 * sin(9.4 * k + 0.6) + j * 19
                h = 57 + 30 * cos(6 * k) + rng.random() * 8
                dx = 30 + 34 * cos(4 * k)
                a = (0.20 + 0.16 * sin(13 * k) ** 2) * ease(k * 3.5) * (0.7 + 0.3 * rng.random())
                tint = "#48e8d7" if not j else "#b593ff"
                q = Path(V(x, y))
                q.quadTo(x + dx * 0.6, y - h * 0.7, x + dx, y - h)
                p.strokePath(
                    q,
                    pen(
                        grad(x, y, x + dx, y - h, color(tint, a), color(tint, a * 0.45), color(tint, 0)), 2.1
                    ),
                )
        glow(p, 468, 9, 220, "#488fff", 0.13)
    for _ in range(300):
        x = rng.uniform(0, 884)
        y = rng.uniform(0, 250)
        a = rng.random() ** 2 * 0.85
        blob(p, x, y, rng.uniform(0.28, 1.15), color("#ecffff", a * (0.22 if warm else 1)))
    glow(p, sx, sy, sr * 3.4, "#ffd18b" if warm else "#ffe4cd", 0.55 if warm else 0.32)
    blob(p, sx, sy, sr, grad(sx, sy - sr, sx, sy + sr, "#ffffec", "#ffdc94" if warm else "#ffe6b8"))
    if not warm:
        for x, y, r in [(668, 128, 5), (664, 141, 3), (697, 157, 4), (681, 171, 1.7)]:
            blob(p, x, y, r, color("#ffc4a3", 0.15))
    for j in range(16):
        x = rng.uniform(322, 876)
        y = rng.uniform(170, 277)
        length = rng.uniform(35, 160)
        a = rng.uniform(0.09, 0.31)
        c = "#fff3d5"
        q = Path(V(x - length * 0.6, y))
        q.quadTo(x - length * 0.2, y - rng.uniform(1, 7), x + length * 0.6, y)
        q.closeSubpath()
        p.fillPath(q, grad(x - length * 0.6, y, x + length * 0.6, y, color(c, 0), color(c, a), color(c, 0)))
    # Broken contours rather than a repeated triangular outline.
    tones = (
        ("#a45b80", "#713f70", "#402f62", "#231e45") if warm else ("#6361a1", "#414a89", "#253769", "#14234c")
    )
    rng = Random(54)
    for j, c in enumerate(tones):
        pts = [(-15, SEA + 1)]
        offset = rng.uniform(-3, 5)
        for x in range(-16, 889, 5):
            v = x * 0.017 + j * 1.6
            dist = min(1, abs(x - 637) / 220)
            relief = abs(58 * sin(v) + 20 * cos(v * 1.9) + 9 * sin(v * 4.7) + 4 * cos(v * 8.6))
            y = SEA - (0.11 + 0.89 * dist) * (1 - 0.19 * j) * (
                relief + 28 - 6 * j + offset + rng.random() * 6
            )
            pts.append((x, y))
        pts.append((888, SEA + 1))
        poly(p, pts, grad(0, 212, 0, 319, c, color(c, 0.92)))
    p.fillRect(
        R(-18, SEA, W + 36, 255),
        grad(
            0,
            SEA,
            0,
            531,
            "#ffb27f" if warm else "#7697ce",
            (0.11, "#a45786" if warm else "#385996"),
            (0.43, "#351e4f" if warm else "#122958"),
            "#071326",
        ),
    )
    glow(p, sx, SEA, 117, "#ffae69" if warm else "#ffb5a7", 0.31)
    for j in range(540):
        x = rng.uniform(0, 885)
        z = rng.random() ** 1.4
        y = SEA + z * 191
        length = rng.uniform(2, 23) + z * 17
        stroke(
            p,
            [(x, y), (x + length, y)],
            color("#ffd4a5" if warm else "#a7deff", rng.uniform(0.06, 0.25) * (1 - z)),
            0.38 + z,
        )
    for j in range(65):
        z = j / 65
        w = (1 - z) * rng.uniform(12, 63)
        x = sx + rng.uniform(-23, 23)
        y = SEA + z * 113
        stroke(
            p,
            [(x - w, y), (x + w, y)],
            color("#fff6be" if warm else "#ffe0be", (0.95 - z * 0.9) * rng.uniform(0.43, 1)),
            rng.uniform(0.65, 2.4),
        )
    if warm:
        # The luminous, winding channel in the sunrise emblem, reflected between the headlands.
        q = Path(V(632, 314))
        q.cubicTo(751, 326, 532, 336, 621, 352)
        q.cubicTo(725, 372, 540, 374, 517, 405)
        q.cubicTo(548, 371, 685, 376, 610, 356)
        q.cubicTo(518, 333, 734, 325, 632, 314)
        p.fillPath(
            q, grad(637, 314, 580, 406, color("#fff8c2", 0.84), color("#ffd8a2", 0.41), color("#f9acc4", 0))
        )
    lighthouse(p)
    # Foreground cape, house and scattered warm windows.
    poly(p, [(781, 307), (781, 286), (793, 277), (810, 287), (810, 313)], "#121735")
    poly(p, [(780, 287), (793, 275), (813, 287)], "#39233b")
    for x in [787, 793, 801]:
        rect(p, R(x, 291, 3, 5), "#ffcd88")
    poly(
        p,
        [
            (675, 328),
            (698, 315),
            (714, 314),
            (738, 302),
            (753, 298),
            (767, 301),
            (784, 298),
            (799, 303),
            (829, 289),
            (886, 250),
            (890, 440),
            (824, 375),
            (771, 347),
            (762, 332),
        ],
        "#121634",
    )
    for j in range(26):
        x = rng.uniform(810, 882)
        y = 307 - (x - 809) * 0.65
        h = rng.uniform(10, 38)
        poly(p, [(x - h * 0.25, y), (x, y - h), (x + h * 0.23, y)], "#11142d")
    poly(
        p,
        [
            (709, 358),
            (739, 343),
            (756, 343),
            (775, 320),
            (816, 312),
            (855, 288),
            (882, 290),
            (887, 516),
            (752, 378),
        ],
        "#090e26",
    )
    for x, y, h in [
        (757, 344, 9),
        (799, 335, 21),
        (819, 349, 49),
        (851, 334, 76),
        (839, 337, 51),
        (868, 328, 67),
    ]:
        for j in range(3):
            w = h * (0.14 + j * 0.061)
            py = y - h * (1 - j * 0.24)
            poly(p, [(x - w, py + h * 0.56), (x, py), (x + w, py + h * 0.56)], "#090f23")
    p.fillRect(
        R(-18, -15, W + 36, H + 38),
        grad(
            0,
            230,
            605,
            219,
            "#091327",
            (0.34, color("#0a162e", 0.97)),
            (0.62, color("#0c1734", 0.75)),
            color("#07132c", 0),
        ),
    )
    p.fillRect(R(-18, 352, W + 36, 219), grad(0, 352, 0, 485, color("#081126", 0), "#081225"))


def face(p, x, y, s, t, look, smile=False, sad=False, blink=1.0):
    p.save()
    p.translate(x, y)
    p.scale(s, s)
    glow(p, 0, 1, 96, "#49cdfe", 0.21)
    rect(p, R(-65, -32, 130, 67), grad(0, -32, 0, 35, "#e6fffd", "#73d4ef", "#493595", "#6bd3e5"), 34)
    rect(p, R(-63.6, -30.8, 127.2, 63), grad(-24, -30, 8, 36, "#2c4a69", "#0d1e39", "#07102a", "#141844"), 32)
    q = Path(V(-55, -16))
    q.cubicTo(-45, -34, 18, -27, 32, -28)
    p.strokePath(
        q, pen(grad(-55, -17, 27, -30, color("white", 0), color("#c0ffff", 0.78), color("white", 0)), 1.3)
    )
    for side in (-1, 1):
        dx = side * 17 + look.x() * 5
        dy = look.y() * 4
        glow(p, dx, dy, 23, "#5cfdff", 0.4 * blink)
        if smile:
            q = Path(V(dx - 7, dy + 1))
            q.quadTo(dx, dy - 11, dx + 7, dy + 1)
            p.strokePath(q, pen("#edffff", 5.8))
            blob(p, dx + side * 9, dy + 10, 6, color("#ff94af", 0.6), 2.8)
        else:
            p.save()
            p.translate(dx, dy)
            p.rotate(-side * 13 if sad else 0)
            rect(p, R(-7.2, -10 * blink, 14.4, 20 * blink), grad(0, -9, 0, 11, "white", "#bdfaff"), 7.2)
            p.restore()
    if smile:
        q = Path(V(-4, 9))
        q.quadTo(0, 14, 4, 9)
        p.strokePath(q, pen("#ddfaff", 2.1))
    p.restore()


class Seascape:
    def __init__(self):
        self.layers = {}
        self.dpr = 0

    def layer(self, dpr, warm):
        if self.dpr != dpr:
            self.layers.clear()
            self.dpr = dpr
        if warm not in self.layers:
            pm = QPixmap(round((W + 30) * dpr), round((H + 30) * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(C("#091327"))
            with P(pm) as p:
                p.setRenderHint(AA)
                p.translate(15, 15)
                terrain(p, warm)
            self.layers[warm] = pm
        return self.layers[warm]

    def paint(self, p, dpr, t, day, offset):
        p.save()
        p.translate(offset * 3)
        if day < 1:
            p.drawPixmap(-15, -15, self.layer(dpr, False))
        if day > 0:
            p.save()
            p.setOpacity(p.opacity() * day)
            p.drawPixmap(-15, -15, self.layer(dpr, True))
            p.restore()
        # Narrow streaks briefly enter from a different point on each cycle.
        f = (t % 9) / 1.65
        if 0 < f < 1 and day < 0.8:
            x = 745 - 280 * f
            y = 25 + 115 * f
            strength = sin(f * pi) * (1 - day)
            stroke(
                p,
                [(x, y), (x + 84, y - 34.5)],
                grad(x, y, x + 84, y - 34.5, color("#d4fcff", 0.84 * strength), color("#d4fcff", 0)),
                1.25,
            )
            glow(p, x, y, 7, "#e6ffff", strength)
        for j in range(15):
            x = 320 + (j * 127.4) % 523
            y = 28 + (j * 57.63) % 195
            k = 0.5 + 0.5 * sin(t * 1.48 + j * 7.4)
            star(p, x, y, 1 + 3.4 * k, color("#c8fafe", (0.37 + 0.56 * k) * (1 - day * 0.75)))
        dy = -49 + sin(0.76 * t) * 43
        beam = Path(V(767, 249))
        beam.lineTo(358, 249 + dy - 56)
        beam.lineTo(353, 249 + dy + 47)
        beam.closeSubpath()
        p.fillPath(
            beam,
            grad(
                767,
                249,
                355,
                249,
                color("#fff2c8", 0.58 - day * 0.3),
                color("#ffe9ba", 0.13),
                color("#ffefcd", 0),
            ),
        )
        glow(p, 767, 249, 34, "#ffd58a", 0.47 + 0.14 * sin(2 * t))
        p.save()
        p.setClipRect(R(400, 312, 280, 110), Qt.IntersectClip)
        for j in range(26):
            y = 316 + j * 3.3
            xx = 669 - 39 * day + 19 * sin(j * 12.6 + t)
            length = 38 + 23 * sin(j * 22 + t * 0.7)
            stroke(
                p,
                [(xx - length, y), (xx + length, y)],
                color("#fff2ba", (0.38 - 0.012 * j) * (0.7 + 0.3 * sin(t * 2.7 + j * 7.89))),
                1.2,
            )
        p.restore()
        for j in range(3):
            k = (t * 0.32 + j / 3) % 1
            w = 37 + 73 * k
            p.setBrush(Qt.NoBrush)
            p.setPen(pen(color("#9af9ff", (1 - k) * 0.74), 1.2 - 0.5 * k))
            p.drawEllipse(V(551, 351), w, 3.5 + 10 * k)
        p.restore()
