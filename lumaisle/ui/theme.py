# -*- coding: utf-8 -*-
"""主题：浅色 / 深色毛玻璃配色、字体、图标码位。auto 模式按身后画面亮度自动切换。"""
from __future__ import annotations

from functools import lru_cache

from PySide6 import QtCore, QtGui

UI_FAMILIES = ["HarmonyOS Sans", "MiSans", "Segoe UI Variable Text", "Microsoft YaHei UI", "Segoe UI"]
NUM_FAMILIES = ["HarmonyOS Sans", "Segoe UI Variable Display", "Segoe UI"]
ICON_FAMILIES = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]


class G:
    """Segoe Fluent Icons 码位。"""
    HOME = "\uE80F"
    MESSAGE = "\uE8BD"
    MAIL = "\uE715"
    STOCK = "\uEAFC"
    SUN = "\uE706"
    CLOUD = "\uE753"
    SLIDERS = "\uE9E9"
    WINDOWS = "\uE7C4"
    CPU = "\uE950"
    PULSE = "\uE9D9"
    CLIP = "\uE77F"
    COPY = "\uE8C8"
    TRANSLATE = "\uF2B7"
    VOLUME = "\uE767"
    VOLUME_LOW = "\uE995"
    MUTE = "\uE74F"
    WIFI = "\uE701"
    BT = "\uE702"
    GLOBE = "\uE774"
    SNIP = "\uE924"
    PLAY = "\uE768"
    PAUSE = "\uE769"
    PREV = "\uE892"
    NEXT = "\uE893"
    PIN = "\uE718"
    UNPIN = "\uE77A"
    CLOSE = "\uE711"
    REFRESH = "\uE72C"
    POWER = "\uE7E8"
    SPEED = "\uEC4A"
    BOLT = "\uE945"
    OPEN = "\uE8A7"
    APPS = "\uECA5"
    GEAR = "\uE713"
    IMAGE = "\uE91B"
    CHECK = "\uE73E"
    BELL = "\uEA8F"
    CHAT = "\uE8F2"
    MUSIC = "\uE8D6"
    MONITOR = "\uE7F4"
    TRASH = "\uE74D"
    UP = "\uE74A"
    DOWN = "\uE74B"
    ADD = "\uE710"
    POINTER = "\uE8B0"
    EYE = "\uE890"
    EYE_OFF = "\uED1A"
    SEARCH = "\uE721"
    LIVE = "\uE720"   # 麦克风


@lru_cache(maxsize=160)
def _ui_font_cached(px: int, weight: QtGui.QFont.Weight, num: bool) -> QtGui.QFont:
    f = QtGui.QFont()
    f.setFamilies(NUM_FAMILIES + UI_FAMILIES if num else UI_FAMILIES)
    f.setPixelSize(max(1, px))
    f.setWeight(weight)
    f.setHintingPreference(QtGui.QFont.HintingPreference.PreferNoHinting)
    return f


def ui_font(px: float, weight: QtGui.QFont.Weight = QtGui.QFont.Weight.Normal, num: bool = False) -> QtGui.QFont:
    return _ui_font_cached(max(1, round(px)), weight, bool(num))


@lru_cache(maxsize=160)
def _icon_font_cached(px: int) -> QtGui.QFont:
    f = QtGui.QFont()
    f.setFamilies(ICON_FAMILIES)
    f.setPixelSize(max(1, px))
    return f


def icon_font(px: float) -> QtGui.QFont:
    return _icon_font_cached(max(1, round(px)))


@lru_cache(maxsize=160)
def ui_metrics(px: float, weight: QtGui.QFont.Weight = QtGui.QFont.Weight.Normal,
               num: bool = False) -> QtGui.QFontMetrics:
    return QtGui.QFontMetrics(ui_font(px, weight, num))


W = QtGui.QFont.Weight


