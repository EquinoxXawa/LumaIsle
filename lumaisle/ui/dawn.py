"""First Light: vector scenery for the guide. A single still layer per visible scene and DPR."""

from __future__ import annotations
import math
from PySide6 import QtCore, QtGui
from .lyric_flow import alpha, pool, mix
from .theme import W, ui_font, icon_font

Qt = QtCore.Qt
R, V, C = QtCore.QRectF, QtCore.QPointF, QtGui.QColor
Path = QtGui.QPainterPath
AA = QtGui.QPainter.RenderHint.Antialiasing
CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
NONE = Qt.PenStyle.NoPen

# Night, northern lights, sunrise and the last light over the water.
SKIES = {
    "harbor": ("#101831", "#263b72", "#549daf", "#ffd796", "#78ebd8"),
    "tide": ("#0c1b42", "#164b86", "#319ba9", "#9fffe0", "#7decff"),
    "mist": ("#345386", "#799ad7", "#cfe9fc", "#fff3cf", "#c7faff"),
    "dusk": ("#331d43", "#854469", "#f58c78", "#ffeba3", "#ffd18f"),
    "iris": ("#201a48", "#513e94", "#bc8eda", "#ffe6ca", "#d2bdff"),
    "dawn": ("#142347", "#425a90", "#f49b85", "#ffdfa1", "#92fbe3"),
}


def pen(color, width=1.0):
    return QtGui.QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def ramp(a, b, *colors):
    g = QtGui.QLinearGradient(a, b)
    for n, color in enumerate(colors):
        g.setColorAt(n / (len(colors) - 1), C(color))
    return g


def rounded(p, r, radius, brush, border=None):
    shape = Path()
    shape.addRoundedRect(r, radius, radius)
    p.fillPath(shape, brush)
    if border is not None:
        p.strokePath(shape, pen(border))
    return shape


def text(p, r, s, size, color, weight=W.Normal, align=LEFT, *, icon=False):
    p.setPen(color)
    p.setFont(icon_font(size) if icon else ui_font(size, weight))
    p.drawText(r, align, p.fontMetrics().elidedText(s, Qt.TextElideMode.ElideRight, max(0, int(r.width()))))


def disk(p, x, y, r, color):
    p.setPen(NONE)
    p.setBrush(color)
    p.drawEllipse(V(x, y), r, r)


def star(p, x, y, s, tone):
    p.setPen(NONE)
    p.setBrush(tone)
    p.drawPolygon(
        QtGui.QPolygonF(
            [
                V(x, y - s),
                V(x + 0.2 * s, y - 0.22 * s),
                V(x + s * 0.78, y),
                V(x + 0.2 * s, y + 0.22 * s),
                V(x, y + s),
                V(x - 0.2 * s, y + 0.22 * s),
                V(x - s * 0.78, y),
                V(x - 0.2 * s, y - 0.22 * s),
            ]
        )
    )


def wave(p, points, col, width=1.0):
    path = Path(V(*points[0]))
    for xy in points[1:]:
        path.lineTo(V(*xy))
    p.strokePath(path, pen(col, width))


