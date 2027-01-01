"""Tide studies. Deterministic Windows icon artwork; never replaces the shipping mark."""

from pathlib import Path

from PySide6.QtCore import QPointF as V
from PySide6.QtCore import QRectF as R
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor as C
from PySide6.QtGui import (
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPen,
    QRadialGradient,
)
from PySide6.QtGui import QPainter as P
from PySide6.QtGui import QPainterPath as Path2

OUT = Path(__file__).parent / "drafts" / "tide"
marks = ["浮光之屿", "日出海岬", "双眸星环", "折光晶核", "极简岛形", "月屿精灵"]


def col(c, a=1.0):
    z = C(c)
    z.setAlphaF(a)
    return z


def stops(g, colors):
    for i, v in enumerate(colors):
        pos, c = v if isinstance(v, tuple) else (i / (len(colors) - 1), v)
        g.setColorAt(pos, C(c))
    return g


def grad(x, y, u, v, *colors):
    return stops(QLinearGradient(x, y, u, v), colors)


def radial(x, y, r, *colors):
    return stops(QRadialGradient(x, y, r), colors)


def path(d):
    s = iter(d.split())
    q = Path2()
    for k in s:
        if k == "Z":
            q.closeSubpath()
            continue
        func, n = {"M": (q.moveTo, 2), "L": (q.lineTo, 2), "C": (q.cubicTo, 6), "Q": (q.quadTo, 4)}[k]
        func(*(float(next(s)) for _ in range(n)))
    return q


def ink(c):
    return C(c) if isinstance(c, str) else c


def fill(p, d, c):
    p.fillPath(path(d) if isinstance(d, str) else d, ink(c))