# 每个主题一套色板。文字色 text + 次级 / 弱化透明度 t2 / t3，均按各自玻璃底色单独调过对比度。
PALETTES = {
    "dark": {
        "dark": True, "text": (255, 255, 255), "t2": 0.66, "t3": 0.45,
        "tint": (30, 34, 68, 150), "tint2": (46, 32, 82, 165),
        "card": (255, 255, 255, 32), "hover": (255, 255, 255, 52),
        "pill": (167, 139, 250, 222), "pill_fg": "#141426",
        "track": (255, 255, 255, 44), "fill": "#a78bfa",
        "on": "#3b82f6", "up": "#ff5a52", "down": "#35c98e",
        "rim1": (255, 255, 255, 96), "rim2": (165, 180, 255, 46), "outline": (255, 255, 255, 30),
        "menu": ("rgba(36,36,40,240)", "white", "rgba(255,255,255,40)"),
        "glass": ((14, 18, 42, 172), (124, 92, 255, 44), (255, 255, 255, 40), (150, 140, 255, 72)),
    },
    # 浅色：玻璃底做得更"实"（不透出身后的深色），文字更深，保证股票 / 天气等小字可读
    "light": {
        "dark": False, "text": (16, 18, 24), "t2": 0.74, "t3": 0.56,
        "tint": (238, 240, 245, 205), "card": (255, 255, 255, 150), "hover": (0, 0, 0, 14),
        "pill": (255, 255, 255, 250), "track": (0, 0, 0, 30), "fill": (255, 255, 255, 255),
        "on": "#2f6fe0", "up": "#d42c25", "down": "#08875a",
        "rim1": (255, 255, 255, 200), "rim2": (255, 255, 255, 60), "outline": (0, 0, 0, 40),
        "menu": ("rgba(248,248,250,245)", "#14161c", "rgba(0,0,0,18)"),
        "glass": ((238, 242, 252, 186), (104, 150, 255, 36), (255, 255, 255, 112), (138, 164, 230, 95)),
    },
    # 胭脂撞色：墨黑玻璃 + 胭脂粉 FF7CA2 强调色，正文白色
    "rouge": {
        "dark": True, "text": (255, 255, 255), "t2": 0.70, "t3": 0.50,
        "tint": (0, 0, 0, 205), "card": (255, 255, 255, 24), "hover": (255, 255, 255, 34),
        "pill": (255, 124, 162, 235), "pill_fg": "#000000", "track": (255, 255, 255, 36), "fill": "#FF7CA2",
        "on": "#FF7CA2", "on_fg": "#000000", "up": "#FF7CA2", "down": "#5fe0b0",
        "rim1": (255, 124, 162, 170), "rim2": (255, 124, 162, 40), "outline": (0, 0, 0, 140),
        "menu": ("rgba(8,8,10,245)", "white", "rgba(255,124,162,90)"),
        "glass": ((18, 8, 14, 182), (255, 124, 162, 44), (255, 208, 222, 36), (255, 124, 162, 86)),
    },
    # 晴空渐变：晴空亮蓝 32ABFD → 柔白浅杏 F7EFE1，正文深海军蓝（两端对比度都足够）
    "sky": {
        "dark": False, "text": (12, 32, 56), "t2": 0.78, "t3": 0.60,
        "tint": (50, 171, 253, 215), "tint2": (247, 239, 225, 230),
        "card": (255, 255, 255, 105), "hover": (255, 255, 255, 120),
        "pill": (255, 255, 255, 190), "track": (12, 32, 56, 34), "fill": (255, 255, 255, 250),
        "on": "#1667c9", "up": "#d42c25", "down": "#06805a",
        "rim1": (255, 255, 255, 210), "rim2": (255, 255, 255, 70), "outline": (12, 32, 56, 60),
        "menu": ("rgba(247,239,225,248)", "#0c2038", "rgba(50,171,253,70)"),
        "glass": ((224, 242, 255, 184), (50, 171, 253, 40), (255, 255, 255, 122), (62, 150, 232, 115)),
    },
}