def landscape(p, w, h, style, stage, small=False):
    """Paint at logical size. The art hugs the right edge; the text side stays quiet."""
    top, mid, haze, sun, ice = map(C, SKIES[style])
    sea = h * 0.735
    p.fillRect(R(0, 0, w, h), ramp(V(0, 0), V(0, sea), top, mid, haze))
    sx = w * (0.72 if small else 0.884 if stage == 0 else 0.73 if stage == 4 else 0.82)
    sy = h * (0.53 if small else 0.435 if stage == 0 else 0.67)
    radius = h * (0.22 if small else 0.092 if stage == 0 else 0.19)
    pool(p, V(sx, sy), radius * 5.6, sun, 0.49 if stage in (0, 4) or small else 0.2)
    if not small:
        for j in range(73):
            x = w * ((j * 0.61803398875 + 0.12) % 1)
            y = h * (0.02 + 0.57 * ((j * 0.3947) % 1))
            disk(p, x, y, 0.4 + 0.25 * (j % 4), alpha(C("#e3fcff"), 0.26 + 0.15 * (j % 4)))
        for j in range(3):
            curve = Path(V(w * 0.23, h * (0.57 - 0.1 * j)))
            curve.cubicTo(0.47 * w, 0.02 * h, 0.69 * w, 0.58 * h - j * 12, w, -8 + j * 10)
            curve.lineTo(w, h * 0.6)
            curve.lineTo(w * 0.2, h * 0.7)
            curve.closeSubpath()
            p.fillPath(
                curve,
                ramp(
                    V(w * 0.83, 0), V(w * 0.86, h * 0.66), alpha(ice, 0.02), alpha(ice, 0.14), alpha(ice, 0)
                ),
            )
    if small or stage in (0, 2, 4):
        disk(p, sx, sy, radius, sun)
        pool(p, V(sx, sy), radius * 2, sun, 0.33)
    # A different coastline for each chapter. Three depth planes are cached, not animated noise.
    for layer in range(3):
        ridge = [V(0, sea)]
        for j in range(121):
            f = j / 120
            v = f * 13.9 + layer * 4.48 + stage * 2.12
            relief = abs(
                0.18 * math.sin(v)
                + 0.07 * math.sin(3 * v)
                + 0.037 * math.cos(7 * v)
                + 0.014 * math.sin(15 * v)
            )
            relief *= 0.3 + 0.7 * min(1.0, abs(f - sx / w) * 8.0)
            ridge.append(V(w * f, sea - h * (0.095 - 0.039 * layer + relief * (1 - 0.19 * layer))))
        ridge.append(V(w, sea))
        p.setBrush(mix(top, mid, 0.72 - 0.32 * layer))
        p.setPen(NONE)
        p.drawPolygon(QtGui.QPolygonF(ridge))
    p.fillRect(R(0, sea, w, h - sea), ramp(V(0, sea), V(0, h), mix(haze, mid, 0.25), mid, top))
    if small or stage in (0, 2, 4):
        for j in range(17):
            y = sea + 1 + (h - sea) * j / 18
            length = (0.15 - 0.006 * j) * h * (0.86 + 0.3 * math.cos(j * 2.7))
            x = sx + math.sin(j * 13) * (h * 0.036)
            p.setPen(pen(alpha(sun, 0.83 - 0.044 * j), max(0.5, h / 156)))
            p.drawLine(V(x - length, y), V(x + length, y))
    if small:
        return
    for j in range(96):
        x = w * ((j * 0.8417) % 1)
        y = sea + (h - sea) * ((j * 0.2315) % 1)
        p.setPen(pen(alpha(ice, 0.12 + 0.08 * (j % 3)), 0.65))
        p.drawLine(V(x, y), V(x + 3 + j % 14, y))
    if stage == 0:
        # The lighthouse, foreground rocks and lantern.
        p.save()
        p.translate(w - 31, sea + 12)
        p.scale(0.82, 0.82)

        def poly(points, color):
            p.setPen(NONE)
            p.setBrush(color)
            p.drawPolygon(QtGui.QPolygonF([V(*v) for v in points]))

        poly(
            [
                (-84, 33),
                (-53, 25),
                (-37, 11),
                (-21, 6),
                (-14, -3),
                (12, -8),
                (30, -25),
                (52, -26),
                (53, 65),
                (-87, 65),
            ],
            top,
        )
        poly([(-9, -1), (-5, -50), (5, -50), (11, -5)], C("#ffe3b3"))
        poly([(-7, -32), (7, -32), (8, -24), (-8, -24)], C("#dc735e"))
        poly([(1, -2), (2, -49), (6, -49), (11, -5)], alpha(mid, 0.78))
        p.fillRect(R(-8, -61, 16, 13), top)
        p.fillRect(R(-5, -58, 10, 7), sun)
        p.fillRect(R(-11, -50, 22, 2), top)
        poly([(-11, -61), (0, -69), (11, -61)], top)
        p.fillRect(R(-0.7, -73, 1.4, 6), top)
        pool(p, V(0, -55), 22, sun, 0.9)
        p.restore()
    # Dark-to-clear scrim provides legible copy without a visible panel seam.
    shade = QtGui.QLinearGradient(0, 0, w, 0)
    for f, a in [(0, 0.99), (0.27, 0.94), (0.43, 0.77), (0.62, 0.13), (1, 0)]:
        shade.setColorAt(f, alpha(top, a))
    p.fillRect(R(0, 0, w, h), shade)
    p.fillRect(R(0, h * 0.79, w, h * 0.21), ramp(V(0, h * 0.79), V(0, h), alpha(top, 0), alpha(top, 0.76)))