def line(p, d, c, w):
    p.strokePath(
        path(d) if isinstance(d, str) else d, QPen(ink(c), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    )


def oval(x, y, r, b=None):
    q = Path2()
    q.addEllipse(V(x, y), r, b or r)
    return q


def shine(p, x, y, r, c, a=1):
    fill(p, oval(x, y, r), radial(x, y, r, col(c, a), col(c, a * 0.24), col(c, 0)))


def star(p, x, y, r, c):
    p.save()
    p.translate(x, y)
    p.scale(r, r)
    fill(
        p,
        "M 0 -1 C .12 -.28 .21 -.13 .86 0 C .21 .13 .12 .28 0 1 C -.12 .28 -.21 .13 -.86 0 C -.21 -.13 -.12 -.28 0 -1 Z",
        c,
    )
    p.restore()


def eyes(p, x, y, r, gap, light=True, detail=True):
    for cx in (x - gap, x + gap):
        q = Path2()
        q.addRoundedRect(R(cx - r, y - r * 1.47, 2 * r, 2.94 * r), r, r)
        if detail and light:
            shine(p, cx, y, r * 3.1, "#48e7ff", 0.62)
            line(p, q, col("#88eaff", 0.64), 0.8)
        fill(p, q, grad(0, y - r * 1.47, 0, y + r * 1.47, "#ffffff", "#bbfaff") if light else "#1d1944")


def orbit(p, a, b, angle, c, w, front):
    p.save()
    p.translate(64, 64)
    p.rotate(angle)
    q = Path2()
    q.arcMoveTo(R(-a, -b, 2 * a, 2 * b), 0)
    q.arcTo(R(-a, -b, 2 * a, 2 * b), 0, -180 if front else 180)
    line(p, q, c, w)
    p.restore()


def draw(p, j, n):
    mini = n < 40
    if j == 0:
        base = "M 7 66 C 7 45 34 26 62 25 C 87 23 121 38 121 66 C 121 86 96 100 66 101 C 34 102 7 91 7 66 Z"
        fill(p, base, grad(27, 28, 61, 105, "#e7fffd", "#56e0fc", "#28529b", "#192c67", "#bcb0ff"))
        if not mini:
            fill(
                p,
                "M 8 64 C 12 101 110 102 120 64 C 120 108 9 117 8 64 Z",
                grad(9, 85, 116, 100, "#78ffff", "#aefffa", "#40cfea", "#8080ff", "#e4b7ff"),
            )
        core = "M 8 65 C 9 44 36 27 62 26 C 87 24 119 40 120 65 C 120 101 9 106 8 65 Z"
        fill(p, core, radial(38, 19, 85, "#6386aa", "#284365", "#0d1b38", "#050d22", "#101747"))
        if not mini:
            p.save()
            p.setClipPath(path(core))
            shine(p, 21, 47, 39, "#52d8f8", 0.49)
            shine(p, 111, 81, 44, "#8f6cff", 0.62)
            fill(
                p,
                "M 4 66 C 21 28 57 44 81 35 Q 98 29 97 12 L 13 4 Z",
                grad(48, 23, 56, 48, col("white", 0.4), col("white", 0)),
            )
            line(
                p,
                "M 13 53 Q 28 28 66 26",
                grad(17, 43, 67, 28, col("white", 0), "#e1ffff", col("white", 0)),
                1.6,
            )
            line(
                p,
                "M 11 77 C 26 102 103 100 117 77",
                grad(17, 82, 118, 78, "#30d3ff", "#c4ffff", "#578bff", "#ecadff"),
                2,
            )
            p.restore()
            shine(p, 43, 95, 14, "#43ffff", 0.65)
            star(p, 104, 31, 12, "#9ceafa")
            star(p, 104, 31, 8, "white")
        eyes(p, 64, 62, 10 if mini else 8.3, 19 if mini else 17, True, not mini)
    if j == 1:
        q = oval(64, 64, 55)
        p.save()
        p.setClipPath(q)
        fill(p, q, grad(0, 9, 0, 110, "#493782", "#be6994", "#ff996d", "#ffdf8c", "#ef7286"))
        shine(p, 70, 53, 51, "#ffbf83", 0.95)
        fill(p, oval(69, 51, 24), grad(0, 26, 0, 76, "#fffee2", "#ffe095"))
        fill(p, "M 2 67 L 32 49 Q 37 46 45 53 L 60 61 L 88 58 L 116 34 L 122 134 L 0 132 Z", "#b7517b")
        fill(
            p,
            "M 0 65 L 24 57 Q 30 55 40 59 L 57 65 L 67 65 Q 84 64 98 51 Q 103 46 108 46 L 123 42 L 133 132 L 1 134 Z",
            "#573676",
        )
        fill(p, Rto(0, 66, 128, 60), grad(0, 67, 0, 124, "#ffbb8e", "#d46092", "#714787", "#222753"))
        fill(p, "M 64 66 Q 87 68 64 71 C 29 76 103 80 45 93 Q 82 81 50 79 C 31 73 80 71 64 66 Z", "#fff3bd")
        fill(
            p,
            "M 0 54 Q 33 59 47 70 Q 42 73 26 75 Q 8 79 58 86 L 42 99 C 54 85 99 83 111 68 L 138 50 L 123 130 L 1 130 Z",
            grad(0, 58, 0, 114, "#242652", "#161636", "#10172d"),
        )
        if not mini:
            for k in range(3):
                line(
                    p,
                    f"M {80 + k * 3} {69 + k * 3} L {99 - k * 2} {69 + k * 3}",
                    col("#ffe9b1", 0.87 - 0.21 * k),
                    0.95,
                )
            star(p, 32, 31, 3, "#ffeacd")
            star(p, 93, 28, 2, "white")
        p.restore()
        line(p, q, col("#ffdbb7", 0.45), 1)
    if j == 2:
        orbit(p, 62, 21, -30, grad(-52, 0, 54, 13, "#5c79ee", "#96f8ff", "#d681ff"), 5, False)
        q = oval(64, 64, 43)
        fill(p, q, radial(39, 25, 84, "#7cbeff", "#3e4ba3", "#171c56", "#111533", "#774bca"))
        line(p, q, grad(60, 21, 70, 107, "#a0f7ff", "#6062bd", "#c195ff"), 1.1)
        if not mini:
            shine(p, 98, 48, 21, "#ce7aff", 0.5)
            shine(p, 34, 41, 24, "#89f6ff", 0.5)
        eyes(p, 62, 58, 8 if mini else 6.9, 14, True, not mini)
        orbit(
            p,
            62,
            21,
            -30,
            grad(-58, 0, 59, 16, "#27ace4", "#c1fff6", "#81b8ff", "#bd90ff"),
            5 if mini else 3.7,
            True,
        )
        fill(p, oval(105, 59, 6.5), "#f6efff")
        shine(p, 105, 59, 15, "#f2aaff", 0.6)
        star(p, 105, 59, 11, "white")
        star(p, 23, 34, 7, "#65e6ff")
    if j == 3:
        q = path(
            "M 63 8 Q 68 6 74 10 L 109 30 Q 115 34 115 42 L 115 86 Q 115 94 108 98 L 69 120 Q 64 123 58 119 L 19 97 Q 13 94 13 87 L 13 40 Q 13 34 21 30 Z"
        )
        p.save()
        p.setClipPath(q)
        fill(p, q, grad(13, 19, 94, 118, "#95fff6", "#297ac3", "#224691", "#322b70", "#a481ff"))
        polys = [
            ("M 9 35 L 69 3 L 110 27 L 54 59 Z", ("#affff0", "#2cd2ee")),
            ("M 10 33 L 49 22 L 41 80 L 10 95 Z", ("#e7fff3", "#56dfeb", "#2a72c8")),
            ("M 49 22 L 69 5 L 65 64 L 41 80 Z", ("#74ffff", "#2f8ed3")),
            ("M 9 94 L 41 80 L 81 102 L 65 125 Z", ("#2170c2", "#65e0ff")),
            ("M 41 80 L 117 36 L 79 103 Z", ("#ffffff", "#aaf6ff", "#9378fa")),
            ("M 117 36 L 117 95 L 78 103 Z", ("#eedfff", "#7259cd")),
            ("M 64 124 L 79 103 L 118 93 Z", ("#c1d9ff", "#6550c9")),
        ]
        for d, cs in polys:
            a = path(d)
            r = a.boundingRect()
            fill(p, a, grad(r.left(), r.top(), r.right(), r.bottom(), *cs))
            line(p, a, col("white", 0.25), 0.5)
        shine(p, 42, 80, 21, "white", 0.9)
        p.restore()
        line(p, q, col("#d3fff9", 0.63), 1.2)
        star(p, 88, 34, 13, "white")
    if j == 4:
        q = path(
            "M 6 66 C 7 41 28 23 57 23 L 83 23 C 106 23 122 37 122 56 C 122 76 106 87 85 87 L 46 87 C 31 87 26 90 13 95 Q 6 82 6 66 Z"
        )
        q.setFillRule(Qt.OddEvenFill)
        for x in [51, 81]:
            q.addRoundedRect(R(x - 8, 41, 16, 28), 8, 8)
        fill(p, q, grad(16, 25, 90, 104, "#95ffe6", "#50ddd4", "#3bb8df"))
        fill(p, "M 30 101 Q 44 94 64 95 Q 96 96 110 88 C 101 108 62 117 30 101 Z", "#4eabf8")
    if j == 5:
        q = path(
            "M 81 12 C 36 17 45 75 85 69 Q 107 67 117 47 C 125 94 93 120 59 117 C 28 115 6 90 9 61 C 12 30 40 5 81 12 Z"
        )
        fill(p, q, grad(29, 14, 76, 117, "#fdf2ff", "#e6d4ff", "#aea3ff", "#6466d0"))
        p.save()
        p.setClipPath(q)
        shine(p, 65, 68, 38, "#ffcfd3", 0.86)
        line(p, "M 10 60 C 14 114 96 137 119 57", col("#ffffff", 0.35), 2)
        p.restore()
        eyes(p, 43, 78, 5.6 if not mini else 6.2, 11, False)
        star(p, 85, 43, 24, grad(82, 19, 78, 65, "#fff3bd", "#ffb665"))
        star(p, 105, 20, 5, "#ffe593")
        if not mini:
            shine(p, 85, 43, 20, "#fff3c4", 0.63)
            star(p, 85, 43, 12, "#fff8ce")
            fill(p, oval(67, 28, 2), "#fffed9")


def Rto(*a):
    q = Path2()
    q.addRect(R(*a))
    return q


def icon(j, n):
    m = max(n, 256)
    im = QImage(m, m, QImage.Format_ARGB32_Premultiplied)
    im.fill(0)
    with P(im) as p:
        p.setRenderHint(P.Antialiasing)
        p.scale(m / 128, m / 128)
        draw(p, j, n)
    return im.scaled(n, n, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def render():
    OUT.mkdir(exist_ok=True, parents=True)
    board = QImage(1440, 1048, QImage.Format_ARGB32_Premultiplied)
    board.fill(C("#0b111f"))
    with P(board) as p:
        p.setRenderHints(P.Antialiasing | P.SmoothPixmapTransform)

        def label(x, y, txt, px, color, bold=False):
            f = QFont("Microsoft YaHei UI" if not txt.isascii() else "Segoe UI")
            f.setPixelSize(px)
            f.setWeight(QFont.DemiBold if bold else QFont.Normal)
            p.setFont(f)
            p.setPen(C(color))
            p.drawText(V(x, y), txt)

        label(48, 64, "LumaIsle", 38, "#f9fbff", True)
        label(254, 61, "光屿   /   图标设计提案", 22, "#a0b1ce")
        label(1155, 58, "T I D E    /    0 1      —      0 6", 17, "#81d6d7", True)
        for j, name in enumerate(marks):
            code = "ABCDEF"[j]
            x = 46 + 455 * (j % 3)
            y = 109 + 453 * (j // 3)
            p.save()
            p.translate(x, y)
            for n in (1024, 256, 48, 32, 16):
                icon(j, n).save(str(OUT / f"{code}-{n}.png"))
            q = Path2()
            q.addRoundedRect(R(0, 0, 438, 430), 26, 26)
            fill(p, q, grad(210, 0, 210, 430, "#172237", "#111a2a"))
            line(p, q, "#26344c", 1)
            label(24, 44, code, 19, "#76e0d4", True)
            label(55, 45, name, 22, "#eef6ff", True)
            shine(
                p, 219, 183, 166, ("#1eafed", "#e17c73", "#8578ff", "#5284fc", "#32d8c1", "#b48ef1")[j], 0.14
            )
            p.drawImage(R(91, 59, 256, 256), icon(j, 512))
            for k, bg in enumerate(["#0a1020", "#ebeff5"]):
                a = 14 + 208 * k
                q = Path2()
                q.addRoundedRect(R(a, 337, 201, 79), 16, 16)
                fill(p, q, bg)
                for size, xx in [(48, 43), (32, 107), (16, 162)]:
                    p.drawImage(V(a + xx - size / 2, 376 - size / 2), icon(j, size))
            p.restore()
    board.save(str(OUT / "six.png"))


if __name__ == "__main__":
    app = QGuiApplication([])
    render()