THEME_NAMES = [("auto", "跟随背景自动"), ("light", "浅色毛玻璃"), ("dark", "深色毛玻璃"),
               ("rouge", "胭脂撞色"), ("sky", "晴空渐变")]


class Theme(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self, mode: str = "auto"):
        super().__init__()
        self.mode = mode
        self._lum = 0.5
        self.pal_name = None
        self._apply(mode if mode in PALETTES else "dark")

    # --- 自动切换（带滞回，避免在中间亮度来回跳） ---
    def feed_luminance(self, lum: float):
        import time as _t
        self._lum = self._lum * 0.8 + lum * 0.2
        if self.mode != "auto":
            return
        elif self.dark and self._lum > 0.64:
            want = False
        elif not self.dark and self._lum < 0.42:
            want = True
        else:
            want = self.dark
        if want == self.dark:
            self._flip_since = None
            return
        now = _t.monotonic()
        if self.mode == "auto":
            # 身后画面要持续越过阈值 3 秒才切换，滚动的网页之类不会让玻璃来回闪
            if getattr(self, "_flip_since", None) is None:
                self._flip_since = now
                return
            if now - self._flip_since < 3.0:
                return
        self._flip_since = None
        self._apply("dark" if want else "light")

    def set_mode(self, mode: str):
        self.mode = mode
        pal = mode if mode in PALETTES else ("dark" if self.dark else "light")
        self._apply(pal)

    def _apply(self, pal: str):
        changed = pal != getattr(self, "pal_name", None)
        self.pal_name = pal
        self.pal = PALETTES[pal]
        self.dark = self.pal["dark"]
        if changed:
            self.changed.emit()

    # --- 颜色（按当前主题的色板） ---
    def _c(self, key: str, a: float = 1.0) -> QtGui.QColor:
        c = QtGui.QColor(*self.pal[key]) if isinstance(self.pal[key], tuple) else QtGui.QColor(self.pal[key])
        c.setAlphaF(max(0.0, min(1.0, c.alphaF() * a)))
        return c

    def text(self, a: float = 1.0) -> QtGui.QColor:
        return self._c("text", a)

    def text2(self, a: float = 1.0) -> QtGui.QColor:
        return self._c("text", self.pal["t2"] * a)

    def text3(self, a: float = 1.0) -> QtGui.QColor:
        return self._c("text", self.pal["t3"] * a)

    def tint(self) -> QtGui.QColor:
        return self._c("tint")

    def tint_brush(self, rect: QtCore.QRectF) -> QtGui.QBrush:
        """玻璃色调：渐变主题用纵向渐变，其余为纯色。"""
        g2 = self.pal.get("tint2")
        if not g2:
            return QtGui.QBrush(self.tint())
        g = QtGui.QLinearGradient(rect.left(), rect.top(), rect.right() * 0.25 + rect.left() * 0.75, rect.bottom())
        g.setColorAt(0, self._c("tint"))
        g.setColorAt(1, QtGui.QColor(*g2))
        return QtGui.QBrush(g)

    def card(self, a: float = 1.0) -> QtGui.QColor:
        return self._c("card", a)

    def hover(self) -> QtGui.QColor:
        return self._c("hover")

    def active_pill(self) -> QtGui.QColor:
        """导航当前项的圆角底。"""
        return self._c("pill")

    def pill_text(self, a: float = 1.0) -> QtGui.QColor:
        """当前项（亮色底块）上的文字颜色。"""
        fg = self.pal.get("pill_fg")
        if not fg:
            return self.text(a)
        c = QtGui.QColor(fg)
        c.setAlphaF(max(0.0, min(1.0, a)))
        return c

    def track(self) -> QtGui.QColor:
        return self._c("track")

    def fill(self) -> QtGui.QColor:
        """滑块填充。"""
        return self._c("fill")

    @property
    def accent(self) -> QtGui.QColor:
        return self._c("on")

    def on_color(self) -> QtGui.QColor:
        return self._c("on")

    def on_fg(self, a: float = 1.0) -> QtGui.QColor:
        c = QtGui.QColor(self.pal.get("on_fg", "#ffffff"))
        c.setAlphaF(a)
        return c

    def up(self) -> QtGui.QColor:       # A 股习惯：红涨
        return self._c("up")

    def down(self) -> QtGui.QColor:     # 绿跌
        return self._c("down")

    def rim_top(self) -> QtGui.QColor:
        return self._c("rim1")

    def rim_bottom(self) -> QtGui.QColor:
        return self._c("rim2")

    def outline(self) -> QtGui.QColor:
        return self._c("outline")

    def menu_qss(self) -> tuple[str, str, str]:
        return self.pal["menu"]

    def glass_colors(self) -> tuple[QtGui.QColor, QtGui.QColor, QtGui.QColor, QtGui.QColor]:
        """当前主题专属的玻璃配色：底色 / 主题染色 / 顶部柔光 / 边框。"""
        base, tint, sheen, border = self.pal["glass"]
        return QtGui.QColor(*base), QtGui.QColor(*tint), QtGui.QColor(*sheen), QtGui.QColor(*border)

    def qss_color(self, c: QtGui.QColor) -> str:
        return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


