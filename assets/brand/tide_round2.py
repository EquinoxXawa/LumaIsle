"""Second round: dimensional landscapes and flat brand marks for LumaIsle."""

from math import cos, sin

from tide_studies import (
    OUT,
    C,
    P,
    Path2,
    QFont,
    QGuiApplication,
    QImage,
    Qt,
    R,
    Rto,
    V,
    col,
    fill,
    grad,
    line,
    oval,
    path,
    radial,
    shine,
    star,
)


def cape(p, tiny):
    # The lantern, shoreline and tapered hull are one connected silhouette.
    fill(p, oval(72, 49, 40), grad(71, 9, 71, 87, "#ffd3b0", "#ff916f", "#df617e"))
    if not tiny:
        p.save()
        p.setClipPath(oval(72, 49, 40))
        shine(p, 40, 21, 53, "#fffacd", 0.99)
        for j in range(7):
            y = 37 + j * 3
            line(p, f"M {78 + j * 4} {y} L 115 {y}", col("#fff6b0", 0.46 - j * 0.04), 0.9)
        p.restore()
    fill(
        p,
        "M 8 71 L 33 51 L 51 56 L 80 44 L 100 56 L 121 67 L 110 93 L 69 119 L 29 105 Z",
        grad(43, 55, 80, 120, "#315f9a", "#142b59", "#14163e"),
    )
    fill(
        p,
        "M 8 71 Q 64 100 121 67 L 108 93 L 96 102 L 102 85 L 79 107 L 69 119 L 75 89 L 42 110 L 24 101 Z",
        grad(22, 74, 115, 98, "#3e6ca4", "#1c2860", "#342975", "#9f74d7"),
    )
    fill(
        p,
        "M 8 71 Q 15 65 32 64 L 88 60 Q 110 59 121 67 Q 79 101 8 71 Z",
        grad(67, 61, 67, 89, "#2993c1", "#7aeee5", "#3799d5"),
    )
    fill(
        p,
        "M 36 80 Q 43 81 46 81 Q 50 109 59 121 L 44 113 Q 38 105 36 80 Z",
        grad(39, 82, 54, 119, "#d1ffff", "#44ccf1", col("#50a9ff", 0)),
    )
    fill(
        p,
        "M 8 71 Q 10 59 30 52 L 42 50 Q 51 43 72 45 C 82 47 89 51 107 54 L 121 67 L 95 69 L 83 73 L 41 71 L 25 75 Z",
        grad(36, 48, 52, 74, "#163468", "#205578", "#11827e"),
    )
    fill(
        p,
        "M 16 66 L 41 49 L 61 46 L 81 46 L 98 55 L 114 62 Q 94 59 78 63 C 67 69 53 57 36 63 Z",
        grad(20, 66, 87, 46, "#14af9f", "#7ae9ad", "#f2ec9d"),
    )
    fill(
        p,
        "M 67 51 C 40 57 112 57 74 66 Q 50 71 46 81 L 36 79 C 43 68 63 67 69 64 C 99 58 35 58 67 51 Z",
        grad(62, 54, 50, 80, "#fff8c6", "#99ffff"),
    )
    for x, y, h in [(25, 60, 24), (34, 58, 18), (17, 65, 16), (91, 58, 16), (99, 60, 22), (108, 62, 12)]:
        p.save()
        p.translate(x, y)
        p.scale(h / 20, h / 20)
        fill(p, "M 0 -20 L 4 -9 L 2 -10 L 6 0 L -6 0 L -2 -10 L -4 -9 Z", "#123450")
        p.restore()
    p.save()
    p.translate(60, 53)
    p.scale(1.14, 1.02)
    fill(p, "M -10 0 L -6 -29 L 6 -29 L 10 0 Q 2 3 -10 0 Z", "#fffae2")
    fill(p, "M -8 -13 L 7 -18 L 9 -10 L -9 -5 Z", "#fe6952")
    fill(p, "M 0 -29 L 6 -29 L 10 0 L 3 1 Z", col("#764873", 0.36))
    fill(
        p,
        "M -10 -26 L -10 -29 L -7 -29 L -7 -38 L -10 -38 L 0 -45 L 10 -38 L 7 -38 L 7 -29 L 10 -29 L 10 -26 Z",
        "#17274a",
    )
    line(p, "M -8 -38 L 0 -45 L 8 -38", "#4780a1", 0.7)
    fill(p, Rto(-4, -37, 8, 8), "#fffbd3")
    shine(p, 0, -33, 11, "#ffe899", 0.93)
    p.restore()
    star(p, 24, 21, 8, "#8feaff")
    star(p, 114, 29, 5, "#ffe4a4")


