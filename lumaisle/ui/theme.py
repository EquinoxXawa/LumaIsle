# -*- coding: utf-8 -*-
"""主题：浅色 / 深色毛玻璃配色、字体、图标码位。auto 模式按身后画面亮度自动切换。"""
from __future__ import annotations

from functools import lru_cache

from PySide6 import QtCore, QtGui

UI_FAMILIES = ["HarmonyOS Sans", "MiSans", "Segoe UI Variable Text", "Microsoft YaHei UI", "Segoe UI"]
NUM_FAMILIES = ["HarmonyOS Sans", "Segoe UI Variable Display", "Segoe UI"]
ICON_FAMILIES = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]


class UI:
    """共享逻辑像素；DPI 由 Qt 处理，不再额外乘屏幕倍率。"""
    CAPTION, BODY, TITLE, METRIC = 11, 13, 15, 20
    GAP, INSET, GUTTER = 8, 12, 16
    FIELD_RADIUS, CARD_RADIUS, PANEL_RADIUS = 10, 16, 30
    FIELD_HEIGHT, ROW_HEIGHT = 34, 38
    NARROW = 520


def relative_luminance(color: QtGui.QColor) -> float:
    def linear(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return sum(linear(c) * w for c, w in zip(color.getRgbF(), (0.2126, 0.7152, 0.0722)))


def contrasting_ink(background: QtGui.QColor) -> QtGui.QColor:
    return QtGui.QColor("#101322" if relative_luminance(background) > 0.20 else "#ffffff")


def readable_accent(accent: QtGui.QColor, surface: QtGui.QColor) -> QtGui.QColor:
    """保留品牌色相，仅把用作文字的强调色调到参考底色的可读范围。"""
    bg = relative_luminance(surface)
    target = contrasting_ink(surface)
    for i in range(17):
        ink = QtGui.QColor.fromRgbF(*(a + (b - a) * i / 16 for a, b in
                                     zip(accent.getRgbF()[:3], target.getRgbF()[:3])))
        fg = relative_luminance(ink)
        if (max(fg, bg) + 0.05) / (min(fg, bg) + 0.05) >= 4.5:
            return ink
    return target


class G:
    """Segoe Fluent Icons 码位。"""
    BACK = "\uE72B"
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
    font = custom.get('font') if getattr(globals().get('theme'), 'pal_name', '') == 'atelier' else ''
    f.setFamilies(NUM_FAMILIES + UI_FAMILIES if num else ([font] if font else []) + list(UI_FAMILIES))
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


# 岛屿色谱。依次为标识、名称、深色、迎光面、背光面、主色、环境光、前景色。
# 颜色全部随源码和安装包提供；切换、导入和预览无需本地的第三方主题文件。
_COLLECTION = (
    ("harbor", "月港", True,  "#163147", "#0C162A", "#78E3D0", "#6D9CFF", "#F1FAFF"),
    ("mist",   "晨雾", False, "#F7FBFF", "#D4E6F1", "#165EAB", "#7FADEF", "#102A44"),
    ("slate",  "墨岩", True,  "#27282C", "#0D0E11", "#F0EEE8", "#AAB4BE", "#F8F8F6"),
    ("tide",   "深海", True,  "#182E68", "#0B143E", "#75D7FF", "#557BFE", "#F2F7FF"),
    ("glacier","冰川", False, "#EAFDFF", "#B4DCF6", "#064B8E", "#4FCFD6", "#0C2740"),
    ("fern",   "苔原", True,  "#203D32", "#0C211E", "#C4EC86", "#50AC90", "#F2FBED"),
    ("jade",   "青瓷", False, "#EEFBF3", "#B9E3D4", "#006451", "#74CBB2", "#0A342E"),
    ("dusk",   "余晖", True,  "#482B29", "#221824", "#FFC183", "#E67D61", "#FFF5E9"),
    ("sand",   "沙洲", False, "#FFF9EA", "#F2D9B7", "#914218", "#F6AA63", "#392316"),
    ("plum",   "晚樱", True,  "#48223A", "#261528", "#FFABCA", "#DB7195", "#FFF1F7"),
    ("iris",   "紫藤", False, "#FAF7FF", "#DBD1F8", "#5C3B9E", "#BB8CF1", "#271841"),
)


def _palette(dark, lit, shade, accent, glow, ink):
    def rgb(value):
        return QtGui.QColor(value).getRgb()[:3]

    front, rear, text, light = map(rgb, (lit, shade, ink, glow))
    edge = (255, 255, 255) if dark else text
    popup = rear if dark else front
    return {
        "dark": dark, "text": text, "t2": 0.84, "t3": 0.71,
        "tint": (*front, 198 if dark else 224), "tint2": (*rear, 213 if dark else 218),
        "on": accent, "glow": glow, "pill": (*rgb(accent), 255), "fill": accent,
        "track": (*edge, 37), "card": (255, 255, 255, 24 if dark else 128),
        "hover": (*edge, 36 if dark else 22), "outline": (*edge, 28),
        "rim1": (255, 255, 255, 84 if dark else 170), "rim2": (*light, 58),
        "up": "#FF9691" if dark else "#AE1D30", "down": "#6EE8BB" if dark else "#006646",
        "menu": (f"rgba({popup[0]},{popup[1]},{popup[2]},248)", ink,
                 f"rgba({edge[0]},{edge[1]},{edge[2]},30)"),
        "glass": ((*rear, 78) if dark else (255, 255, 255, 136),
                  (*light, 14), (255, 255, 255, 18 if dark else 52), (*edge, 36)),
    }


PALETTES = {key: _palette(*colors) for key, name, *colors in _COLLECTION}
THEME_NAMES = [("auto", "随光自动")] + [(row[0], row[1]) for row in _COLLECTION]
_LEGACY = {
    "dark": "harbor", "light": "mist", "sky": "glacier", "rouge": "plum",
    "brim-dark": "slate", "brim-light": "mist", "brim-dracula": "harbor",
    "brim-github-dark": "slate", "brim-github-light": "mist",
    "brim-night-owl": "tide", "brim-one-dark-pro": "fern",
}


def resolve_mode(name):
    name = _LEGACY.get(name, name)
    return name if name in PALETTES else "auto"


custom = {}


class Theme(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self, mode: str = "auto"):
        super().__init__()
        self.mode = resolve_mode(mode)
        self._lum = 0.5
        self.pal_name = None
        self._apply(self.mode if self.mode in PALETTES else "harbor")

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
        self._apply("harbor" if want else "mist")

    def set_mode(self, mode: str):
        self.mode = resolve_mode(mode)
        self._flip_since = None
        pal = self.mode if self.mode in PALETTES else ("mist" if self._lum > 0.64 else "harbor")
        self._apply(pal)

    def _apply(self, pal: str):
        changed = pal != getattr(self, "pal_name", None)
        if changed:
            _ui_font_cached.cache_clear()
            ui_metrics.cache_clear()
        self.pal_name = pal
        self.pal = PALETTES[pal]
        self.dark = self.pal["dark"]
        # 区分着色面与其上的文字。部分浅色强调色不能直接作为前景。
        self._accent_ink = readable_accent(self.accent, self.tint())
        self._on_ink = contrasting_ink(self.accent)
        self._pill_ink = contrasting_ink(self.active_pill())
        if changed:
            self.changed.emit()

    # --- 颜色（按当前主题的色板） ---
    def studio(self, key, default):
        return custom.get(key, default) if self.pal_name == 'atelier' else default

    def detail(self, key, default):
        if self.pal_name != 'atelier' or key not in custom:return default
        color = readable_accent(QtGui.QColor(custom[key]), self.tint())
        color.setAlpha(default.alpha())
        return color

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
        g = QtGui.QLinearGradient(rect.left(), rect.top(), rect.right() * 0.68 + rect.left() * 0.32, rect.bottom())
        g.setColorAt(0, self._c("tint"))
        g.setColorAt(1, QtGui.QColor(*g2))
        return QtGui.QBrush(g)

    def ambient_brush(self, rect):
        glow = self._c("glow")
        glow.setAlpha(29 if self.dark else 38)
        fade = QtGui.QColor(glow)
        fade.setAlpha(0)
        g = QtGui.QRadialGradient(rect.right() - 0.1 * rect.width(), rect.top(), max(rect.width() * 0.7, 1.0))
        g.setColorAt(0, glow)
        g.setColorAt(1, fade)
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
        c = QtGui.QColor(self._pill_ink)
        c.setAlphaF(max(0.0, min(1.0, a)))
        return c

    def accent_text(self):
        return QtGui.QColor(self._accent_ink)

    def stroke(self, strong=False):
        return self.text(0.24 if strong else 0.12)

    def status(self, kind):
        return QtGui.QColor({
            "success": ("#73E6BC", "#056744"), "error": ("#FF979D", "#A51632"),
            "warning": ("#FFCE78", "#824800"), "info": ("#87D9FF", "#075888"),
        }[kind][0 if self.dark else 1])

    def readability_veil(self, opacity):
        # 低透明度叠在相反明度的桌面时，为文字补一层轻薄衬底，保留用户的透明度差异。
        contrast_risk = self._lum if self.dark else 1.0 - self._lum
        strength = max(0.0, min(1.0, (contrast_risk - 0.16) / 0.60))
        veil = QtGui.QColor("#090D1B" if self.dark else "#FAFCFF")
        veil.setAlphaF(strength * (0.18 + (1 - opacity) * 0.54))
        return veil

    def dialog_style(self):
        surface, fg, selected = self.menu_qss()
        return (f"QDialog,QMessageBox{{background:{surface};color:{fg}}}"
                f"QLabel{{background:transparent;color:{fg};font-size:13px}}"
                f"QPushButton{{color:{fg};background:{self.qss_color(self.card())};"
                f"border:1px solid {self.qss_color(self.stroke(True))};border-radius:9px;padding:6px 16px}}"
                f"QPushButton:hover{{background:{selected}}}"
                f"QPushButton:focus{{border-color:{self.accent_text().name()}}}")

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
        c = QtGui.QColor(self._on_ink)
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


theme = Theme()