KIND_COLORS = {
    "qq": QtGui.QColor("#12b7f5"),
    "wechat": QtGui.QColor("#07c160"),
    "mail": QtGui.QColor("#ff9f0a"),
    "stock": QtGui.QColor("#ff5a52"),
    "other": QtGui.QColor("#8e8e93"),
}


def _load_brim_themes():
    """加载随应用附带的 BrimDeck 风格面板主题（Apache-2.0，见 data/brim-themes）。"""
    import json
    import os
    import re
    from pathlib import Path

    folder = Path(__file__).resolve().parents[2] / "data" / "brim-themes"
    if not folder.is_dir():
        return

    def _hex_rgb(s):
        s = str(s or "#FFFFFF").lstrip("#")
        if len(s) == 8:
            s = s[2:]
        try:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except Exception:
            return 255, 255, 255

    def _rgba(s):
        s = str(s or "#FFFFFF").lstrip("#")
        if len(s) == 8:
            try:
                return (int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16), int(s[0:2], 16))
            except Exception:
                pass
        return _hex_rgb(s) + (255,)

    for fn in sorted(folder.glob("*.json")):
        try:
            txt = fn.read_text(encoding="utf-8")
            txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
            # 只去掉整行注释，避免把字符串里的 https:// 误当注释截断
            txt = re.sub(r"(?m)^\s*//[^\n]*$", "", txt)
            txt = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", txt)
            txt = re.sub(r",\s*([}\]])", r"\1", txt)
            d = json.loads(txt, strict=False)
            c = d.get("colors") or {}
            tid = "brim-" + str(d.get("id") or fn.stem)
            if tid in PALETTES:
                continue
            surface = _rgba(c.get("surface", "#000000"))
            lum = (0.2126 * surface[0] + 0.7152 * surface[1] + 0.0722 * surface[2]) / 255.0
            dark = lum < 0.5
            text = _hex_rgb(c.get("textPrimary", "#FFFFFF" if dark else "#101218"))
            sec = _rgba(c.get("textSecondary", "#9EFFFFFF" if dark else "#B0000000"))
            ter = _rgba(c.get("textTertiary", "#8CFFFFFF" if dark else "#8C000000"))
            accent = _hex_rgb(c.get("accent", "#0A84FF"))
            accent_css = "#%02X%02X%02X" % accent
            track = _rgba(c.get("track", "#32FFFFFF"))
            fill = _rgba(c.get("fill", "#12FFFFFF"))
            hover = _rgba(c.get("hover", "#18FFFFFF"))
            outline = _rgba(c.get("outline", "#24FFFFFF"))
            rim = _rgba(c.get("rim", "#12FFFFFF"))
            popup = _hex_rgb(c.get("popup", "#1A1A1D" if dark else "#F5F5F7"))
            PALETTES[tid] = {
                "dark": dark, "text": text,
                "t2": max(0.35, sec[3] / 255.0), "t3": max(0.28, ter[3] / 255.0),
                "tint": (surface[0], surface[1], surface[2], 225 if dark else 215),
                "card": fill, "hover": hover, "pill": accent + (225,),
                "track": track, "fill": accent_css, "on": accent_css,
                "on_fg": c.get("onAccent", "#FFFFFF" if not dark else "#000000"),
                "up": "#" + str(c.get("danger", "#FF5A52")).lstrip("#")[-6:],
                "down": "#" + str(c.get("success", "#30D158")).lstrip("#")[-6:],
                "rim1": rim, "rim2": outline, "outline": outline,
                "menu": (f"rgba({popup[0]},{popup[1]},{popup[2]},242)",
                         "#" + "".join(f"{x:02x}" for x in text),
                         f"rgba({accent[0]},{accent[1]},{accent[2]},110)"),
            }
            THEME_NAMES.append((tid, "Brim · " + str(d.get("name") or d.get("id") or fn.stem)))
        except Exception:
            continue


