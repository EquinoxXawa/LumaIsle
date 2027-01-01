"""初见光屿：所有选项只保留草稿，点击完成才写入配置。"""

from __future__ import annotations
import math
from PySide6 import QtCore, QtGui, QtWidgets
from ...core.config import cfg
from ...core.voyage import HOME, interpret
from ..anim import Motion, smooth, ease_out
from ..dawn import (
    Qt,
    R,
    V,
    C,
    Path,
    AA,
    CENTER,
    SKIES,
    alpha,
    pool,
    mix,
    pen,
    ramp,
    disk,
    rounded,
    text,
    star,
    wave,
    landscape,
    ornament,
)
from ..theme import G, W, theme, PALETTES
from .base import Page
from .home import Pilot

STEPS = (
    ("你好，我是光屿", "我会停在屏幕边缘，", "把正在发生的事，轻轻告诉你。", "试试下面的操作", "点击预览"),
    ("你常用什么？", "选一个适合你的主页，", "稍后还能在工作室自由编排。", "主页布局", "单选"),
    ("选一片喜欢的天色", "从清晨到入夜，", "看看哪种颜色更适合你的桌面。", "外观主题", "点击试色"),
    ("由你决定看什么", "只打开你需要的服务。", "现在不选，也能正常使用光屿。", "可选权限", "完成后生效"),
    ("准备好了", "按下快捷键，随时呼出光寻。", "试试下方的指令，不会真的执行。", "光寻体验", "仅演示"),
)
LAYOUTS = (
    ("companion", "日常陪伴", "时钟、天气与小脸", G.HOME),
    ("work", "开发工作台", "性能曲线与待办", G.CPU),
    ("music", "沉浸音乐", "播放台优先展示", G.MUSIC),
    ("tools", "效率与学习", "常用工具放在前面", G.APPS),
)
LOOKS = (
    ("harbor", "月港", "深海青"),
    ("mist", "晨雾", "雾蓝白"),
    ("dusk", "余晖", "落日金"),
    ("tide", "深海", "极光蓝"),
)
ACCESS = (
    ("clipboard", "剪贴板", "记录复制的内容", G.CLIP),
    ("notify", "应用通知", "读取系统消息摘要", G.BELL),
    ("agents", "本地 Agent", "读取本机任务状态", G.CHAT),
    ("downloads", "下载检测", "监听下载目录变化", G.DOWN),
)
TIPS = (
    ("移近", "展开控制中心", G.POINTER),
    ("滚动", "切换收起内容", G.REFRESH),
    ("移开", "回到小岛", G.HOME),
)
COMMANDS = (
    ("15m", "倒计时 15 分钟", G.BELL),
    ("12 km", "约 7.46 英里", G.GLOBE),
    ("天气 上海", "按城市查天气", G.CLOUD),
)


def motion():
    return (
        not Motion.reduced
        and cfg.get("effects.enabled", True)
        and cfg.get("effects.level", 2) > 0
        and cfg.get("public.performance") != "minimal"
    )


def tint(key):
    palette = PALETTES.get(key, theme.pal)
    return C(palette["on"]), C(*palette["text"]), C(*palette["tint2"][:3]), palette["dark"]