def ornament(p, stage, at, t, accent, selection):
    """Right-hand live diorama: sea, floating deck, colour orbit, guardian and departure."""
    p.save()
    p.translate(at)
    p.setPen(NONE)
    p.setBrush(Qt.BrushStyle.NoBrush)
    pool(p, V(0, 2), 91, accent, 0.25)
    if stage == 1:
        for j in (2, 1, 0):
            p.save()
            p.translate((j - 1) * 10, (j - 1) * 16 + 2 * math.sin(t * 1.6 - j * 0.65))
            p.rotate(-9 + j * 5)
            rounded(p, R(-66, -32, 132, 64), 16, alpha(C("#122849"), 0.83), alpha(accent, 0.58 - j * 0.12))
            if j == 0:
                for k in range(4):
                    x = -53 + k * 9
                    v = 5 + 9 * abs(math.sin(t * 2 + k + selection))
                    rounded(p, R(x, -19, 5, v), 2.5, alpha(accent, 0.95 - k * 0.12))
                for k in range(2):
                    rounded(p, R(24, -18 + k * 8, 27 - k * 8, 3), 1.5, alpha(accent, 0.65))
            p.restore()
    elif stage == 2:
        for k in range(2):
            p.save()
            p.rotate(25 * (-1 if k else 1) + 7 * math.sin(t * 0.8))
            p.setPen(pen(alpha(accent, 0.56 - k * 0.21), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(V(), 85.0, 33.0)
            for j, x in enumerate((0.0, math.pi)):
                angle = x + t * 0.55 + k * 1.37
                cx = 85 * math.cos(angle)
                cy = 33 * math.sin(angle)
                col = C(["#fff0b1", "#c7faff", "#b9b2ff", "#ffbcad"][j + 2 * k])
                pool(p, V(cx, cy), 14, col, 0.65)
                disk(p, cx, cy, 4.5, col)
            p.restore()
    elif stage == 3:
        for j in (1, 0):
            p.save()
            scale = 1 + j * 0.14 + 0.018 * math.sin(t * 2)
            p.scale(scale, scale)
            shield = Path(V(0, -58))
            shield.cubicTo(18, -46, 36, -43, 52, -42)
            shield.lineTo(52, -10)
            shield.cubicTo(52, 26, 24, 47, 0, 57)
            shield.cubicTo(-24, 47, -52, 26, -52, -10)
            shield.lineTo(-52, -42)
            shield.cubicTo(-36, -43, -18, -46, 0, -58)
            shield.closeSubpath()
            p.fillPath(shield, alpha(C("#101c45"), 0.12 if j else 0.59))
            p.strokePath(shield, pen(alpha(accent, 0.28 if j else 0.97), 1.35))
            p.restore()
        for j in (-1, 1):
            for n in range(3):
                k = (n * 1.67 + t * 0.45) % 1
                star(p, j * (68 + 13 * k), 25 - 65 * k, 3 * math.sin(math.pi * k), accent)
    else:
        for j in range(3):
            f = (t * 0.43 + j / 3) % 1
            p.setPen(pen(alpha(accent, 0.67 * (1 - f)), 1.4 - f * 0.7))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(V(0, 48), 22 + 57 * f, 2.5 + 9 * f)
        if stage == 4:
            for j in range(23):
                f = (j * 0.38197 + t * 0.19) % 1
                star(
                    p,
                    (j % 2 * 2 - 1) * (24 + 64 * abs(math.sin(j * 13))) * (0.4 + 0.6 * f),
                    50 - 107 * f,
                    (2 + j % 4) * math.sin(math.pi * f),
                    alpha(C("#fff1c0"), 0.92),
                )
    if stage != 3:
        box = R(-50, -26, 100, 52)
        rounded(
            p, box, 26, ramp(box.topLeft(), box.bottomLeft(), C("#243b55"), C("#0a142d")), alpha(accent, 0.7)
        )
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen(alpha(C("#ffffff"), 0.37), 1.0))
        p.drawArc(box.adjusted(4, 3, -4, -3), 64 * 16, 62 * 16)
    p.restore()