_load_brim_themes()

# Dracula Neon：保留 Dracula 暗底，增加青/粉/橙功能色与表面渐变。
PALETTES["brim-dracula"] = {
    "dark": True,
    "text": (248, 248, 242), "t2": 0.74, "t3": 0.52,
    "tint": (30, 32, 66, 155), "tint2": (56, 34, 96, 170),
    "card": (255, 255, 255, 30), "hover": (255, 255, 255, 50),
    "pill": (189, 147, 249, 226), "pill_fg": "#171322",
    "track": (255, 255, 255, 48), "fill": "#BD93F9",
    "on": "#BD93F9", "on_fg": "#171322",
    "up": "#FF5555", "down": "#50FA7B",
    "rim1": (205, 188, 255, 160), "rim2": (139, 233, 253, 90),
    "outline": (255, 255, 255, 44),
    "menu": ("rgba(26,27,38,236)", "#F8F8F2", "rgba(189,147,249,120)"),
    # Dracula Neon 语义色
    "cyan": "#8BE9FD", "pink": "#FF79C6", "orange": "#FFB86C",
    "yellow": "#F1FA8C", "green": "#50FA7B", "red": "#FF5555",
    "purple": "#BD93F9", "secondary": "#BFC4DC", "muted": "#7E84A3",
    "glass": ((21, 19, 48, 176), (189, 147, 249, 42), (206, 238, 255, 40), (189, 147, 249, 86)),
}
for _i, (_tid, _lbl) in enumerate(THEME_NAMES):
    if _tid == "brim-dracula":
        THEME_NAMES[_i] = (_tid, "Brim · Dracula Neon")

# 所有 BrimDeck 主题也由各自的 surface + accent 推导专属玻璃配色。
for _tid, _pal in PALETTES.items():
    if "glass" in _pal:
        continue
    _t = _pal.get("tint", (30, 34, 68, 150))
    _acc = QtGui.QColor(_pal.get("on", "#a78bfa"))
    if _pal.get("dark"):
        _base = (int(_t[0] * 0.55), int(_t[1] * 0.55), int(_t[2] * 0.65), 172)
        _sheen = (255, 255, 255, 42)
        _ba = 86
    else:
        _base = (int(_t[0] * 0.30 + 255 * 0.70), int(_t[1] * 0.30 + 255 * 0.70),
                 int(_t[2] * 0.30 + 255 * 0.70), 184)
        _sheen = (255, 255, 255, 118)
        _ba = 128
    _pal["glass"] = (_base, (_acc.red(), _acc.green(), _acc.blue(), 42), _sheen,
                     (_acc.red(), _acc.green(), _acc.blue(), _ba))

theme = Theme()