def night(p, tiny):
    q = path("M 64 8 C 109 8 120 19 120 64 C 120 109 109 120 64 120 C 19 120 8 109 8 64 C 8 19 19 8 64 8 Z")
    p.save()
    p.setClipPath(q)
    fill(p, q, grad(15, 13, 79, 117, "#080e31", "#101950", "#17578b", "#112a61", "#071634"))
    shine(p, 107, 57, 66, "#a374ee", 0.8)
    shine(p, 18, 43, 46, "#1b8ea6", 0.68)
    for j in range(140):
        x = (j * 5.331) % 125
        y = (j * 3.597) % 81
        fill(p, oval(x, y, 0.16 + j % 11 * 0.033), col("#fffef6", 0.3 + 0.1 * (j % 6)))
    for j in range(2):
        for k in range(290):
            f = k / 289
            x = f * 140 - 6
            y = 38 + sin(f * 5.9 + 1.57) * 18 + 10 * sin(f * 9.2) + j * (13 + sin(f * 9) * 11)
            dx = 13 + 12 * cos(f * 4.8)
            h = 30 + 13 * sin(f * 6.3) + 3 * sin(k * 0.9)
            color = "#45ffda" if not j else "#7487ff"
            line(
                p,
                f"M {x} {y} Q {x + dx * 0.6} {y - h * 0.7} {x + dx} {y - h}",
                grad(
                    x, y, x + dx, y - h, col(color, 0.73 if not j else 0.42), col(color, 0.2), col(color, 0)
                ),
                0.78,
            )
    shine(p, 71, 35, 23, "#b2ffe8", 0.44)
    star(p, 88, 31, 7, "white")
    star(p, 34, 45, 3, "#a3fff1")
    fill(
        p,
        "M 4 58 L 20 64 L 30 61 L 56 77 L 75 76 L 103 55 L 107 57 L 116 47 L 122 50 L 122 99 L 2 99 Z",
        "#213469",
    )
    fill(p, "M 2 64 Q 35 65 42 77 L 78 78 L 106 64 L 129 50 L 126 128 L 4 124 Z", "#091536")
    fill(p, "M 6 79 Q 60 84 120 76 L 122 109 L 5 112 Z", radial(62, 82, 54, "#68dad9", "#2c5493", "#0a1436"))
    for i in range(12):
        x = 64 + 4 * sin(i * 8)
        y = 82 + 1.49 * i
        w = (33 - 2 * i) * (0.83 + 0.21 * sin(i * 7.5))
        line(p, f"M {x - w} {y} L {x + w} {y}", col("#baffee", 0.79 - 0.06 * i), 0.65)
    fill(
        p,
        "M 5 80 C 23 88 22 95 57 101 Q 85 88 124 85 L 126 128 L 2 125 Z",
        grad(0, 87, 0, 119, "#0b0d33", "#122757"),
    )
    if tiny:
        p.translate(-12, -13)
        p.scale(1.19, 1.19)
    # One floating cut of blue porcelain, not a glass disc.
    a = Path2()
    a.addRoundedRect(R(33, 44, 62, 33), 16.5, 16.5)
    fill(p, a, grad(48, 43, 58, 77, "#263d68", "#080e2b", "#0c1031"))
    line(p, a, grad(37, 48, 85, 75, "#befffa", "#4668a4", "#9bc2ff"), 1.3)
    for x in [54, 74]:
        shine(p, x, 60, 10, "#61fafa", 0.49)
        s = Path2()
        s.addRoundedRect(R(x - 4.7, 53, 9.4, 14.5), 4.7, 4.7)
        fill(p, s, "#edffff")
    p.restore()
    line(p, q, grad(35, 8, 71, 120, "#87c8ec", "#4b68ad", "#364677"), 1.3)


def sail(p, tiny):
    fill(p, oval(92, 28, 15), grad(90, 12, 99, 43, "#ffcb61", "#ff7654"))
    fill(
        p,
        "M 63 7 C 58 40 30 65 62 76 C 37 83 26 85 12 92 C 10 62 27 29 63 7 Z",
        grad(60, 11, 27, 90, "#85f8ef", "#11cad6", "#1387e7"),
    )
    fill(
        p,
        "M 66 37 C 65 61 52 62 66 73 Q 82 65 103 63 Q 77 59 66 37 Z",
        grad(60, 41, 74, 76, "#49cfe8", "#388ef9"),
    )
    fill(
        p,
        "M 8 101 C 44 76 88 91 122 56 C 108 100 72 112 39 107 Z",
        grad(11, 102, 119, 67, "#237ced", "#365ef7", "#6bb9fe"),
    )
    fill(p, "M 22 112 Q 61 124 99 99 Q 75 132 22 112 Z", "#5260d9")