class GuideButton(QtWidgets.QAbstractButton):
    def __init__(self, page, role, index=0):
        super().__init__(page)
        self.page = page
        self.role = role
        self.index = index
        self.hot = 0.0
        self.toggle_level = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hover = QtCore.QVariantAnimation(self, duration=160)
        self.hover.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self.hover.valueChanged.connect(self.set_hot)
        self.setMouseTracking(True)
        self.slide = QtCore.QVariantAnimation(self, duration=185)
        self.slide.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self.slide.valueChanged.connect(self.move_knob)

    def move_knob(self, value):
        self.toggle_level = value
        self.update()

    def sync(self, selected, animate=False):
        self.setChecked(selected)
        self.slide.stop()
        if animate and motion():
            self.slide.setStartValue(self.toggle_level)
            self.slide.setEndValue(float(selected))
            self.slide.start()
        else:
            self.move_knob(float(selected))

    def set_hot(self, value):
        self.hot = value
        self.update()

    def animate(self, to):
        self.hover.stop()
        if not motion():
            self.set_hot(to)
            return
        self.hover.setStartValue(self.hot)
        self.hover.setEndValue(to)
        self.hover.start()

    def enterEvent(self, e):
        self.animate(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.animate(0.0)
        super().leaveEvent(e)

    def hideEvent(self, e):
        self.hover.stop()
        self.slide.stop()
        self.hot = 0.0
        super().hideEvent(e)

    def mousePressEvent(self, e):
        # The island normally uses WS_EX_NOACTIVATE. Only take keyboard focus after user input.
        if e.button() == Qt.MouseButton.LeftButton and "focus" not in self.page.island.locks:
            self.page.want_focus()
        super().mousePressEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not e.isAutoRepeat():
                self.click()
        elif (
            e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down)
            and self.role == "choice"
        ):
            count = self.page.choice_count()
            jump = (
                2
                if count == 4
                and e.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down)
                and (self.page.step != 2 or self.page.width() < 480)
                else 1
            )
            if e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Up):
                jump = -jump
            self.page.cards[(self.index + jump) % count].setFocus(Qt.FocusReason.TabFocusReason)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        a = self.page
        accent, fg, bg, dark = a.colors()
        w, h = self.width(), self.height()
        j = self.index
        with QtGui.QPainter(self) as p:
            p.setRenderHint(AA)
            r = R(1.5, 1.5, w - 3, h - 3)
            if self.isDown() and motion():
                p.translate(0, 1.6)
            if self.role != "choice":
                active = self.role == "next"
                if self.role == "skip":
                    fg = C("#e6f3ff")
                    rounded(p, r, 15, C(7, 17, 39, 114 + int(72 * self.hot)), alpha(fg, 0.20))
                elif active:
                    base = mix(accent, C("white"), self.hot * 0.12)
                    rounded(
                        p,
                        r,
                        h / 2,
                        ramp(
                            r.topLeft(),
                            r.bottomRight(),
                            base,
                            mix(base, C("#82caff") if dark else C("#0c5064"), 0.37),
                        ),
                    )
                    fg = C("#08263b") if dark else C("white")
                elif self.hot:
                    rounded(p, r, 16, alpha(fg, 0.08 * self.hot))
                left = 12 if active else 0
                text(
                    p,
                    R(left, 0, w - left - (33 if active else 0), h),
                    self.text(),
                    13 if self.role != "skip" else 12,
                    fg,
                    W.DemiBold if active else W.Medium,
                    CENTER,
                )
                if active:
                    x = w - 25 + self.hot * 2
                    y = h / 2
                    wave(p, [(x - 7, y), (x + 5, y)], fg, 1.7)
                    wave(p, [(x, y - 5), (x + 5, y), (x, y + 5)], fg, 1.7)
            else:
                selected = a.selected(j)
                level = self.hot
                fill = mix(bg, accent if selected else fg, (0.145 if selected else 0.052) + 0.055 * level)
                outline = alpha(accent, 0.84) if selected else alpha(fg, 0.10 + 0.15 * level)
                clip = rounded(p, r, 15, fill, outline)
                p.save()
                p.setClipPath(clip)
                if level:
                    pool(p, V(w * 0.35, 0), w * 0.85, accent, 0.105 * level)
                if a.step == 2:
                    key, name, detail = LOOKS[j]
                    p.save()
                    p.translate(5, 5)
                    art = R(0, 0, w - 10, h - 45)
                    path = Path()
                    path.addRoundedRect(art, 11, 11)
                    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
                    landscape(p, art.width(), art.height(), key, 2, True)
                    p.restore()
                    text(p, R(13, h - 41, w - 40, 37), name, 13, fg, W.DemiBold)
                    if selected:
                        self.check(p, V(w - 21, h - 22), accent, bg)
                elif a.step in (1, 3):
                    key, name, detail, glyph = (LAYOUTS if a.step == 1 else ACCESS)[j]
                    tight = w < 222
                    size = 27 if tight else 34
                    if w >= 179:
                        rounded(p, R(12, (h - size) / 2, size, size), 11, alpha(accent, 0.11))
                        text(p, R(12, (h - size) / 2, size, size), glyph, 16, accent, icon=True, align=CENTER)
                    start = size + 21 if w >= 179 else 11
                    end = 46 if a.step == 3 else 29
                    text(
                        p,
                        R(start, h / 2 - 22, w - start - end, 23),
                        name,
                        13 if tight else 14,
                        fg,
                        W.DemiBold,
                    )
                    text(
                        p,
                        R(start, h / 2 + 1, w - start - 8, 20),
                        detail,
                        10.5 if tight else 11.5,
                        alpha(fg, 0.73),
                    )
                    if a.step == 3:
                        cy = h / 2 - 10 if tight else h / 2
                        right = w - 12
                        rounded(p, R(right - 31, cy - 9, 31, 18), 9, accent if selected else alpha(fg, 0.22))
                        disk(p, right - 22 + 13 * self.toggle_level, cy, 6.5, bg if selected else fg)
                    elif selected:
                        self.check(p, V(w - 19, h / 2 - 10 if tight else h / 2), accent, bg)
                else:
                    title, detail, glyph = (TIPS if not a.step else COMMANDS)[j]
                    self.sketch(p, w, h, j, accent, fg, bg, glyph)
                    text(p, R(5, h - 61, w - 10, 26), title, 15 if w > 122 else 13, fg, W.DemiBold, CENTER)
                    text(
                        p,
                        R(5, h - 35, w - 10, 20),
                        detail,
                        11 if w > 115 else 10,
                        alpha(fg, 0.74),
                        W.Normal,
                        CENTER,
                    )
                p.restore()
            if self.hasFocus() and self.focusReasonKeyboard():
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(pen(alpha(fg, 0.92), 1.6))
                p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 13, 13)

    def focusInEvent(self, e):
        self.keyboard = e.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        )
        super().focusInEvent(e)
        self.update()

    def focusReasonKeyboard(self):
        return getattr(self, "keyboard", False)

    @staticmethod
    def check(p, v, accent, bg):
        disk(p, v.x(), v.y(), 8, accent)
        x, y = v.x(), v.y()
        wave(p, [(x - 3.6, y), (x - 1, y + 2.7), (x + 3.8, y - 2.6)], bg, 1.6)

    def sketch(self, p, w, h, j, accent, fg, bg, glyph):
        p.save()
        p.translate(w / 2, (h - 58) / 2 + 2)
        p.scale(min(1.0, w / 115), min(1.0, w / 115))
        p.translate(0, -2 * self.hot)
        pool(p, V(0, 0), 44, accent, 0.14 + 0.08 * self.hot)
        if self.page.step == 4:
            disk(p, 0, 0, 21, alpha(accent, 0.13))
            text(p, R(-16, -16, 32, 32), glyph, 21, accent, align=CENTER, icon=True)
        elif j == 0:
            rounded(p, R(-35, -19, 70, 37), 10, alpha(accent, 0.12), alpha(accent, 0.65))
            for x in (-16, -8):
                rounded(p, R(x, -12, 4, 6), 2, accent)
            for n in range(2):
                rounded(p, R(-23, 1 + 6 * n, 28 - n * 10, 2.5), 1.25, alpha(fg, 0.57))
            p.translate(-4 * self.hot, -4 * self.hot)
            p.setBrush(fg)
            p.setPen(pen(bg, 1.4))
            p.drawPolygon(
                QtGui.QPolygonF([V(13, -2), V(32, 8), V(24, 10), V(29, 18), V(24, 21), V(19, 13), V(13, 18)])
            )
        elif j == 1:
            rounded(p, R(-12, -21, 24, 42), 12, alpha(accent, 0.1), accent)
            rounded(p, R(-2, -13 - 2 * self.hot, 4, 11), 2, accent)
            for sign in (-1, 1):
                x = 24 * sign
                y = sign * (6 + 3 * self.hot)
                wave(p, [(x - 4, y - sign * 4), (x, y), (x + 4, y - sign * 4)], alpha(accent, 0.9), 1.7)
        else:
            rounded(p, R(-34, -12, 68, 24), 12, alpha(accent, 0.12), alpha(accent, 0.65))
            for x in (-7, 7):
                rounded(p, R(x - 3, -4, 6, 8), 3, accent)
            for sign in (-1, 1):
                x = (42 - 3 * self.hot) * sign
                wave(p, [(x + 4 * sign, -4), (x, 0), (x + 4 * sign, 4)], alpha(accent, 0.8), 1.6)
        p.restore()


