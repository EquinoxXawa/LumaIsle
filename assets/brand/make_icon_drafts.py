"""LumaIsle 品牌图标概念稿生成器（纯 PySide6 / QtGui）。

输出：
  assets/brand/drafts/concept_a.png  1024
  assets/brand/drafts/concept_b.png  1024
  assets/brand/drafts/concept_c.png  1024
  assets/brand/drafts/icon-drafts-preview.png  三方案对比预览图
"""
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

OUT = Path(__file__).resolve().parent / "drafts"


def rgba(hex_color: str, alpha: float = 1.0) -> QtGui.QColor:
    c = QtGui.QColor(hex_color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def linear(x1, y1, x2, y2, stops) -> QtGui.QLinearGradient:
    g = QtGui.QLinearGradient(x1, y1, x2, y2)
    for pos, col in stops:
        g.setColorAt(pos, col)
    return g


def radial(cx, cy, r, stops) -> QtGui.QRadialGradient:
    g = QtGui.QRadialGradient(cx, cy, r)
    for pos, col in stops:
        g.setColorAt(pos, col)
    return g


def base_squircle(p: QtGui.QPainter, w: float, h: float):
    m = w * 0.046
    r = w * 0.235
    rect = QtCore.QRectF(m, m, w - 2 * m, h - 2 * m)
    path = QtGui.QPainterPath()
    path.addRoundedRect(rect, r, r)
    # deep glass base
    p.save()
    p.setClipPath(path)
    p.fillRect(rect, linear(0, 0, w, h, [
        (0.0, QtGui.QColor("#0a1223")),
        (0.48, QtGui.QColor("#0d1428")),
        (1.0, QtGui.QColor("#14102a")),
    ]))
    # atmospheric glows
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(radial(w * 0.26, h * 0.18, w * 0.62, [
        (0.0, rgba("#5bc8ff", 0.34)),
        (0.45, rgba("#5bc8ff", 0.10)),
        (1.0, rgba("#5bc8ff", 0.0)),
    ]))
    p.drawRect(rect)
    p.setBrush(radial(w * 0.80, h * 0.86, w * 0.64, [
        (0.0, rgba("#a47dff", 0.40)),
        (0.48, rgba("#8f6dff", 0.14)),
        (1.0, rgba("#8f6dff", 0.0)),
    ]))
    p.drawRect(rect)
    # fine noise-like subtle vignette
    p.setBrush(radial(w * 0.50, h * 0.48, w * 0.70, [
        (0.0, rgba("#000000", 0.0)),
        (0.70, rgba("#000000", 0.0)),
        (1.0, rgba("#02040c", 0.55)),
    ]))
    p.drawRect(rect)
    p.restore()
    # glass rim
    rim = linear(0, 0, w, h, [
        (0.0, rgba("#d9f3ff", 0.70)),
        (0.35, rgba("#85c9ff", 0.22)),
        (0.68, rgba("#bba6ff", 0.28)),
        (1.0, rgba("#f0b5ff", 0.55)),
    ])
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.setPen(QtGui.QPen(rim, w * 0.012))
    p.drawPath(path)
    # inner thin line
    inner = QtCore.QRectF(rect.x() + w * 0.022, rect.y() + w * 0.022,
                          rect.width() - w * 0.044, rect.height() - w * 0.044)
    p.setPen(QtGui.QPen(rgba("#d9f2ff", 0.12), w * 0.006))
    p.drawRoundedRect(inner, r - w * 0.022, r - w * 0.022)
    # top-left specular sweep
    p.save()
    p.setClipPath(path)
    spec = QtGui.QPainterPath()
    spec.addEllipse(QtCore.QRectF(w * 0.10, -h * 0.18, w * 0.85, h * 0.42))
    sg = linear(0, 0, w * 0.9, h * 0.25, [
        (0.0, rgba("#ffffff", 0.11)),
        (0.45, rgba("#bfe8ff", 0.04)),
        (1.0, rgba("#ffffff", 0.0)),
    ])
    p.fillPath(spec, sg)
    p.restore()
    return path


def glow_stroke(p: QtGui.QPainter, path: QtGui.QPainterPath, color_a: str, color_b: str,
                main_w: float, cap=QtCore.Qt.PenCapStyle.RoundCap):
    # soft outer bloom layers
    for width, alpha in ((main_w * 2.8, 0.05), (main_w * 2.1, 0.09),
                         (main_w * 1.55, 0.16), (main_w * 1.20, 0.30)):
        g = linear(160, 300, 880, 720, [
            (0.0, rgba(color_a, alpha)),
            (0.52, rgba("#a9c8ff", alpha * 0.9)),
            (1.0, rgba(color_b, alpha)),
        ])
        pen = QtGui.QPen(g, width, QtCore.Qt.PenStyle.SolidLine, cap,
                         QtCore.Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.drawPath(path)
    # luminous core
    g = linear(160, 300, 880, 720, [
        (0.0, QtGui.QColor("#8eefff")),
        (0.36, QtGui.QColor("#9bd3ff")),
        (0.68, QtGui.QColor("#b7a4ff")),
        (1.0, QtGui.QColor("#f0a6ff")),
    ])
    pen = QtGui.QPen(g, main_w, QtCore.Qt.PenStyle.SolidLine, cap,
                     QtCore.Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawPath(path)


def orb(p: QtGui.QPainter, cx: float, cy: float, r: float, warm=False):
    glow_col = "#ffd3f4" if warm else "#b8f2ff"
    for rr, aa in ((r * 4.2, 0.06), (r * 3.0, 0.10), (r * 2.1, 0.18), (r * 1.5, 0.30)):
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(radial(cx, cy, rr, [
            (0.0, rgba(glow_col, aa)),
            (0.55, rgba(glow_col, aa * 0.40)),
            (1.0, rgba(glow_col, 0.0)),
        ]))
        p.drawEllipse(QtCore.QPointF(cx, cy), rr, rr)
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(radial(cx - r * 0.25, cy - r * 0.30, r * 1.2, [
        (0.0, QtGui.QColor("#ffffff")),
        (0.55, QtGui.QColor("#e9f7ff")),
        (1.0, QtGui.QColor("#a9d7ff")),
    ]))
    p.drawEllipse(QtCore.QPointF(cx, cy), r, r)


def concept_a(p: QtGui.QPainter, w: float, h: float):
    """Liquid Wave · 流波"""
    base_squircle(p, w, h)
    # liquid ribbon
    path = QtGui.QPainterPath()
    path.moveTo(178, 592)
    path.cubicTo(282, 438, 384, 438, 492, 548)
    path.cubicTo(584, 642, 690, 626, 816, 492)
    glow_stroke(p, path, "#6fe6ff", "#ff9de9", 86)
    # ribbon specular highlight
    hi = QtGui.QPainterPath()
    hi.moveTo(196, 566)
    hi.cubicTo(292, 428, 386, 428, 490, 534)
    hi.cubicTo(580, 620, 682, 604, 790, 490)
    pen_hi = QtGui.QPen(rgba("#ffffff", 0.52), 15, QtCore.Qt.PenStyle.SolidLine,
                        QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen_hi)
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.drawPath(hi)
    orb(p, 806, 368, 42, warm=True)


def concept_b(p: QtGui.QPainter, w: float, h: float):
    """Liquid Island · 液态光岛"""
    base_squircle(p, w, h)
    # halo orbit behind capsule
    halo = QtGui.QPainterPath()
    halo.addEllipse(QtCore.QPointF(w * 0.5, h * 0.5), w * 0.355, h * 0.300)
    pen = QtGui.QPen(linear(120, 180, 900, 860, [
        (0.0, rgba("#77e7ff", 0.34)),
        (0.5, rgba("#a7a9ff", 0.12)),
        (1.0, rgba("#e2a3ff", 0.34)),
    ]), 6)
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.setPen(pen)
    p.drawPath(halo)
    # capsule island
    cr = QtCore.QRectF(w * 0.165, h * 0.365, w * 0.67, h * 0.27)
    cap_path = QtGui.QPainterPath()
    cap_path.addRoundedRect(cr, cr.height() / 2, cr.height() / 2)
    # outer soft bloom
    for width, alpha in ((38, 0.07), (24, 0.13), (12, 0.24)):
        p.setPen(QtGui.QPen(rgba("#8adfff", alpha), width, QtCore.Qt.PenStyle.SolidLine,
                            QtCore.Qt.PenCapStyle.RoundCap))
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.drawPath(cap_path)
    # glass body
    p.setPen(QtGui.QPen(linear(120, 330, 900, 660, [
        (0.0, QtGui.QColor("#b8f2ff")),
        (0.5, QtGui.QColor("#9ab8ff")),
        (1.0, QtGui.QColor("#e6a7ff")),
    ]), 12))
    p.setBrush(linear(0, cr.top(), 0, cr.bottom(), [
        (0.0, QtGui.QColor("#13203a")),
        (0.52, QtGui.QColor("#0c172d")),
        (1.0, QtGui.QColor("#1a1533")),
    ]))
    p.drawPath(cap_path)
    # liquid fill with wavy top edge, clipped inside capsule
    p.save()
    p.setClipPath(cap_path)
    wave = QtGui.QPainterPath()
    y0 = cr.top() + cr.height() * 0.56
    wave.moveTo(cr.left(), y0 + 12)
    wave.cubicTo(cr.left() + cr.width() * 0.22, y0 - 34,
                 cr.left() + cr.width() * 0.40, y0 + 38,
                 cr.left() + cr.width() * 0.62, y0 + 2)
    wave.cubicTo(cr.left() + cr.width() * 0.80, y0 - 26,
                 cr.left() + cr.width() * 0.92, y0 + 20,
                 cr.right(), y0 - 2)
    wave.lineTo(cr.right(), cr.bottom())
    wave.lineTo(cr.left(), cr.bottom())
    wave.closeSubpath()
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(linear(0, y0 - 30, 0, cr.bottom(), [
        (0.0, rgba("#82e9ff", 0.62)),
        (0.45, rgba("#7cc6ff", 0.52)),
        (1.0, rgba("#c294ff", 0.58)),
    ]))
    p.drawPath(wave)
    # wave crest highlight
    crest = QtGui.QPainterPath()
    crest.moveTo(cr.left(), y0 + 12)
    crest.cubicTo(cr.left() + cr.width() * 0.22, y0 - 34,
                  cr.left() + cr.width() * 0.40, y0 + 38,
                  cr.left() + cr.width() * 0.62, y0 + 2)
    crest.cubicTo(cr.left() + cr.width() * 0.80, y0 - 26,
                  cr.left() + cr.width() * 0.92, y0 + 20,
                  cr.right(), y0 - 2)
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.setPen(QtGui.QPen(rgba("#effdff", 0.55), 8, QtCore.Qt.PenStyle.SolidLine,
                        QtCore.Qt.PenCapStyle.RoundCap))
    p.drawPath(crest)
    # glass gloss band
    band = QtCore.QRectF(cr.left() + cr.width() * 0.10, cr.top() + cr.height() * 0.10,
                         cr.width() * 0.80, cr.height() * 0.24)
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(rgba("#ffffff", 0.07))
    p.drawRoundedRect(band, band.height() / 2, band.height() / 2)
    p.restore()
    orb(p, w * 0.785, h * 0.292, 34, warm=False)
    orb(p, w * 0.230, h * 0.700, 16, warm=True)


def concept_c(p: QtGui.QPainter, w: float, h: float):
    """Lumen Orbit · 光屿之环"""
    base_squircle(p, w, h)
    cx, cy = w * 0.5, h * 0.5
    # open orbit ring (arc 20% -> 86%)
    rect = QtCore.QRectF(cx - w * 0.27, cy - h * 0.27, w * 0.54, h * 0.54)
    path = QtGui.QPainterPath()
    path.arcMoveTo(rect, 52)
    path.arcTo(rect, 52, 275)
    glow_stroke(p, path, "#6fe6ff", "#a58cff", 54)
    # inner dark glass orb
    orb_r = w * 0.205
    p.setPen(QtGui.QPen(rgba("#d4efff", 0.26), 5))
    p.setBrush(linear(0, cy - orb_r, 0, cy + orb_r, [
        (0.0, QtGui.QColor("#162440")),
        (0.55, QtGui.QColor("#0b1326")),
        (1.0, QtGui.QColor("#1b1538")),
    ]))
    p.drawEllipse(QtCore.QPointF(cx, cy), orb_r, orb_r)
    # luminous droplet in center
    dr = QtGui.QPainterPath()
    top_y = cy - orb_r * 0.68
    bot_y = cy + orb_r * 0.54
    rw = orb_r * 0.40
    dr.moveTo(cx, top_y)
    dr.cubicTo(cx + rw * 0.45, top_y + (bot_y - top_y) * 0.30,
               cx + rw * 1.35, bot_y - rw * 0.72,
               cx, bot_y)
    dr.cubicTo(cx - rw * 1.35, bot_y - rw * 0.72,
               cx - rw * 0.45, top_y + (bot_y - top_y) * 0.30,
               cx, top_y)
    for width, alpha in ((36, 0.06), (22, 0.12), (10, 0.22)):
        p.setPen(QtGui.QPen(rgba("#8de5ff", alpha), width))
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.drawPath(dr)
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(linear(0, top_y, cx, bot_y, [
        (0.0, QtGui.QColor("#eafcff")),
        (0.38, QtGui.QColor("#8fe5ff")),
        (0.72, QtGui.QColor("#9fb4ff")),
        (1.0, QtGui.QColor("#e2a3ff")),
    ]))
    p.drawPath(dr)
    # highlight on droplet
    p.setPen(QtGui.QPen(rgba("#ffffff", 0.62), 10, QtCore.Qt.PenStyle.SolidLine,
                        QtCore.Qt.PenCapStyle.RoundCap))
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    hl = QtGui.QPainterPath()
    hl.moveTo(cx - rw * 0.33, cy - orb_r * 0.10)
    hl.cubicTo(cx - rw * 0.45, cy + orb_r * 0.12,
               cx - rw * 0.28, cy + orb_r * 0.30,
               cx - rw * 0.10, cy + orb_r * 0.36)
    p.drawPath(hl)
    # star on ring at gap edge
    orb(p, cx + w * 0.274, cy - h * 0.128, 34, warm=True)
    orb(p, cx - w * 0.236, cy + h * 0.218, 15, warm=False)


def render_icon(fn, size=1024) -> QtGui.QImage:
    img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QtGui.QColor(0, 0, 0, 0))
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing, True)
    p.scale(size / 1024.0, size / 1024.0)
    fn(p, 1024.0, 1024.0)
    p.end()
    return img


def make_preview(icons):
    w, h = 1800, 960
    img = QtGui.QImage(w, h, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QtGui.QColor("#070a12"))
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
    # background ambience
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(radial(300, 80, 700, [(0.0, rgba("#2c7bff", 0.22)), (1.0, rgba("#000000", 0.0))]))
    p.drawRect(0, 0, w, h)
    p.setBrush(radial(1550, 900, 800, [(0.0, rgba("#a55bff", 0.20)), (1.0, rgba("#000000", 0.0))]))
    p.drawRect(0, 0, w, h)
    # header
    p.setPen(QtGui.QColor("#f2f7ff"))
    f = QtGui.QFont("Microsoft YaHei UI")
    f.setPixelSize(42)
    f.setWeight(QtGui.QFont.Weight.DemiBold)
    p.setFont(f)
    p.drawText(QtCore.QRectF(64, 48, w - 128, 60),
               QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
               "LumaIsle 图标重设计 · 概念稿")
    p.setPen(rgba("#c7d4ea", 0.68))
    f2 = QtGui.QFont("Microsoft YaHei UI")
    f2.setPixelSize(19)
    p.setFont(f2)
    p.drawText(QtCore.QRectF(66, 112, w - 128, 30),
               QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
               "三个方向：流波 / 液态光岛 / 光屿之环     ·     请挑选一版，确认后我会生成完整 ICO / 托盘 / 安装器图标资产")
    cols = [
        ("A", "流波 · Liquid Wave", "延续品牌“波浪”识别，用一条发光液态光带构成流动的 L 形轨迹；右上光点代表“光屿”。\n小尺寸识别度最高，适合直接承担主图标。"),
        ("B", "液态光岛 · Liquid Island", "让“灵动岛”本身成为图标主体：玻璃胶囊里盛着半满的液态光，波浪液面和亮边构成视觉焦点。\n最具产品指向性，一眼联想到桌面胶囊。"),
        ("C", "光屿之环 · Lumen Orbit", "外部光环环绕中心光滴，形成“星球 / 岛屿”的象征；环形留出缺口，让图标更轻盈。\n最偏品牌徽章感，适合发布会与安装器大图。"),
    ]
    card_w, card_h = 520, 720
    gap = 38
    start_x = (w - (card_w * 3 + gap * 2)) / 2
    top = 176
    for i, ((code, name, desc), ico) in enumerate(zip(cols, icons)):
        x = start_x + i * (card_w + gap)
        card = QtCore.QRectF(x, top, card_w, card_h)
        p.setPen(QtGui.QPen(rgba("#cfe7ff", 0.14), 1.5))
        p.setBrush(QtGui.QColor(255, 255, 255, 10))
        p.drawRoundedRect(card, 28, 28)
        # big icon
        big = 300
        scaled = ico.scaled(big, big, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                            QtCore.Qt.TransformationMode.SmoothTransformation)
        p.drawImage(QtCore.QPointF(x + (card_w - big) / 2, top + 40), scaled)
        # title
        p.setPen(QtGui.QColor("#f4f9ff"))
        ft = QtGui.QFont("Microsoft YaHei UI")
        ft.setPixelSize(25)
        ft.setWeight(QtGui.QFont.Weight.DemiBold)
        p.setFont(ft)
        p.drawText(QtCore.QRectF(x + 28, top + 358, card_w - 56, 38),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   f"{code} · {name}")
        p.setPen(rgba("#aebed8", 0.82))
        p.setFont(f2)
        p.drawText(QtCore.QRectF(x + 28, top + 404, card_w - 56, 70),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.TextFlag.TextWordWrap, desc)
        # size row
        p.setPen(rgba("#8fa3c2", 0.85))
        p.setFont(f2)
        p.drawText(QtCore.QRectF(x + 28, top + 496, card_w - 56, 26),
                   QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                   "多尺寸效果")
        sx = x + 28
        sy = top + 536
        for s in (96, 64, 48, 32, 24, 16):
            im = ico.scaled(s, s, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                            QtCore.Qt.TransformationMode.SmoothTransformation)
            p.drawImage(QtCore.QPointF(sx, sy + (96 - s) / 2), im)
            sx += s + 12
        # light strip mini preview
        light = QtCore.QRectF(x + 28, top + 650, card_w - 56, 48)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor("#eef3fb"))
        p.drawRoundedRect(light, 12, 12)
        s32 = ico.scaled(32, 32, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                         QtCore.Qt.TransformationMode.SmoothTransformation)
        p.drawImage(QtCore.QPointF(light.x() + 12, light.y() + 8), s32)
        p.setPen(QtGui.QColor("#172033"))
        fp = QtGui.QFont("Microsoft YaHei UI")
        fp.setPixelSize(16)
        p.setFont(fp)
        p.drawText(QtCore.QRectF(light.x() + 54, light.y(), light.width() - 64, light.height()),
                   QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
                   "浅色背景 / 32px 托盘观感")
    p.end()
    return img


def main():
    app = QtWidgets.QApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)
    concepts = [("concept_a.png", concept_a), ("concept_b.png", concept_b), ("concept_c.png", concept_c)]
    icons = []
    for name, fn in concepts:
        ico = render_icon(fn)
        ico.save(str(OUT / name))
        icons.append(ico)
    preview = make_preview(icons)
    preview.save(str(OUT / "icon-drafts-preview.png"))
    print("ICON_DRAFTS_OK", OUT)


if __name__ == "__main__":
    main()