def tide(p, tiny):
    # Two interlocking waves cut from a single disc; a sun sits in the opening.
    fill(
        p,
        "M 10 73 C 5 37 32 9 65 9 C 88 9 107 22 115 44 C 94 19 63 24 53 43 C 44 60 29 72 10 73 Z",
        grad(28, 64, 79, 8, "#24c3ba", "#18a0b6"),
    )
    fill(p, oval(80, 52, 17), grad(79, 35, 80, 69, "#ffcb56", "#ff764e"))
    fill(
        p,
        "M 12 82 C 44 79 44 58 57 54 C 54 80 91 96 119 57 C 120 89 97 116 69 119 C 46 122 23 107 12 82 Z",
        grad(15, 80, 85, 117, "#28d5c4", "#1677de"),
    )
    # An intentional, open negative-space curl.
    p.save()
    p.setCompositionMode(P.CompositionMode_Clear)
    fill(p, "M 6 91 Q 43 78 61 88 Q 90 104 121 75 L 109 93 Q 84 110 59 97 Q 38 84 6 103 Z", "#000000")
    p.restore()


def sample(j, n):
    m = max(256, n)
    im = QImage(m, m, QImage.Format_ARGB32_Premultiplied)
    im.fill(0)
    with P(im) as p:
        p.setRenderHint(P.Antialiasing)
        p.scale(m / 128, m / 128)
        [cape, night, sail, tide][j](p, n <= 32)
    return im.scaled(n, n, Qt.KeepAspectRatio, Qt.SmoothTransformation)


if __name__ == "__main__":
    app = QGuiApplication([])
    OUT.mkdir(exist_ok=True, parents=True)
    board = QImage(1440, 990, QImage.Format_ARGB32_Premultiplied)
    board.fill(C("#0a1020"))
    with P(board) as p:
        p.setRenderHints(P.Antialiasing | P.SmoothPixmapTransform)

        def text(x, y, s, size, c, b=False):
            f = QFont("Segoe UI" if s.isascii() else "Microsoft YaHei UI")
            f.setPixelSize(size)
            f.setWeight(QFont.DemiBold if b else QFont.Normal)
            p.setFont(f)
            p.setPen(C(c))
            p.drawText(V(x, y), s)

        text(48, 61, "LumaIsle", 37, "white", True)
        text(246, 59, "/   光屿图标    第二轮", 22, "#b1c4df")
        text(1167, 55, "A   +   E     /     R E V.   0 2", 17, "#6be1d1", True)
        for j, (k, name) in enumerate(
            [("A1", "灯塔浮岛"), ("A2", "极光栖地"), ("E1", "风帆与日"), ("E2", "潮汐之眼")]
        ):
            p.save()
            p.translate(40 + 690 * (j % 2), 99 + 436 * (j // 2))
            q = Path2()
            q.addRoundedRect(R(0, 0, 670, 413), 25, 25)
            fill(p, q, grad(0, 0, 650, 440, "#19263e", "#111a2c"))
            line(p, q, "#2c3b55", 1)
            text(35, 54, k, 21, "#79dfd3", True)
            text(84, 54, name, 23, "#fafbff", True)
            for n in [1024, 256, 48, 32, 16]:
                sample(j, n).save(str(OUT / f"{k}-{n}.png"))
            p.drawImage(R(32, 78, 306, 306), sample(j, 612))
            for l, bg in enumerate(["#090f1f", "#eef2f7"]):
                x = 367
                y = 84 + 140 * l
                q = Path2()
                q.addRoundedRect(R(x, y, 269, 125), 17, 17)
                fill(p, q, bg)
                for size, cx in [(48, 53), (32, 147), (16, 223)]:
                    p.drawImage(V(x + cx - size / 2, y + 62 - size / 2), sample(j, size))
            text(393, 380, "48 px", 15, "#99afcb")
            text(494, 380, "32 px", 15, "#99afcb")
            text(572, 380, "16 px", 15, "#99afcb")
            p.restore()
    board.save(str(OUT / "round-2.png"))