class Transition(QtWidgets.QWidget):
    """Use two short-lived snapshots of the guide only. The main window keeps its own reveal effect."""

    def __init__(self, page):
        super().__init__(page)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        self.anim = QtCore.QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=290)
        self.anim.valueChanged.connect(self.frame)
        self.anim.finished.connect(self.clear)
        self.k = 0.0
        self.before = self.after = self.sky = None

    def play(self, before, after, direction, sky):
        self.sky = sky
        self.before, self.after = before, after
        self.direction = direction
        self.setGeometry(self.parentWidget().rect())
        self.k = 0.0
        self.raise_()
        self.show()
        self.anim.start()

    def frame(self, v):
        self.k = v
        self.update()

    def clear(self):
        self.anim.stop()
        self.hide()
        self.before = self.after = self.sky = None

    def paintEvent(self, e):
        if self.before is None:
            return
        with QtGui.QPainter(self) as p:
            page = self.parentWidget()
            h = page.hero_height
            w = self.width()
            # Dissolve the two landscapes in place. Swap text and tiles while invisible,
            # rather than drawing translucent, offset copies of both sentences.
            clip = Path()
            clip.addRoundedRect(R(self.rect()), 18, 18)
            p.setClipPath(clip)
            _, _, bg, _ = page.colors()
            p.fillRect(self.rect(), bg)
            # Behind the fading typography keep the actual cached seascape, not a flat flash.
            if self.sky and page.backdrop:
                p.drawPixmap(0, 0, self.sky)
                p.setOpacity(smooth(self.k))
                p.drawPixmap(0, 0, page.backdrop)
                p.setOpacity(1.0)
            p.save()
            p.setClipRect(R(w * 0.56, 0, w * 0.44, h), Qt.ClipOperation.IntersectClip)
            p.drawPixmap(0, 0, self.before)
            p.setOpacity(smooth(self.k))
            p.drawPixmap(0, 0, self.after)
            p.restore()
            p.save()
            p.setClipRect(R(0, 0, w * 0.56, h), Qt.ClipOperation.IntersectClip)
            old = self.k < 0.42
            amount = smooth(self.k / 0.42) if old else 1.0 - ease_out((self.k - 0.42) / 0.58)
            offset = self.direction * (-1 if old else 1) * amount
            p.setOpacity(1 - amount)
            p.drawPixmap(0, 0, self.before if old else self.after)
            p.restore()
            p.save()
            p.setClipRect(R(0, h, w, self.height() - h - 55), Qt.ClipOperation.IntersectClip)
            p.setOpacity(1 - amount)
            p.drawPixmap(V(13 * offset, 0), self.before if old else self.after)
            p.restore()
            p.setClipRect(R(0, self.height() - 55, w, 55), Qt.ClipOperation.IntersectClip)
            p.drawPixmap(0, 0, self.before)
            p.setOpacity(smooth(self.k))
            p.drawPixmap(0, 0, self.after)


class GuidePilot(Pilot):
    """Use the real pet's expressions, not a separate animation or an emoji."""

    def paintEvent(self, event):
        if self.in_transit:
            return
        with QtGui.QPainter(self) as p:
            p.setRenderHint(AA)
            self.draw_face(p, R(self.rect()).center() - V(0, 2), self.width() / 64, self)

    def draw_face(self, p, center, scale, parent):
        p.save()
        if not theme.dark:
            pool(p, center, scale * 31, C("#e0f5ff"), 0.98)
        super().draw_face(p, center, scale, parent)
        p.restore()


class Welcome(Page):
    key, glyph, title, height = "welcome", G.SUN, "初见光屿", 438

    def __init__(self, ctx):
        super().__init__(ctx)
        self.step = 0
        self.layout_choice = None
        self.look = None
        self.access = {}
        self.tip = -1
        self.command = -1
        self._cache_key = None
        self.backdrop = None
        self.tick_time = 0.0
        self.preview = None
        self.resume_draft = False
        self.pet = GuidePilot(self)
        self.pet.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.skip = GuideButton(self, "skip")
        self.skip.setText("跳过")
        self.skip.clicked.connect(self.cancel)
        self.cards = [GuideButton(self, "choice", j) for j in range(4)]
        for j, b in enumerate(self.cards):
            b.clicked.connect(lambda checked=False, k=j: self.select(k))
        self.previous = GuideButton(self, "back")
        self.previous.setText("上一步")
        self.previous.clicked.connect(lambda: self.advance(-1))
        self.next = GuideButton(self, "next")
        self.next.clicked.connect(lambda: self.advance(1))
        self.transition = Transition(self)
        self.clock = QtCore.QTimer(self, interval=33, timeout=self.animate)
        self.clock.setTimerType(Qt.TimerType.PreciseTimer)
        self._sweep = QtCore.QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=330)
        self._sweep.valueChanged.connect(lambda _: self.update())
        self._sweep.finished.connect(self.end_sweep)
        self._old = None
        self.load_draft()
        self.refresh()

    def load_draft(self):
        self.layout_choice = cfg.get("hub.layout", "companion")
        self.look = cfg.get("island.theme", "auto")
        self.initial_layout = self.layout_choice
        self.initial_look = self.look
        self.access = {key: bool(cfg.get("access." + key)) for key, *_ in ACCESS}
        self.initial_access = self.access.copy()
        self.tip = self.command = -1
        self.preview = None

    def colors(self):
        return tint(self.look)

    def choice_count(self):
        return 3 if self.step in (0, 4) else 4

    def selected(self, j):
        if self.step == 0:
            return j == self.tip
        if self.step == 1:
            return LAYOUTS[j][0] == self.layout_choice
        if self.step == 2:
            return LOOKS[j][0] == self.look
        if self.step == 3:
            return self.access[ACCESS[j][0]]
        return self.command == j

    def adapt_width(self, width):
        self.height = 484 if width < 480 else 438

    def resizeEvent(self, e):
        self.transition.clear()
        self.end_sweep()
        self.arrange()
        super().resizeEvent(e)

    def arrange(self):
        w = self.width()
        h = self.height
        small = w < 480
        self.hero_height = 198 if small else 182
        self.skip.setGeometry(w - 68, 10, 56, 29)
        count = self.choice_count()
        cols = 3 if count == 3 else 2 if self.step != 2 or small else 4
        top = self.hero_height + 38
        gap = 8
        pad = 5
        rows = count // cols
        size = (w - 2 * pad - gap * (cols - 1)) / cols
        rh = (h - 61 - top - gap * (rows - 1)) / rows
        for j, b in enumerate(self.cards):
            if j >= count:
                continue
            y, x = divmod(j, cols)
            b.setGeometry(round(pad + x * (size + gap)), round(top + y * (rh + gap)), round(size), round(rh))
        self.previous.setGeometry(4, h - 46, 72, 40)
        self.next.setGeometry(w - (117 if small else 136), h - 48, 113 if small else 132, 42)
        self.locate_pet()

    def locate_pet(self):
        w = self.width()
        s = min(1.0, max(0.56, w / 570.0))
        size = round(96 * s)
        x = round(w * (0.76 if w >= 480 else 0.79))
        y = round(self.hero_height * (0.536 if w >= 480 else 0.48) + math.sin(self.tick_time * 1.85) * 2.7)
        self.eye = V(x, y)
        self.factor = s
        self.pet.setFixedSize(size, round(64 * s))
        self.pet.move(x - size // 2, y - self.pet.height() // 2 + 2)

    def refresh(self):
        self._cache_key = None
        self._old = None
        self._sweep.stop()
        self.setAccessibleName(f"光屿引导，第 {self.step + 1} 步，共 5 步。{STEPS[self.step][0]}")
        self.next.setText(("开始设置", "下一步", "下一步", "下一步", "进入光屿")[self.step])
        self.next.setAccessibleName(self.next.text())
        self.previous.setVisible(self.step > 0)
        self.skip.setText("不保存" if self.step == 4 else "跳过")
        self.skip.setAccessibleName("跳过引导，不保存更改")
        for j, b in enumerate(self.cards):
            b.setVisible(j < self.choice_count())
            if j >= self.choice_count():
                continue
            data = (TIPS, LAYOUTS, LOOKS, ACCESS, COMMANDS)[self.step][j]
            name = data[0] if self.step in (0, 4) else data[1]
            b.setAccessibleName(name)
            b.setText(name)
            b.setAccessibleDescription(data[1 if self.step in (0, 4) else 2])
            b.setCheckable(True)
            b.sync(self.selected(j))
        self.arrange()
        self.update()

    def on_show(self):
        super().on_show()
        self.island.locks.add("welcome")
        self.pet.face = self.island.compact.pet
        if not self.resume_draft:
            self.load_draft()
            self.step = 0
        self.resume_draft = False
        self.refresh()
        if motion():
            self.clock.start()
        self.next.setFocus(Qt.FocusReason.OtherFocusReason)

    def on_hide(self):
        self.clock.stop()
        self.pet.timer.stop()
        self.transition.clear()
        self.end_sweep()
        self.island.release_focus()
        self.island.locks.discard("welcome")
        super().on_hide()

    def hideEvent(self, e):
        self.clock.stop()
        self.transition.clear()
        self.end_sweep()
        self._cache_key = self.backdrop = None
        super().hideEvent(e)

    def showEvent(self, e):
        if self.active and motion():
            self.clock.start()
        super().showEvent(e)

    def animate(self):
        if not motion() or not self.active or not self.isVisible():
            self.clock.stop()
            return
        if self.transition.isVisible():
            return
        interval = 66 if self.island.compact.fx.saving() else 33
        if self.clock.interval() != interval:
            self.clock.setInterval(interval)
        self.tick_time += interval / 1000
        self.locate_pet()
        self.pet.update()
        self.update(0, 0, self.width(), self.hero_height)

    def end_sweep(self):
        self._sweep.stop()
        self._old = None
        self.update()

    def select(self, j):
        if not self.active or not 0 <= j < self.choice_count():
            return
        self.transition.clear()
        if self.step == 0:
            self.tip = j
            self.preview_at = self.tick_time
        if self.step == 1:
            self.layout_choice = LAYOUTS[j][0]
        if self.step == 2:
            self.end_sweep()
            if motion() and self.look != LOOKS[j][0]:
                self._old = self.backdrop
                self._sweep.start()
            self.look = LOOKS[j][0]
            self._cache_key = None
        if self.step == 3:
            key = ACCESS[j][0]
            self.access[key] = not self.access[key]
        if self.step == 4:
            self.command = j
            # Parse exactly as Finder does. Never dispatch a command from the guide.
            self.preview = interpret(COMMANDS[j][0])
        for k, b in enumerate(self.cards[: self.choice_count()]):
            b.sync(self.selected(k), self.step == 3 and j == k)
        if motion():
            self.pet.face.react("done" if self.step in (2, 3) else "need")
        self.update()
        self.next.update()
        self.previous.update()

    def advance(self, delta):
        if not self.active:
            return
        if self.step == 4 and delta > 0:
            self.complete()
            return
        if not 0 <= self.step + delta < 5:
            return
        self.transition.clear()
        animate = motion() and self.isVisible() and not self.island.is_animating()
        before = self.grab() if animate else None
        sky = self.backdrop
        self.step += delta
        self.refresh()
        if motion():
            self.pet.face.react("done" if self.step == 4 else "need")
        if animate:
            self.transition.play(before, self.grab(), delta, sky)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.cancel()
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not e.isAutoRepeat():
                self.advance(1)
            return
        if e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            if not e.isAutoRepeat():
                self.advance(-1 if e.key() == Qt.Key.Key_Left else 1)
            return
        super().keyPressEvent(e)

    def cancel(self):
        if self.active:
            self.go_home()

    def go_home(self):
        self.island.show_page("home")
        # Let the new layout settle even if the last click was near the edge.
        self.island.locks.add("click")
        self.island._click_hold.start()

    def complete(self):
        if not self.active or self.step != 4:
            return
        if self.layout_choice != self.initial_layout:
            key = self.layout_choice
            cfg.set("hub.layout", key, False)
            cfg.set("hub.order", list(HOME[key]), False)
            cfg.set("hub.hidden", ["pulse", "today"] if key == "music" else [], False)
            cfg.set("hub.large", ["player"] if key == "music" else [], False)
            studio = self.ctx.pages["studio"]
            studio.preset.setCurrentIndex(studio.preset.findData(key))
        if self.look != self.initial_look:
            cfg.set("island.theme", self.look, False)
        for key, on in self.access.items():
            if self.initial_access[key] != on:
                cfg.set("access." + key, on, False)
                if key == "agents" and on:
                    cfg.set("agents.enabled", True, False)
        if (
            self.layout_choice != self.initial_layout
            or self.look != self.initial_look
            or self.access != self.initial_access
        ):
            cfg.save()
        if self.look != self.initial_look:
            theme.set_mode(self.look)
        if self.access != self.initial_access:
            self.ctx.refresh_modules()
        if self.layout_choice != self.initial_layout:
            self.ctx.pages["home"].reflow()
        if motion():
            self.pet.face.react("done")
        self.go_home()

    def demo_gesture(self, p, ice, t):
        # Preview the gesture inside the illustration; the real panel stays readable.
        progress = smooth((t - self.preview_at) / 0.43) if motion() else 1.0
        if self.tip == 1:
            p.save()
            p.translate(0, 26 + 10 * progress)
            rounded(p, R(-35, -10, 70, 20), 10, C("#11243a"), alpha(ice, 0.7))
            x = (-13, 0, 13)[min(2, int(progress * 3))]
            for n in (-13, 0, 13):
                disk(p, n, 0, 3 if x == n else 2, ice if x == n else alpha(ice, 0.34))
            p.restore()
            return
        amount = progress if self.tip == 0 else 1 - progress
        if amount > 0:
            p.save()
            p.setOpacity(amount)
            p.translate(0, 20 + 16 * amount)
            rounded(p, R(-48, -9, 96, 25), 10, C("#10263e"), alpha(ice, 0.75))
            for n in range(3):
                rounded(p, R(-39 + n * 28, -3, 22, 13), 4, alpha(ice, 0.68 - 0.18 * n))
            p.restore()
        p.save()
        p.translate(54 - 25 * amount, 40 - 35 * amount)
        p.setBrush(C("white"))
        p.setPen(pen(C("#10243e"), 1.3))
        p.drawPolygon(
            QtGui.QPolygonF([V(0, 0), V(2, 18), V(6, 13), V(11, 20), V(15, 17), V(10, 10), V(17, 10)])
        )
        p.restore()

    def paintEvent(self, event):
        w = self.width()
        h = self.height
        hh = self.hero_height
        small = w < 480
        accent, fg, bg, dark = self.colors()
        stage = self.step
        sky = ("harbor", "tide", self.look if self.look in SKIES else "harbor", "iris", "dawn")[stage]
        if stage == 4 and self.look in ("dusk", "mist"):
            sky = self.look
        ice = C(SKIES[sky][-1])
        t = self.tick_time if motion() else 0.0
        with QtGui.QPainter(self) as p:
            p.setRenderHint(AA)
            palette = PALETTES.get(self.look, theme.pal)
            rounded(p, R(0, 0, w, h), 18, ramp(V(0, 0), V(0, h), C(*palette["tint"][:3]), bg))
            if event.rect().top() <= hh:
                clip = Path()
                clip.addRoundedRect(R(0, 0, w, hh), 19, 19)
                cache_key = (w, hh, sky, stage, self.devicePixelRatioF())
                if self._cache_key != cache_key:
                    dpr = self.devicePixelRatioF()
                    pm = QtGui.QPixmap(round(w * dpr), round(hh * dpr))
                    pm.setDevicePixelRatio(dpr)
                    pm.fill(Qt.GlobalColor.transparent)
                    with QtGui.QPainter(pm) as brush:
                        brush.setRenderHint(AA)
                        brush.setClipPath(clip)
                        landscape(brush, w, hh, sky, stage)
                    self.backdrop = pm
                    self._cache_key = cache_key
                p.drawPixmap(0, 0, self.backdrop)
                if self._old:
                    p.save()
                    p.setOpacity(1 - smooth(float(self._sweep.currentValue())))
                    p.drawPixmap(0, 0, self._old)
                    p.restore()
                p.save()
                p.setClipPath(clip)
                if stage == 0:
                    flame = V(w - 31, hh * 0.735 + 12 - 55 * 0.82)
                    beam = Path(flame)
                    dy = math.sin(t * 0.84) * 18
                    beam.lineTo(w - 241, flame.y() - 40 + dy)
                    beam.lineTo(w - 239, flame.y() + 7 + dy)
                    beam.closeSubpath()
                    p.fillPath(
                        beam,
                        ramp(flame, V(w - 240, flame.y()), alpha(C("#ffecbe"), 0.48), alpha(C("#ffecbe"), 0)),
                    )
                for k in range(9):
                    x = w * (0.49 + 0.49 * ((0.618 * k + 0.28) % 1))
                    y = hh * (0.10 + 0.57 * ((k * 0.362 + 0.14) % 1))
                    star(p, x, y, 1.8 + 1.4 * math.sin(t * 1.7 + k), alpha(C("#ddfaff"), 0.84))
                for j in range(5):
                    y = hh * (0.78 + 0.042 * j)
                    dy = math.sin(t * 0.95 + j * 0.51) * 4
                    sea = Path(V(w * 0.34, y))
                    sea.cubicTo(w * 0.55, y - dy, w * 0.8, y + dy * 1.8, w, y)
                    p.strokePath(sea, pen(alpha(ice, 0.13 + 0.06 * math.cos(t + j)), 0.8))
                p.save()
                p.translate(self.eye)
                p.scale(self.factor, self.factor)
                if stage == 1:
                    chosen = next((j for j in range(4) if self.selected(j)), 0)
                else:
                    chosen = 0
                if self.pet.in_transit and self.island.presence.handoff:
                    p.setOpacity(smooth((self.island.content_a.x - 0.58) / 0.39))
                ornament(p, stage, V(), t, ice, chosen)
                if stage == 0 and self.tip >= 0:
                    self.demo_gesture(p, ice, t)
                if not theme.dark:
                    rounded(p, R(-49, -25, 98, 50), 25, C("#e2f6ff"))
                p.restore()
                p.restore()
                pad = 15 if small else 24
                # Brand mark: a small wave with the two points of the desktop companion.
                logo = Path(V(pad, 28))
                logo.cubicTo(pad + 7, 11, pad + 13, 37, pad + 22, 20)
                p.strokePath(logo, pen(ice, 3.2))
                disk(p, pad + 22, 15, 1.65, C("white"))
                text(p, R(pad + 31, 9, 108, 27), "LumaIsle", 14, C("#edf8ff"), W.DemiBold)
                title, one, two, caption, hint = STEPS[stage]
                tw = w * (0.60 if small else 0.56) - pad
                title_px = min(27 if not small else 21, max(16, tw / max(6, len(title))))
                text(p, R(pad, 63, tw, 41), title, title_px, C("#f4fbff"), W.Bold)
                if stage == 0 and self.tip >= 0:
                    one, two = [
                        ("把鼠标移近屏幕边缘，", "就能展开主页。"),
                        ("在收起的岛上滚动滚轮，", "切换时钟、音乐和性能。"),
                        ("移开鼠标，光屿会收起。", "常驻模式下则保持展开。"),
                    ][self.tip]
                if stage == 4:
                    shortcut = self.island.effective_hotkeys.get("find", cfg.get("hotkeys.find"))
                    one = (shortcut.replace("+", " + ") + "  ·  光寻") if shortcut else "导航栏  /  光寻"
                    two = "点选指令，预览搜索结果。"
                    if self.preview:
                        kind, value, label = self.preview
                        if kind == "timer":
                            two = "倒计时    %02d : %02d" % divmod(value, 60)
                        elif kind == "copy":
                            two = f"12 km  =  {value}"
                        else:
                            two = label + "  ·  查找城市"
                if stage == 2:
                    one = next(
                        (n + "  /  " + s for key, n, s in LOOKS if key == self.look), "当前外观 · 保持不变"
                    )
                    two = "完成后才会应用新主题。"
                if stage == 3:
                    two = (
                        "服务已暂停，可在模块中心恢复。"
                        if cfg.get("public.pause")
                        else "可随时在模块中心更改。"
                    )
                for j, label in enumerate((one, two)):
                    text(
                        p,
                        R(pad, 105 + j * 22, tw + 6, 22),
                        label,
                        12 if small else 13.5,
                        ice if stage in (2, 4) and j == 0 else C("#d6e8fb"),
                        W.Medium,
                    )
                if stage == 3:
                    hint = f"已选 {sum(self.access.values())} 项"
                if stage == 1:
                    hint = next((n for k, n, *_ in LAYOUTS if k == self.layout_choice), hint)
                text(p, R(10, hh + 4, w - 20, 31), caption, 13, fg, W.DemiBold)
                text(
                    p,
                    R(8, hh + 4, w - 19, 31),
                    hint,
                    11,
                    alpha(fg, 0.75),
                    align=Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                )
            # Small page indicator remains in the footer for the whole journey.
            center = (self.previous.geometry().right() + self.next.x()) / 2 if small else w / 2
            cx = center - 28 + (3 if self.step == 0 else -3 if self.step == 4 else 0)
            cy = h - 28
            for j in range(5):
                if j == self.step:
                    rounded(p, R(cx - 10, cy - 2.6, 20, 5.2), 3, accent)
                else:
                    disk(p, cx, cy, 2.5, alpha(accent, 0.82) if j < self.step else alpha(fg, 0.29))
                cx += 17 if j in (self.step - 1, self.step) else 11
