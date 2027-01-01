# -*- coding: utf-8 -*-
"""灵动岛主窗口。

几何有三种模式：
- anchored：吸附在某条屏幕边上，贴边一侧与屏幕边缘通过两侧"表面张力"内凹圆角相连；
- drag：位移超过阈值后跟随鼠标（弹簧跟随产生拖拽惯性），本体按速度变成泪滴形；
         离开原边缘时液桥被拉长、变细，超过阈值后断开，边缘残留的小水滴缩回；
         靠近任意边缘时会重新"伸出"液桥；
- snap：松手后吸附到最近的边，垂直方向欠阻尼弹簧带回弹，冲过边缘时转化为挤压形变。

窗口本身是固定大小的透明分层窗口，跟着本体移动；透明区域不接收鼠标。
毛玻璃 = 截取身后画面（本窗口已排除在截图之外）-> 缩小模糊 -> 纹理画刷填充形状。
"""
from __future__ import annotations

import ctypes
import math
import time
from ctypes import wintypes
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from ..core.config import cfg
from .anim import Motion, Spring, WheelSteps, clamp, ease_out, lerp, smooth
from .compact import CompactView
from . import deck
from .cues import CuePlayer, cue_path
from .glass import Backdrop, exclude_from_capture
from .hotkeys import parse_hotkey
from .nav import NavBar
from .workfeed import WorkFeed
from .orbit import Orbit, Badge
from .signal_material import veil
from .reading import ReadingClock, agent_copy, duration_for
from .signal_flow import enabled as signal_enabled, protected
from .shape import body_path, body_points, deform, drip_path, edge_corners, neck_path, poly_path
from .theme import G, UI, theme

Qt = QtCore.Qt
user32 = ctypes.WinDLL("user32")

WIN_W, WIN_H = 900, 680          # 窗口（逻辑像素），需容纳展开尺寸 + 液桥 + 阴影
EXP_W = 640
PAD = UI.INSET
NAV_H = 36
FILLET = 13.0                    # 贴边两侧内凹圆角
BREAK = 64.0                     # 液桥拉断距离
JOIN = 30.0                      # 靠近到这个距离时液桥伸出
EDGE_MARGIN = 6
STRIP_LENGTH, STRIP_DEPTH = 96.0, 4.0
PRIVACY_FLASH_FADE = 0.65          # 隐私警示边框消失时的渐隐时长（秒）


def _ensure_privacy_chime() -> str:
    """兼容旧入口；随应用提供的资源不再在 UI 线程临时合成。"""
    return str(cue_path('privacy'))


GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TRANSPARENT = 0x00000020
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_NOOWNERZORDER = 0x0200
WM_HOTKEY = 0x0312
HSHELL_FLASH = 0x8006
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowPos.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.restype = wintypes.HWND
user32.RegisterWindowMessageW.restype = wintypes.UINT


class _RightClickHook:
    """穿透模式下窗口对鼠标完全透明；用低级鼠标钩子只截获落在灵动岛上的右键。
    只在穿透模式开启时安装，回调对非右键消息立即放行。"""
    WM_RBUTTONDOWN, WM_RBUTTONUP = 0x0204, 0x0205

    def __init__(self, island):
        self.island = island
        self.handle = None
        self._proc = None

    def install(self):
        if self.handle:
            return
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)

        class MSLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        u.SetWindowsHookExW.restype = ctypes.c_void_p
        u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        u.CallNextHookEx.restype = LRESULT
        u.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        k.GetModuleHandleW.restype = wintypes.HMODULE
        self._u = u
        isl = self.island

        def proc(code, wparam, lparam):
            if code == 0 and wparam == 0x020A:        # WM_MOUSEWHEEL
                info = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                dpr = isl.scr.devicePixelRatio()
                sg = isl.scr.geometry()
                lx = sg.x() + (info.pt.x - sg.x()) / dpr
                ly = sg.y() + (info.pt.y - sg.y()) / dpr
                if isl.isVisible() and not isl.expanded and isl._inside(QtCore.QPoint(round(lx), round(ly))):
                    delta = ctypes.c_short((info.mouseData >> 16) & 0xFFFF).value
                    QtCore.QTimer.singleShot(0, lambda d=delta: isl._wheel_delta(d))
                    return 1
            if code == 0 and wparam in (self.WM_RBUTTONDOWN, self.WM_RBUTTONUP):
                info = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                # 钩子坐标是物理像素，换算成 Qt 逻辑坐标
                dpr = isl.scr.devicePixelRatio()
                sg = isl.scr.geometry()
                lx = sg.x() + (info.pt.x - sg.x()) / dpr
                ly = sg.y() + (info.pt.y - sg.y()) / dpr
                if isl.isVisible() and isl._inside(QtCore.QPoint(round(lx), round(ly))):
                    if wparam == self.WM_RBUTTONUP:
                        pos = QtCore.QPoint(round(lx), round(ly))
                        QtCore.QTimer.singleShot(0, lambda: isl.menu_requested.emit(pos))
                    return 1          # 吞掉右键，不传给下面的窗口
            return u.CallNextHookEx(self.handle, code, wparam, lparam)

        self._proc = HOOKPROC(proc)
        self.handle = u.SetWindowsHookExW(14, self._proc, k.GetModuleHandleW(None), 0)

    def remove(self):
        if self.handle:
            self._u.UnhookWindowsHookEx(self.handle)
        self.handle = None
        self._proc = None


def _edge_anchor(edge, rect):
    """返回与贴边位置一致的缩放原点，不依赖桌面的物理像素。"""
    center = rect.center()
    if edge in ("top", "bottom"):
        center.setY(rect.top() if edge == "top" else rect.bottom())
    else:
        center.setX(rect.left() if edge == "left" else rect.right())
    return center


class _RevealEffect(QtWidgets.QGraphicsEffect):
    """同一层完成外壳裁切与内容转场，避免嵌套效果或每帧修改 QWidget 布局。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.clip = QtGui.QPainterPath()
        self.body = QtCore.QRectF()
        self.page_rect = QtCore.QRectF()
        self.openness = 0.0
        self.page_t = 1.0
        self.edge = "top"
        self.pilot = None
        self.lyric_focus = None
        self.shared = None
        self.artwork = None
        self.origin = QtCore.QPointF()

    def carry_album(self, widget):
        if self.artwork is widget:return
        if self.artwork is not None:
            self.artwork.in_transit=False
            self.artwork.update()
        self.artwork=widget
        if widget is not None:
            widget.in_transit=True
            widget.update()

    def transfer(self, pilot):
        if self.pilot is pilot:
            return
        if self.pilot is not None:
            self.pilot.in_transit = False
            self.pilot.update()
        self.pilot = pilot
        if pilot is not None:
            pilot.in_transit = True
            pilot.update()

    def draw(self, painter):
        if self.openness <= 0 or self.clip.isEmpty():
            return
        # Qt 管理的实时源，坐标、裁切与锚点均使用逻辑像素，兼容不同 DPR。
        pm = self.sourcePixmap(Qt.CoordinateSystem.LogicalCoordinates)
        if pm is None or pm.isNull():
            return
        source = QtCore.QRectF(QtCore.QPointF(), pm.deviceIndependentSize())
        painter.save()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        painter.setClipPath(self.clip, Qt.ClipOperation.IntersectClip)
        scale = 1.0
        if self.shared is not None and self.artwork is None and self.openness < 1.:
            focus, ratio, offset = self.shared
            t = smooth(self.openness)
            anchor = _edge_anchor(self.edge, self.body)+offset
            painter.translate(anchor*(1-t)+focus*t)
            scale = lerp(max(ratio,.68),1.,t)
            painter.scale(scale,scale)
            painter.translate(-focus)
            painter.setOpacity(painter.opacity()*smooth(self.openness/.16))
        elif self.lyric_focus is not None and self.openness < 1.:
            # 以正在唱的这一行为锚点揭开上下文，不从导航条开始逐行裁出歌词。
            focus, ratio, dx = self.lyric_focus
            t = smooth(self.openness)
            center = self.body.center()-QtCore.QPointF(dx, 0)
            painter.translate(center*(1-t)+focus*t)
            scale = lerp(ratio, 1., t)
            painter.scale(scale, scale)
            painter.translate(-focus)
            painter.setOpacity(painter.opacity()*smooth(self.openness/.13))
        elif self.openness < 1.0:
            # 四边分别对齐。内容和胶囊交接时保持完整比例，不从页面中央截一段字。
            # 宽度决定内容的尺度，竖直方向由岛身揭开；窄胶囊不会把整页压扁成一个点。
            scale = min(1.0, max(0.01, self.body.width() / source.width()))
            if self.edge != "top":
                # 底边和侧边的首页头图离锚点较远，先完整缩进岛身，避免眼睛跨过控件。
                scale = min(scale, self.body.height() / source.height())
            painter.translate(_edge_anchor(self.edge, self.body))
            painter.scale(scale, scale)
            painter.translate(-_edge_anchor(self.edge, source))
            painter.setOpacity(painter.opacity() * ease_out(self.openness / 0.46))
        r = self.page_rect
        if self.page_t >= 1.0:
            painter.drawPixmap(0, 0, pm)
        else:
            # 导航与页面共用实时源，但导航不随页面重复缩放、淡入。
            painter.save()
            if self.edge == "bottom":
                nav = source.adjusted(0, r.bottom(), 0, 0)
            else:
                nav = source.adjusted(0, 0, 0, r.top() - source.height())
            painter.setClipRect(nav, Qt.ClipOperation.IntersectClip)
            painter.drawPixmap(0, 0, pm)
            painter.restore()
            painter.setClipRect(r, Qt.ClipOperation.IntersectClip)
            remaining = 1.0 - ease_out(self.page_t)
            pivot = _edge_anchor(self.edge, r)
            offset = r.center() - pivot
            distance = max(1.0, math.hypot(offset.x(), offset.y()))
            painter.translate(pivot + offset * (4.0 * remaining / distance))
            painter.scale(1.0 - 0.024 * remaining, 1.0 - 0.024 * remaining)
            painter.translate(-pivot)
            painter.setOpacity(painter.opacity() * (1.0 - 0.24 * remaining))
            painter.drawPixmap(0, 0, pm)
        painter.restore()
        if self.artwork is not None and self.shared:
            from .atmosphere import music_art
            widget=self.artwork
            focus,ratio,offset=self.shared
            t=smooth(self.openness)
            origin=_edge_anchor(self.edge,self.body)+offset
            size=lerp(34.,min(154.,widget.width()*.34),t)
            pos=origin*(1-t)+focus*t
            target=QtCore.QRectF(0,0,size,size)
            target.moveCenter(pos)
            painter.save()
            painter.setClipPath(self.clip,Qt.ClipOperation.IntersectClip)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            music_art(painter,target,widget.ctx.island.compact,widget.phase,cfg.get('hub.player'))
            painter.restore()
        if self.pilot is not None:
            # 小脸是独立的实时矢量前景：沿岛身锚点衔接，不与首页重复绘制。
            pilot = self.pilot
            end = pilot.mapTo(self.parent(), QtCore.QRectF(pilot.rect()).center()) - QtCore.QPointF(0, 2)
            anchor = _edge_anchor(self.edge, self.body)
            offset = end - _edge_anchor(self.edge, source)
            if self.edge == "top":
                pos = anchor + self.origin * (1-self.openness) + offset * self.openness
            else:
                # 从胶囊中心接到已缩放的头图坐标，不能把起始偏移再叠加到目标上。
                blend = smooth(self.openness / .28)
                pos = anchor + self.origin * (1-blend) + offset * (scale*blend)
            painter.save()
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            painter.setClipPath(self.clip, Qt.ClipOperation.IntersectClip)
            pilot.draw_face(painter, pos, lerp(1., pilot.width()/64, self.openness), self.parent())
            painter.restore()


NOTICE_PRIORITY = {"privacy_notice": 3, "agent_notice": 2, "mail_notice": 1, "proxy_notice": 1}


class _PageViewport(QtWidgets.QScrollArea):
    """固定导航区，正文按页分配空间。无法重排的宽图表保留可滚动的原生画布。"""

    def __init__(self, stack, parent):
        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWidget(stack)
        stack.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.setObjectName("pageViewport")
        self.setStyleSheet("#pageViewport {background:transparent;border:none}")
        self._style()
        theme.changed.connect(self._style)

    def _style(self):
        thumb = theme.qss_color(theme.text(0.32))
        for bar in (self.horizontalScrollBar(), self.verticalScrollBar()):
            bar.setStyleSheet("QScrollBar{background:transparent} QScrollBar:vertical{width:8px}"
                              "QScrollBar:horizontal{height:8px}"
                              f"QScrollBar::handle{{background:{thumb};border-radius:4px;min-width:24px;min-height:24px}}"
                              "QScrollBar::add-line,QScrollBar::sub-line{width:0;height:0}"
                              "QScrollBar::add-page,QScrollBar::sub-page{background:transparent}")

    def fit_page(self):
        stack = self.widget()
        pg = stack.currentWidget()
        if pg is None:
            return
        area = self.maximumViewportSize()
        min_w = max(getattr(pg, "canvas_width", 0), pg.minimumSizeHint().width())
        # 内含独立滚动列表的页面优先把空间交给列表，避免双层滚动。
        min_h = {'settings':190,'studio':238,'health':265,'today':308,'find':216,'sys':342}.get(pg.key, pg.preferred_height())
        hbar, vbar = self.horizontalScrollBar(), self.verticalScrollBar()
        width, height = area.width(), area.height()
        for _ in range(2):
            width = area.width() - (vbar.sizeHint().width() if min_h > height else 0)
            height = area.height() - (hbar.sizeHint().height() if min_w > width else 0)
        stack.setFixedSize(max(width, min_w), max(height, min_h))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_page()


class Island(QtWidgets.QWidget):
    power_changed = QtCore.Signal(str,int)
    meter_changed = QtCore.Signal(str,float,object)
    signal_action = QtCore.Signal(str,object)
    expanded_changed = QtCore.Signal(bool)
    quiet_changed = QtCore.Signal(bool)
    hotkey = QtCore.Signal(str)
    flash = QtCore.Signal(int)
    wheel_compact = QtCore.Signal(int)
    menu_requested = QtCore.Signal(QtCore.QPoint)
    lock_changed = QtCore.Signal(bool)
    passthrough_changed = QtCore.Signal(bool)
    pin_changed = QtCore.Signal(bool)
    mode_changed = QtCore.Signal(str)

    play_pause_requested = QtCore.Signal()      # 收起态音乐视图的播放 / 暂停键

    def __init__(self, pages: list, peak_fn=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setWindowTitle("LumaIsle")
        _icon_file = Path(__file__).resolve().parents[2] / "assets" / "brand" / "lumaisle.ico"
        if _icon_file.exists():
            self.setWindowIcon(QtGui.QIcon(str(_icon_file)))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.resize(WIN_W, WIN_H)
        self.peak_fn = peak_fn or (lambda: 0.0)

        self.backdrop = Backdrop()
        self.compact = CompactView()
        from ..services.power_events import PowerEvents
        self.power_events = PowerEvents()
        self.orbit = Orbit()
        self.compact.inline = self.orbit.inline
        self.work = WorkFeed(self)
        self.work.changed.connect(self._sync_work)
        self._quiet = QtCore.QTimer(self, singleShot=True, interval=30*60*1000)
        self._focus_start = None
        self._later = {}
        self._pressed_badge = None
        self._signal_keyboard = False
        self._action_ticket = 0
        self._quiet.setTimerType(Qt.TimerType.CoarseTimer)
        self._quiet.timeout.connect(lambda: self.set_quiet(False))
        from ..core.voyage import Metrics
        self.metrics = Metrics()
        self.scene_silent = self.soft_sound = False
        self.recent = []
        self.cues = CuePlayer()
        self._reaction_until = 0.0
        self.pages = pages
        self.page_by_key = {pg.key: pg for pg in pages}

        # ---- 几何状态 ----
        self.edge: str = cfg.get("island.edge", "top")
        if self.edge not in ("top", "bottom", "left", "right"):
            self.edge = "top"
        self.shape: str = str(cfg.get("island.shape", "notch") or "notch")
        if self.shape not in ("notch", "capsule", "indicator"):
            self.shape = "notch"
        self.pos_frac: float = float(cfg.get("island.pos", 0.5))
        self.scr: QtGui.QScreen = self._pick_screen()
        self.mode = "anchored"
        self.expanded = False
        cw, ch = self.target_size()
        self.sw = Spring(cw, 300, 0.62, 0.2)
        self.sh = Spring(ch, 300, 0.62, 0.2)
        self.fx = Spring(0, *Motion.TRACK, eps=0.2)
        self.fy = Spring(0, *Motion.TRACK, eps=0.2)
        self.along = Spring(0, 260, 0.72, 0.2)
        self.gap = Spring(0, 320, 0.40, 0.2)
        self.neck_edge: str | None = self.edge
        self.neck_s = Spring(1, 520, 1.0, 0.01)
        self.drips: list[dict] = []
        self.content_a = Spring(0, *Motion.OPEN, eps=0.003)
        self._wheel = WheelSteps()
        self.drag_off = QtCore.QPointF()
        self.locks: set[str] = set()
        self._t0 = time.perf_counter()
        self._privacy_flash_on = False
        self._privacy_flash_has = False
        self._privacy_flash_t = 0.0
        self._privacy_flash_col = QtGui.QColor(255, 159, 10)
        self._last = self._t0
        self._last_cap = 0.0
        self._win_origin = QtCore.QPoint(0, 0)
        self.path = QtGui.QPainterPath()
        self.body = QtCore.QRectF()
        self._hover_since = None
        self._out_since = None
        self._press: QtCore.QPointF | None = None
        self._pressed_link = None
        self._pressed_inline = False
        self._fs_hidden = False
        self._await_leave = False
        self._finder_return = 'home'
        self._prev_fg = None
        self._registered_hotkeys: dict[int, str] = {}
        self.effective_hotkeys: dict[str, str] = {}
        self._hotkeys_attempted = False
        self._rhook = _RightClickHook(self)
        self._reveal_effect: _RevealEffect | None = None
        self._page_effect_target: QtWidgets.QWidget | None = None
        self._floor_t: dict = {}
        self.poke = Spring(0, 380, 0.55, 0.004)
        self._poke_pt = QtCore.QPointF()
        self._poke_sm = QtCore.QPointF()          # 平滑后的按压位置（凹陷跟着鼠标滑动）
        self._floor_on: dict = {}
        self._bd_shown = None
        self._bd_prev = None
        self._bd_fade_t0 = 0.0
        self._shell_msg = 0
        self._dirty = QtCore.QRect()

        # ---- 展开内容 ----
        self.content = QtWidgets.QWidget(self)
        # 整个提醒序列共享一个退出计时器、一次进入前的快照。后继提醒不能继承旧到期事件。
        self._notice_timer = QtCore.QTimer(self, singleShot=True)
        self._notice_timer.timeout.connect(self._expire_notice)
        self._notice_clock = ReadingClock()
        self._notice_key = None
        self._notice_return = None
        self._notice_queue = {}
        self._show_timer = QtCore.QTimer(self, singleShot=True)
        self._show_timer.timeout.connect(self._activate_page)
        self.nav = NavBar([(pg.key, pg.glyph, pg.title) for pg in pages
                           if pg.key not in NOTICE_PRIORITY], self.content, NAV_H)
        self._return_to = None
        self._return_stack = []
        self.back_button = self.nav.add_right_button(G.BACK, "返回上一页 · Alt+左", self.go_back)
        self.back_button.hide()
        self.stack = QtWidgets.QStackedWidget(self.content)
        for pg in pages:
            self.stack.addWidget(pg)
            pg.island = self
        self.stack.layout().setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        self.page_view = _PageViewport(self.stack, self.content)
        self._page_t = 1.0
        lay = QtWidgets.QVBoxLayout(self.content)
        lay.setSpacing(UI.GAP)
        self._content_lay = lay
        self._nav_bottom = None
        self._place_nav()
        self.nav.changed.connect(self.show_page)
        self.nav.reselected.connect(self._reselect_page)
        self.nav.drag_requested.connect(self.begin_drag)
        self.content.hide()
        default = cfg.get("island.last_tab") or cfg.get("island.default_tab", "home")
        if default=='welcome':default='home'
        self._page_key = default if default in self.nav.keys() and default!='find' else self.nav.keys()[0]
        self.nav.set_current(self._page_key)
        self.stack.setCurrentWidget(self.page_by_key[self._page_key])

        # ---- 计时器 ----
        self.timer = QtCore.QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(Motion.FRAME_MS)
        self.timer.timeout.connect(self._tick)
        self.poll = QtCore.QTimer(self, interval=25, timeout=self._poll_hover)
        # Windows 的 topmost 是“同层内后置顶者胜出”；会议/浏览器等其它置顶窗口会盖住我们。
        # 低频看门狗只把本窗口重新提到 topmost 层最前，不抢前台焦点。
        self.topmost_watch = QtCore.QTimer(self, interval=800)
        self.topmost_watch.timeout.connect(self.ensure_topmost)
        self._click_hold = QtCore.QTimer(self, singleShot=True, interval=600)
        self._click_hold.timeout.connect(lambda: self.locks.discard("click"))
        self.backdrop.ready.connect(self._on_backdrop)
        theme.changed.connect(self.update)

        from .presence import Presence
        self.presence=Presence(self)
        self._place_initial()
        self.refresh_pages()
        app = QtGui.QGuiApplication.instance()
        app.screenRemoved.connect(self._screen_removed)
        app.screenAdded.connect(self._watch_screen)
        for screen in app.screens():
            self._watch_screen(screen)

    def _watch_screen(self, screen):
        screen.availableGeometryChanged.connect(self._work_area_changed)
        screen.logicalDotsPerInchChanged.connect(self._work_area_changed)

    def _work_area_changed(self, *_):
        if self.mode != "anchored":
            return
        if self.expanded:
            self._target_panel(Motion.RESIZE)
        w, h = self.target_size()
        self.sw.snap(w)
        self.sh.snap(h)
        self._update_geometry(force=True)
        self._kick()

    # ================================================================ 屏幕 / 位置
    def _pick_screen(self) -> QtGui.QScreen:
        screens = QtGui.QGuiApplication.screens()
        name = cfg.get("island.screen_name")
        if name:
            return next((s for s in screens if s.name() == name), QtGui.QGuiApplication.primaryScreen())
        i = int(cfg.get("island.screen", 0) or 0)
        return screens[i] if 0 <= i < len(screens) else QtGui.QGuiApplication.primaryScreen()

    def _screen_removed(self, screen):
        if screen == self.scr:
            self.scr = QtGui.QGuiApplication.primaryScreen()
            if self.mode == "drag":
                QtWidgets.QApplication.restoreOverrideCursor()
            self.mode = "anchored"
            self.drips.clear()
            self._work_area_changed()

    def _avail(self) -> QtCore.QRectF:
        return QtCore.QRectF(self.scr.availableGeometry())

    def _line(self, edge: str, R: QtCore.QRectF | None = None) -> float:
        R = R or self._avail()
        return {"top": R.top(), "bottom": R.bottom() + 1, "left": R.left(), "right": R.right() + 1}[edge]

    def _along_range(self, edge: str, w: float, h: float) -> tuple[float, float]:
        R = self._avail()
        if edge in ("top", "bottom"):
            half = w / 2 + FILLET + EDGE_MARGIN
            return R.left() + half, R.right() + 1 - half
        half = h / 2 + FILLET + EDGE_MARGIN
        return R.top() + half, R.bottom() + 1 - half

    def _anchor_along(self, w: float, h: float) -> float:
        R = self._avail()
        if self.edge in ("top", "bottom"):
            a = R.left() + self.pos_frac * R.width()
        else:
            a = R.top() + self.pos_frac * R.height()
        lo, hi = self._along_range(self.edge, w, h)
        return clamp(a, lo, hi) if lo <= hi else (lo + hi) / 2

    def _center_on_edge(self, edge: str, along: float, gap: float, w: float, h: float) -> QtCore.QPointF:
        line = self._line(edge)
        if edge == "top":
            return QtCore.QPointF(along, line + gap + h / 2)
        if edge == "bottom":
            return QtCore.QPointF(along, line - gap - h / 2)
        if edge == "left":
            return QtCore.QPointF(line + gap + w / 2, along)
        return QtCore.QPointF(line - gap - w / 2, along)

    def _place_initial(self):
        self._update_geometry(force=True)

    # ================================================================ 展开 / 收起
    def _panel_width(self):
        return min(EXP_W, max(1, int(self._avail().width()) - 2 * EDGE_MARGIN - 2 * FILLET))

    def expanded_size(self) -> tuple[float, float]:
        width = self._panel_width()
        nav_h = self.nav.height_for(width - 2 * PAD)
        pg = self.stack.currentWidget()
        full = 2 * PAD - 2 + (0 if pg.key == 'welcome' else nav_h + UI.GAP) + pg.preferred_height()
        if getattr(pg, "canvas_width", 0) > width - 2 * PAD:
            full += self.page_view.horizontalScrollBar().sizeHint().height()
        return width, min(full, max(1, int(self._avail().height()) - 2 * EDGE_MARGIN))

    def target_size(self) -> tuple[float, float]:
        if self.expanded:
            return self.expanded_size()
        if self.edge_strip and self.mode != "drag":
            if self.edge in ("top", "bottom"):
                return STRIP_LENGTH, STRIP_DEPTH
            return STRIP_DEPTH, STRIP_LENGTH
        width, height = self.compact.size_hint()
        # 宽度弹簧是整颗岛唯一的横向时间轴。上方控件与下方阅读区共用实时边界。
        if self.orbit.inline.width:
            self.compact.reading = True
            self.compact.reading_span = max(76., self.orbit.inline.width-self.compact.natural_width)
        elif not hasattr(self, 'sw') or self.sw.x <= width+.5:
            self.compact.reading = False
        if self.mode == 'anchored':
            width = max(width, self.orbit.inline.width, 244 if self.orbit.meter.kind else 0)
        return min(width, max(1, self._avail().width() - 2 * (FILLET + EDGE_MARGIN))), height

    @property
    def edge_strip(self) -> bool:
        return bool(cfg.get("island.edge_strip", False))

    def set_edge_strip(self, enabled: bool):
        cfg.set("island.edge_strip", enabled)
        self.poke.snap(0)
        self._kick()

    def set_shape(self, shape: str, save: bool = True):
        """光屿收起形态：notch 顶部刘海 / capsule 悬浮胶囊 / indicator 极简指示条。"""
        if shape not in ("notch", "capsule", "indicator"):
            return
        self.shape = shape
        if save:
            cfg.set("island.shape", shape)
            cfg.set("island.edge_strip", shape == "indicator")
        else:
            cfg.set("island.shape", shape, save=False)
            cfg.set("island.edge_strip", shape == "indicator", save=False)
        self.poke.snap(0)
        self._update_geometry(force=True)
        self._kick()

    def expand(self, page: str | None = None):
        if self.mode != "anchored" or self._fs_hidden:
            return
        if self.expanded:
            if page:
                self.show_page(page)
            return
        self._await_leave = False
        if page is None and self._page_key=='find':
            page=self._finder_return if self._finder_return in self.nav.keys() else 'home'
        self.show_page(page or self._page_key)
        self._wheel.reset()
        self._hover_since = self._out_since = None
        if not self.orbit.inline.sheet.isEmpty():
            # 从轻展开当前轮廓继续拉伸，避免先退回收起高度再打开详情。
            self.sh.snap(self.body.height()+self.orbit.inline.sheet.height())
        self._end_signal_keys()
        self.orbit.inline.reset()
        self.expanded = True
        meter = self.orbit.meter
        if meter.kind and meter.until > time.monotonic():
            self.nav.feedback.level(dict(type=meter.kind, value=meter.value, muted=meter.muted,
                                         name=meter.name, device=meter.device), meter.until)
            meter.reset()
        self.poke.snap(0)
        # 不能把上一个空闲帧的耗时算在刚开始的展开动画上。
        self._last = time.perf_counter()
        self.content_a.glide(1.0, Motion.OPEN)
        self._target_panel(Motion.OPEN)
        self.content.show()
        if self.passthrough():
            self._apply_passthrough()
        self.expanded_changed.emit(True)
        self._defer_show(self.stack.currentWidget())

    def collapse(self):
        if not self.expanded or self.pinned():
            return
        self._leave_panel(animate=True)

    def _leave_panel(self, *, animate):
        # 收起、拖离和中途改道必须释放同一批交互状态。
        if self._notice_key:
            previous, _ = self._cancel_notices()
            self.show_page(previous)
            animate = False  # 不闪出被提醒遮住的旧页
        self._set_history([])
        self._show_timer.stop()
        self._click_hold.stop()
        self.locks.difference_update(("pin", "click"))
        self._hover_since = self._out_since = None
        self._wheel.reset()
        self.expanded = False
        meter = self.nav.feedback.meter
        if meter.kind and meter.until>time.monotonic() and self.orbit.available(self) and cfg.get('orbit.mode')=='auto':
            self.orbit.meter.post(dict(type=meter.kind, value=meter.value, muted=meter.muted,
                                      name=meter.name, device=meter.device))
            self.orbit.meter.until = meter.until
        self.nav.feedback.reset()
        self._finish_page_effect()
        self.release_focus()
        self.stack.currentWidget().on_hide()
        self._panel_input(False)
        if animate and not self._fs_hidden:
            self.content_a.glide(0, Motion.CLOSE)
            self._ensure_effect()
            self._apply_reveal_effect()
        else:
            self.content_a.snap(0)
            self._hide_panel()
        w, h = self.target_size()
        self.sw.glide(w, Motion.CLOSE)
        self.sh.glide(h, Motion.CLOSE)
        if self.passthrough():
            self._apply_passthrough()
        if self._page_key not in ('find', 'welcome') and cfg.get("island.last_tab") != self._page_key:
            cfg.set("island.last_tab", self._page_key)
        self.expanded_changed.emit(False)
        if self._later:
            QtCore.QTimer.singleShot(0,self._drain_feedback)
        self._kick()

    def _hide_panel(self):
        self.content.hide()
        self._remove_effect()
        if self._page_key == 'welcome':
            self.show_page('home')
        if self._page_key == 'find':
            # 收束完再恢复来源，不能让主页在动画中途闪出。
            self.show_page(self._finder_return if self._finder_return in self.nav.keys() else 'home')

    def toggle(self, page: str | None = None):
        if page and page not in self.nav.keys():
            return
        if page == 'find':
            if self.mode != 'anchored' or self._fs_hidden:
                return
            if self.expanded and self._page_key=='find':
                self.close_finder()
            else:
                self.locks.discard('pin')
                self.follow('find')
            return
        if self.expanded and (page is None or page == self._page_key):
            if self.pinned():
                self.set_pinned(False)
            self.collapse()
        else:
            self.expand(page)
            self.locks.add("pin")

    def close_finder(self):
        # 快捷面板不是固定模式。不要改动用户设置的「常驻展开」。
        if self.pinned():
            if self._return_to:
                self.go_back()
            else:
                self.show_page(self._finder_return if self._finder_return in self.nav.keys() else 'home')
        else:
            self.collapse()
            self._await_leave = self._inside(QtGui.QCursor.pos())

    def refresh_pages(self):
        hidden = cfg.get("island.hidden_pages") or []
        from ..core.preferences import page_title
        language=cfg.get('public.language','zh')
        items = [(pg.key, pg.glyph, page_title(pg,language)) for pg in self.pages
                 if pg.key not in NOTICE_PRIORITY
                 and (pg.key == "home" or pg.key not in hidden)]
        current = self._page_key if any(key == self._page_key for key, _, _ in items) else "home"
        self.nav.set_items(items, current)
        self.work.set_pages(self.nav.keys())
        self._set_history(self._return_stack)
        self.show_page(current)

    def _reselect_page(self, key: str):
        # 提醒页不在导航栏内，点击原先高亮的标签也是用户接管。
        if self._notice_key:
            self.show_page(key)

    def _ensure_effect(self):
        if self._reveal_effect is None:
            self._reveal_effect = _RevealEffect(self.content)
            self.content.setGraphicsEffect(self._reveal_effect)

    def _panel_input(self, enabled):
        flag = Qt.WidgetAttribute.WA_TransparentForMouseEvents
        transparent = not enabled
        if self.content.testAttribute(flag) != transparent:
            self.content.setAttribute(flag, transparent)

    def _remove_effect(self):
        if self._reveal_effect is not None:
            self._reveal_effect.transfer(None)
            self._reveal_effect.carry_album(None)
            self.content.setGraphicsEffect(None)
            self._reveal_effect = None

    @property
    def _page_effect(self):
        return self._reveal_effect if self._page_effect_target is not None else None

    def _finish_page_effect(self):
        self._page_effect_target = None
        self._page_t = 1.0

    def _target_panel(self, tuning, *, page_change=False):
        # 目标页只布局一次；整个转场使用同一个实时裁切层。
        inner_width = self._panel_width() - 2 * PAD
        pg = self.stack.currentWidget()
        pg.adapt_width(inner_width)
        self.nav.setFixedHeight(self.nav.height_for(inner_width))
        w, h = self.expanded_size()
        self.sw.glide(w, tuning)
        self.sh.glide(h, tuning)
        target = self._content_rect(w, h)
        if self.edge in ("left", "right") and self.content_a.rest:
            target.moveTop(round(self.body.top()))
        self.content.setGeometry(target)
        self._content_lay.activate()
        self.page_view.fit_page()
        if page_change:
            self.page_view.horizontalScrollBar().setValue(0)
            self.page_view.verticalScrollBar().setValue(0)
        self._ensure_effect()
        if page_change:
            self._page_effect_target = self.stack.currentWidget()
            self._page_t = 0.0
        self._apply_reveal_effect()
        self._kick()

    def _set_history(self, keys):
        self._return_stack = [key for key in keys if key != 'welcome' and key in self.nav.keys()][-8:]
        self._return_to = self._return_stack[-1] if self._return_stack else None
        key = self._return_to
        if self._return_to:
            title = self.page_by_key[key].title
            self.back_button.setToolTip(f"返回{title} · Alt+左")
            self.back_button.setAccessibleName(f"返回{title}")
        self.back_button.setVisible(bool(self._return_to) and not self._notice_key)
        self.nav._place_right()
        self.nav.update()

    def follow(self, key, item=None):
        """由明确的目标触发一次跳转。自动提醒本身不成为返回目的地。"""
        if key not in self.nav.keys() or self.mode != 'anchored' or self._fs_hidden:
            return
        previous = self._notice_return[0] if self._notice_return else self._page_key
        history = self._return_stack
        self.expand(key)
        if previous != key:
            self._set_history(history[:history.index(key)] if key in history else [*history, previous])
        if item is not None:
            self.page_by_key[key].visit_item(item)
        if not self.pinned():
            self.locks.add('click')
            self._click_hold.start()

    def go_back(self):
        key = self._return_to
        history = self._return_stack[:-1]
        if key in self.nav.keys():
            self.show_page(key)
        self._set_history(history)

    def show_page(self, key: str):
        if key not in self.page_by_key:
            return
        if self._notice_key and key not in NOTICE_PRIORITY:
            self._cancel_notices()
        if key not in NOTICE_PRIORITY and key != self._page_key and self._page_key not in NOTICE_PRIORITY:
            self._set_history([])
        self.back_button.setVisible(bool(self._return_to) and key not in NOTICE_PRIORITY)
        pg = self.page_by_key[key]
        if key=='find' and self._page_key!='find':
            self._finder_return = self._page_key if self._page_key in self.nav.keys() else 'home'
            self.locks.discard('pin')
        if self._page_key == 'welcome' and key != 'welcome':
            self.presence.handoff = False
        self._page_key = key
        self.nav.setHidden(key == 'welcome')
        if key not in NOTICE_PRIORITY and key != 'welcome':
            self.recent = [key, *(k for k in self.recent if k != key)][:8]
        self.nav.set_current(key)
        if self.stack.currentWidget() is pg:
            return
        if self.expanded:
            previous = self.stack.currentWidget()
            previous.on_hide()
            focused = QtWidgets.QApplication.focusWidget()
            if 'focus' in self.locks and (focused is None or previous.isAncestorOf(focused)):
                self.release_focus()
        self.stack.setCurrentWidget(pg)
        if self.expanded:
            self._target_panel(Motion.RESIZE, page_change=True)
            self._defer_show(pg)

    def _apply_reveal_effect(self):
        effect = self._reveal_effect
        if effect is None:
            return
        effect.clip = self.path.translated(-self.content.x(), -self.content.y())
        effect.edge = self.edge
        effect.body = self.body.translated(-self.content.x(), -self.content.y())
        effect.openness = clamp(self.content_a.x, 0.0, 1.0)
        # 缩放后视觉命中区尚未对齐时，不能触发隐藏控件（例如快速双击）。
        self._panel_input(self.expanded and effect.openness >= 0.93)
        pilot = None
        arriving = self._page_key == 'welcome' and self.presence.handoff
        if (not Motion.reduced and not self.edge_strip and self._page_key in ("home", "welcome")
                and 0 < effect.openness < 1 and (arriving or self.compact.mode() == "pet" or
                    'pet' in self.compact.visible_modules())):
            pilot = getattr(self.stack.currentWidget(), "pet", None)
            if pilot is not None:
                width, height = self.compact.size_hint()
                width = min(width, self._avail().width()-2*(FILLET+EDGE_MARGIN))
                rect = QtCore.QRectF(0, 0, width, height)
                shift = self.compact._work_width('pet')/2 if self.compact._extra_work('pet') else self.compact.pet_offset()
                origin = rect.center() - QtCore.QPointF(shift, 1)
                if self.compact.mode() != 'pet':
                    key = 'music' if self.compact.mode() == 'media' else 'idle'
                    origin = deck.layout(self.compact, key, rect).get('pet',rect).center()
                effect.origin = (rect.center() if arriving else origin) - _edge_anchor(self.edge, rect)
        effect.transfer(pilot)
        effect.lyric_focus = None
        pg = self.stack.currentWidget()
        if (self._page_key == "lyrics" and self.compact.fx.on("transition") and not self.edge_strip
                and self.compact.mode() == "media" and self.compact.playing() and self.compact.lyrics
                and getattr(pg, "_manual", None) is None and hasattr(pg, "focus_point")
                and self._page_effect_target is None and self.compact.lyric_now()[1]):
            focus = pg.mapTo(self.content, pg.focus_point())
            ratio = self.compact.lyric_px / (21 if pg.width() >= 460 else 18)
            width, height = self.compact.size_hint()
            rect = QtCore.QRectF(0,0,min(width, self._avail().width()-2*(FILLET+EDGE_MARGIN)), height)
            slot = deck.layout(self.compact, 'music', rect)['lyrics']
            effect.lyric_focus = (focus, ratio, rect.center().x()-slot.center().x())
        effect.shared = None
        if (0 < effect.openness < 1 and not Motion.reduced and self.compact.fx.on('transition')
                and not self.edge_strip and self._page_effect_target is None and not pilot):
            effect.shared = self._shared_focus(pg)
        effect.carry_album(pg.art if effect.shared and pg.key=='music' else None)
        effect.page_rect = QtCore.QRectF(self.page_view.geometry())
        effect.page_t = self._page_t
        effect.update()

    def _shared_focus(self,pg):
        # 用实时页面中的目的控件做缩放锚点，不缓存含隐私信息的旧页面截图。
        c = self.compact
        mode = c.mode()
        w,h = c.size_hint()
        rect = QtCore.QRectF(0,0,min(w,self._avail().width()-2*(FILLET+EDGE_MARGIN)),h)
        slots = deck.layout(c,'music' if mode=='media' else 'idle',rect)
        anchor = _edge_anchor(self.edge,rect)
        target = src = None
        if pg.key in ('home','music') and mode=='media' and 'cover' in slots:
            target = pg.media.cover if pg.key=='home' else pg.art
            src = slots['cover']
        elif pg.key=='weather' and 'weather' in slots and mode in ('media','idle'):
            target,src = pg.sky,slots['weather']
        elif pg.key=='sys' and (mode=='monitor' or 'cpu' in slots):
            target,src = pg.graph,slots.get('cpu',rect)
        elif pg.key=='agents' and self.work.jobs:
            target,src = pg.head,slots.get('jobs',rect)
        if (target is None or src is None or not self.content.isAncestorOf(target)
                or not target.isVisibleTo(self.content)):
            return None
        end = QtCore.QRectF(target.rect())
        if pg.key=='music':
            size=min(154.,end.width()*.34)
            end=QtCore.QRectF(21,(end.height()-size)/2,size,size)
        focus = target.mapTo(self.content,end.center())
        return focus, clamp(src.height()/max(1,end.height()),.24,.76),src.center()-anchor

    def show_privacy_notice(self, items: list[dict], duration_ms: int = 5200):
        self._show_notice("privacy_notice", duration_ms, items)

    def show_proxy_notice(self, active: bool, d: dict, duration_ms: int = 4600):
        self._show_notice("proxy_notice", duration_ms, bool(active), d or {})

    def show_mail_notice(self, item: dict, duration_ms: int = 6000):
        self._show_notice("mail_notice", duration_ms, item)

    def show_agent_notice(self, kind: str, info: dict, duration_ms: int = 6500):
        self._show_notice("agent_notice", duration_ms, kind, info)

    def _show_notice(self, key, duration_ms, *args, from_orbit=False, replay=False):
        pg = self.page_by_key.get(key)
        if pg is None or self._fs_hidden or self.mode != "anchored":
            return
        source = {'mail_notice':'mail','agent_notice':'agents','proxy_notice':'proxy','privacy_notice':'privacy'}[key]
        if not from_orbit and not signal_enabled(source):
            return
        if source!='privacy' and self.compact.fx.fullscreen and cfg.get('signals.fullscreen_quiet',False):
            return
        if not from_orbit and not replay and hasattr(self, 'hub'):
            self.hub.record(source, {'mail':'mail_accounts','privacy':'settings','proxy':'net'}.get(source,source))
        if source != 'privacy' and (self.quiet or self.scene_silent):
            self.orbit.silent['finished' if source=='agents' and args[0]=='done' else source] += 1
            return
        if not from_orbit and source in ('privacy','proxy') and self.orbit.available(self) and cfg.get('orbit.mode','auto')=='auto':
            badge = self._system_badge(source,args)
            if self.orbit.post(self,source,badge,duration_ms/1000.):
                if not replay:self.orbit.cue(self,source)
                return
        if source != 'privacy' and protected(self.compact.privacy) and not from_orbit and not self.orbit.available(self):
            return
        if (self.expanded and self.isVisible() and not self._notice_key and not from_orbit
                and source!='privacy' and cfg.get('orbit.mode','auto')=='auto'):
            cue = args[0] if source=='agents' else source
            icon, title = {'agents':(G.CHAT,'Agent 任务需要确认' if cue=='need' else 'Agent 任务已完成'),
                           'mail':(G.MAIL,'收到新邮件'), 'proxy':(G.GLOBE,'网络代理状态变化')}[source]
            self.nav.feedback.message(source,icon,title,'',duration_ms/1000.)
            self.orbit.cue(self,cue)
            if self.pinned():return
            # 用户正在阅读完整页面时不跳转。回到收起态再送出最近的提醒。
            self._later[source]=(time.monotonic()+30.,(key,args),duration_ms)
            return
        if key != "privacy_notice" and self.expanded and (
                self.locks & {"focus", "menu", "dialog"} or QtWidgets.QApplication.activeModalWidget()):
            # 邮件/任务仍会更新各自页面，避免夺走输入焦点。
            return
        # 音乐 / 字幕不被普通回执抢占；点星伴仍可打开原本的完整通知卡。
        if (not from_orbit and key in ('mail_notice', 'agent_notice') and self.orbit.available(self)
                and (self.compact.mode() in ('media', 'subtitle') or cfg.get('orbit.mode', 'auto') in ('auto', 'satellite'))):
            route = ('@notice', (key, duration_ms, args))
            if key == 'mail_notice':
                from .pages.notices import MailNoticePage
                item=args[0]
                account=item.get('account') or ''
                count=max(1,int(item.get('count') or 1))
                vip = [s.strip().casefold() for s in str(cfg.get('signals.vip','')).split(';') if s.strip()]
                important=any(s in str(item.get('from') or '').casefold() for s in vip)
                actions = (('打开邮箱','webmail'),) if MailNoticePage.webmail_url(account) else ()
                badge = Badge(G.MAIL,'重要邮件' if important else f'{count} 封新邮件', item.get('subject') or '查看邮件提醒',
                              route,actions=actions,payload=account,count=count,important=important)
                source, cue = 'mail', 'mail'
            else:
                cue, info = args
                source = 'agents'
                need = cue == 'need'
                title, result = agent_copy(info, need, cfg.get('agents.preview', True))
                badge = Badge(G.CHAT if need else G.CHECK, '需确认' if need else '已完成',
                              result or title, route, 'warning' if need else 'success')
            if self.orbit.post(self, source, badge, max(1., duration_ms/1000.)):
                if not replay:self.orbit.cue(self,cue)
                if source == 'mail':
                    self.react('mail')
                return
        current = self._notice_key
        if current and (NOTICE_PRIORITY[key] < NOTICE_PRIORITY[current] or (
                key != 'privacy_notice' and (self._notice_clock.paused or math.isinf(self._notice_clock.left)))):
            # 低优先级的同类事件只保留最近一条，隐私警示不被覆盖。
            self._notice_queue[key] = (duration_ms, args)
            return
        if key == "privacy_notice":
            pg.set_items(*args)
        elif key == "mail_notice":
            pg.set_item(*args)
        else:
            pg.set_state(*args)
        if self._notice_return is None:
            self._notice_return = (self._page_key, self.expanded)
        if current:
            self.locks.discard(current)
        self._notice_key = key
        self.locks.add(key)
        if self.expanded and self._page_key == key:
            self.page_size_changed()
        else:
            self.expand(key)
        minimum = 800 if key in ("privacy_notice", "proxy_notice") else 1000
        text = pg.reading_text() if hasattr(pg, 'reading_text') else ''
        seconds = duration_for(text, max(minimum, int(duration_ms))/1000., manual=not self.passthrough())
        self._notice_clock.start(time.monotonic(), seconds)
        self._notice_timer.stop()
        if math.isfinite(seconds):
            self._notice_timer.start(125)
        cue = args[0] if key == 'agent_notice' else key.removesuffix('_notice')
        if not from_orbit and not replay and (current != key or key in ('agent_notice', 'privacy_notice', 'mail_notice')):
            self.cues.play(cue, quiet=self.quiet)
        if key == 'mail_notice':
            self.react('mail')

    def _cancel_notices(self):
        self._notice_timer.stop()
        self.locks.discard(self._notice_key)
        self._notice_key = None
        self._notice_queue.clear()
        previous, self._notice_return = self._notice_return, None
        key, expanded = previous
        return (key if key in self.nav.keys() else self.nav.keys()[0]), expanded

    def _expire_notice(self):
        if not self._notice_key:
            return
        reading = cfg.get('signals.hold',True) and not self.passthrough() and self._inside(QtGui.QCursor.pos())
        if self._notice_clock.expired(time.monotonic(), reading):
            self._finish_notice()
        else:
            self._notice_timer.start(125)

    def _finish_notice(self, key=None):
        if not self._notice_key or (key and key != self._notice_key):
            return
        if self._notice_queue:
            next_key = max(self._notice_queue, key=NOTICE_PRIORITY.get)
            duration, args = self._notice_queue.pop(next_key)
            self.locks.discard(self._notice_key)
            self._notice_key = None
            self._show_notice(next_key, duration, *args)
            if self._notice_key:
                return
        if self._notice_key and not self._notice_return[1] and not self.pinned():
            self.collapse()
        else:
            previous, _ = self._cancel_notices()
            if previous == 'welcome':
                self.page_by_key[previous].resume_draft = True
            self.show_page(previous)

    def _close_privacy_notice(self):
        self._finish_notice("privacy_notice")

    def _close_proxy_notice(self):
        self._finish_notice("proxy_notice")

    def _close_mail_notice(self):
        self._finish_notice("mail_notice")

    def _close_agent_notice(self):
        self._finish_notice("agent_notice")

    def _defer_show(self, pg):
        # 快速 A → B → A 时，不让第一轮的延迟回调重新激活页面。
        # 在首帧前填好内容，不在弹簧高速段突然切换正文。涉及硬件的工作由 on_settled 触发。
        self._show_timer.start(0)

    def _activate_page(self):
        if self.expanded:
            page = self.stack.currentWidget()
            page.on_show()
            if not self.is_animating():
                page.on_settled()

    def page_size_changed(self):
        """异步数据、分段标签与导航共用同一条可中断的尺寸轨迹。"""
        if self.expanded:
            self._target_panel(Motion.RESIZE)

    def _sync_work(self):
        if self.expanded and cfg.get('orbit.mode', 'auto') == 'auto':
            self.compact.jobs = ()
        elif not self.orbit.available(self):
            self.compact.jobs = self.work.jobs
        if not self.expanded:
            self._kick()

    @property
    def quiet(self):
        return self._quiet.isActive()

    def set_quiet(self, enabled):
        if enabled:
            self._focus_start = time.monotonic()
            self._later.clear()
            self.nav.feedback.reset()
            self.orbit.silent.clear()
            self._quiet.start()
            self.compact.pet.cancel_reaction()
            self.compact._last_act = self.compact._outgoing = None
            self._notice_queue.clear()
            if self._notice_key and self._notice_key != "privacy_notice":
                self._finish_notice()
            if self.compact.activity and self.compact.activity.get("passive"):
                self.compact.activity = None
        else:
            self._quiet.stop()
            if self._focus_start is not None:
                minutes, sec = divmod(round(time.monotonic()-self._focus_start),60)
                self._focus_start = None
                counts = self.orbit.silent
                if cfg.get('signals.summary',True) and (minutes or counts):
                    body = f'专注 {minutes} 分 {sec} 秒，静默了 {sum(counts.values())} 条提醒。'
                    if counts['finished']:
                        body += f"\n其中 {counts['finished']} 个 Agent 任务已完成。"
                    self.activity(dict(glyph=G.CHECK,title='专注结束',body=body,orbit='focus',target='msg',passive=True,
                                       actions=(('休息 5 分钟','rest'),('继续专注','focus'))),6.)
                counts.clear()
        self.quiet_changed.emit(self.quiet)
        self._kick()

    def react(self, kind):
        # 连续信号合并为一次短表情，无持续动画或新增定时器。
        now = time.monotonic()
        if self.quiet or Motion.reduced or now < self._reaction_until or not cfg.get('signals.enabled',True):
            return
        if cfg.get('orbit.mode', 'auto') == 'auto' and not cfg.get('orbit.pet', True):
            return
        self._reaction_until = now + 1.5
        self.compact.pet.react(kind)
        self._kick()

    def _system_badge(self, source, args):
        if source == 'privacy':
            from ..services.privacy import friendly_app
            items = args[0]
            rows = []
            for item in items:
                device = item.get('device') or {'mic':'麦克风','cam':'摄像头','screen':'屏幕捕获'}.get(item.get('kind'),'设备')
                app = '应用' if protected(items) else friendly_app(item.get('app'))
                rows.append(f'{app} 正在使用{device}')
            kinds = {x.get('kind') for x in items}
            glyph = G.MONITOR if 'screen' in kinds else '\ue722' if 'cam' in kinds else G.LIVE
            return Badge(glyph,'正在使用','隐私保护',('settings','privacy'),
                         'error' if kinds & {'screen','cam'} else 'warning',body='\n'.join(rows),
                         started=items[0].get('started') if len(items)==1 else None,
                         actions=(('访问记录','privacy'),('系统权限','permissions')))
        active,d = args
        state = d.get('generic') or d
        proxy = state.get('system_proxy',d.get('sysproxy'))
        tun = state.get('tun',d.get('tun'))
        status = lambda x: '开' if x else '关' if x is not None else '未知'
        parts = [f'系统代理 {status(proxy)}   ·   TUN {status(tun)}']
        mode = {'rule':'规则','global':'全局','direct':'直连'}.get(d.get('mode'))
        if active and (mode or d.get('node')):
            parts.append(' · '.join(v for v in (mode,d.get('node')) if v))
        broken = proxy and state.get('proxy_listening') is False
        if broken:
            parts.append('代理端口未响应，请检查网络设置。')
        return Badge(G.GLOBE,'连接异常' if broken else '已开启' if active else '已关闭','网络代理',
                     ('net',None),'error' if broken else 'info',body='\n'.join(parts))

    def _drain_feedback(self):
        if self.expanded or self._fs_hidden:
            return
        later,self._later = self._later,{}
        for expires,act,duration in later.values():
            if (isinstance(act,dict) and act.get('orbit')=='timer'
                    and act.get('payload') is not None and act['payload']!=self.work.serial):
                continue
            if time.monotonic() <= expires:
                if isinstance(act,tuple):
                    key,args=act
                    self._show_notice(key,duration,*args,replay=True)
                else:
                    self.activity(act,duration)

    def action_current(self,badge):
        prompt=getattr(getattr(self,'hub',None),'prompt',None)
        return self.orbit.current is badge or (prompt is not None and prompt.badge is badge)

    def _action_result(self, badge, action, ticket, ok, caption, reason=''):
        prompt=getattr(getattr(self,'hub',None),'prompt',None)
        if prompt is not None and prompt.badge is badge and ticket==self._action_ticket:
            prompt.caption.setText(caption if ok else reason)
            for button in prompt.buttons:button.setEnabled(not ok)
            prompt.timeout.start(1300 if ok else 8000)
            return
        if ticket!=self._action_ticket or badge is not self.orbit.current:
            return
        fx=self.orbit.inline.fx
        fx.error=reason
        fx.feedback(action,'success' if ok else 'error',caption if ok else '重试')
        if not ok:
            self.orbit.clock.start(time.monotonic(),math.inf)
        elif cfg.get('reading.mode')!='manual':
            self.orbit.clock.start(time.monotonic(),1.2)
        self._kick()

    def _run_action(self, action):
        if action=='stop_demo':
            self.presence.stop_demo()
            self._kick()
            return
        current = self.orbit.current
        fx=self.orbit.inline.fx
        if fx.result and fx.result[1] in ('busy','success'):
            return
        if action in ('pause','extend','end'):
            if not self.work.deadline:
                return
            if action == 'pause':
                self.work.pause()
            elif action == 'extend':
                self.work.extend(300)
            else:
                self.work.countdown(0)
            self._kick()
            return
        if not current or current.masked or action not in (key for _,key in current.actions):
            return
        if action not in ('rest','again','focus','privacy','details','outputs'):
            self._action_ticket+=1
            fx.feedback(action,'busy','处理中')
            self.orbit.clock.paused=True
            self.signal_action.emit(action,current)
            self._kick()
            return
        self.orbit.dismiss()
        if action in ('rest','again'):
            if self.work.deadline or (current.payload is not None and current.payload != self.work.serial):
                # 收起时补送的旧提醒不能覆盖后来开始的计时器。
                self._kick()
                return
            self.work.countdown(300 if action=='rest' else self.work.duration or 1500)
        elif action=='focus':
            self.set_quiet(True)
        elif action=='privacy':
            self.follow('settings','privacy')
        else:
            self.signal_action.emit(action,current)
        self._kick()

    def activity(self, act: dict, duration: float = 2.4):
        cue = act.get('cue')
        source = act.get('orbit') or cue or act.get('type') or 'quick'
        if not signal_enabled(source):
            return
        if hasattr(self, 'hub') and not act.get('_logged'):
            self.hub.record(source,act.get('target'))
            act = dict(act, _logged=True)
        if (self.quiet or self.scene_silent) and source not in ('volume','brightness','privacy'):
            self.orbit.silent[source] += 1
            return
        if self._fs_hidden or (self.compact.fx.fullscreen and cfg.get('signals.fullscreen_quiet',False)):
            return
        auto = cfg.get('orbit.mode','auto') == 'auto'
        if self.expanded and source in ('volume','brightness'):
            self.nav.feedback.level(act)
            return
        if source in ('volume','brightness'):
            if auto and self.orbit.available(self):
                self.orbit.meter.post(act)
                self._kick()
                return
        elif self.expanded:
            from .signal_flow import SENSITIVE
            if protected(self.compact.privacy) and source in SENSITIVE:
                return
            self.nav.feedback.message(source, act.get('glyph'), act.get('title'),
                                      act.get('body') or act.get('sub'), duration, act.get('tone','info'))
            self.orbit.cue(self,cue)
            # 只补送仍有操作按钮的事件，普通反馈不在收起时重复播放。
            if not auto or not act.get('actions'):
                return
            if self.isVisible() and not self.pinned():
                self._later[source] = (time.monotonic()+9.,dict(act,cue=None,orbit=source),duration)
            return
        else:
            if act.get('type') not in ('volume','brightness'):
                target = act.get('target')
                route = (target, act.get('item')) if target in self.nav.keys() else ('@close',None)
                title = act.get('title') or '新消息'
                if act.get('size'):
                    title += ' · '+act['size']
                badge = Badge(act.get('glyph') or G.BELL,title,act.get('sub') or '',route,
                              act.get('tone') or ('success' if cue=='download' else 'info'),body=act.get('body') or '',
                              actions=act.get('actions',()), payload=act.get('payload'),image=act.get('image'),
                              value=act.get('gauge'),important=bool(act.get('important')))
                if cfg.get('reading.mode')=='fixed':
                    duration = int(cfg.get('reading.fixed_ms',5000))/1000.
                if self.orbit.post(self,source,badge,duration):
                    self.orbit.cue(self,cue)
                    return
                if protected(self.compact.privacy):
                    return
        self.orbit.cue(self,cue)
        self.compact.show_activity(act,duration)
        self._kick()

    # ================================================================ 拖动
    def draggable(self) -> bool:
        """是否允许拖动；关闭后只保留吸附边与位置，不响应拖拽。"""
        return bool(cfg.get("island.draggable", True))

    def set_draggable(self, value: bool):
        """设置是否允许拖动，并立即保存到 config.json。"""
        cfg.set("island.draggable", bool(value))
        if not bool(value) and self.mode == "drag":
            # 拖动过程中被锁定：立刻恢复鼠标并静止吸附
            self._press = None
            try:
                QtWidgets.QApplication.restoreOverrideCursor()
            except Exception:
                pass
            self.mode = "anchored"
            self.neck_edge = self.edge
            self.neck_s.to(1)
            self._update_geometry(force=True)
            self._kick()

    def center_on_edge(self):
        """一键居中：保持当前吸附边，沿边位置回到 0.5 并立即保存。"""
        if self.mode == "drag":
            try:
                QtWidgets.QApplication.restoreOverrideCursor()
            except Exception:
                pass
        self.mode = "anchored"
        self.pos_frac = 0.5
        R = self._avail()
        horiz = self.edge in ("top", "bottom")
        self.along.snap((R.left() + R.width() / 2) if horiz else (R.top() + R.height() / 2))
        self.gap.snap(0)
        self.neck_edge = self.edge
        self.neck_s.to(1)
        cfg.set("island.edge", self.edge, save=False)
        cfg.set("island.pos", 0.5, save=True)
        self._press = None
        self._update_geometry(force=True)
        self._kick()

    def begin_drag(self, gpos: QtCore.QPoint | None = None):
        if self.mode == "drag" or self.passthrough() or not self.draggable():
            return
        gpos = QtCore.QPointF(gpos or QtGui.QCursor.pos())
        c = self.body.center() + QtCore.QPointF(self._win_origin)
        from_panel = self.expanded or self.content_a.x > 0.1
        if self.expanded:
            self._leave_panel(animate=False)
        else:
            self.content_a.snap(0)
            self._hide_panel()
        self.poke.snap(0)
        cw, ch = self.compact.size_hint()
        self.sw.glide(cw, Motion.CLOSE)
        self.sh.glide(ch, Motion.CLOSE)
        self.mode = "drag"
        self.fx.snap(c.x())
        self.fy.snap(c.y())
        # 放开导航时外壳先从当前中心收束，抓取点再跟随指针，不把整块面板瞬移到鼠标。
        self.drag_off = c - gpos
        if from_panel or not self.body.contains(gpos - QtCore.QPointF(self._win_origin)):
            self.drag_off = QtCore.QPointF()
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.ClosedHandCursor)
        self._kick()

    def _drag_target(self):
        cursor = QtGui.QCursor.pos()
        target = QtCore.QPointF(cursor) + self.drag_off
        screen = QtGui.QGuiApplication.screenAt(cursor)
        if screen and screen != self.scr:
            self.scr = screen
            self.neck_edge = None
            self.neck_s.snap(0)
            self.drips.clear()
            # 不让弹簧穿过不同 DPI 的屏幕之间没有逻辑坐标的区域。
            self.fx.snap(target.x())
            self.fy.snap(target.y())
        return target

    def _end_drag(self):
        QtWidgets.QApplication.restoreOverrideCursor()
        c = self._drag_target()
        R = self._avail()
        w, h = self.sw.target, self.sh.target
        body = QtCore.QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
        gaps = {
            "top": body.top() - R.top(),
            "bottom": R.bottom() + 1 - body.bottom(),
            "left": body.left() - R.left(),
            "right": R.right() + 1 - body.right(),
        }
        # 横向的边更"吸"一点（胶囊横放时贴左右边比较少见）
        weights = {"top": 1.0, "bottom": 1.0, "left": 1.35, "right": 1.35}
        edge = min(gaps, key=lambda k: gaps[k] * weights[k])
        self.edge = edge
        horiz = edge in ("top", "bottom")
        along0 = c.x() if horiz else c.y()
        v_along = self.fx.v if horiz else self.fy.v
        # 速度投影：朝边缘运动 => gap 减小
        v_toward = (-self.fy.v if edge == "top" else self.fy.v if edge == "bottom"
                    else -self.fx.v if edge == "left" else self.fx.v)
        # 目标按松手点选边，但动画从上一帧的真实位置和速度接管。
        self.along.snap(self.fx.x if horiz else self.fy.x)
        self.along.v = clamp(v_along, -900, 900)
        lo, hi = self._along_range(edge, w, h)
        self.along.to(clamp(along0, lo, hi), 340, 0.86)
        live_body = QtCore.QRectF(self.fx.x - self.sw.x / 2, self.fy.x - self.sh.x / 2,
                                  self.sw.x, self.sh.x)
        self.gap.snap(max(-4.0, self._gap_to(edge, live_body, self._line(edge))))
        self.gap.v = clamp(-v_toward, -1250, 550)
        self.gap.to(0, *Motion.DOCK)
        self.mode = "snap"
        if self.neck_edge and self.neck_edge != edge:
            self._break_neck()
        self._kick()

    def _break_neck(self):
        if not self.neck_edge:
            return
        e = self.neck_edge
        horiz = e in ("top", "bottom")
        c = self.body.center() + QtCore.QPointF(self._win_origin)
        s = Spring(7.5, 160, 0.45, 0.05)
        s.to(0)
        self.drips.append({"edge": e, "line": self._line(e), "c": c.x() if horiz else c.y(), "r": s})
        self.neck_edge = None
        self.neck_s.snap(0)

    # ================================================================ 每帧
    def _kick(self):
        if self._fs_hidden:
            return
        if self.timer.interval() != Motion.FRAME_MS and (self.is_animating() or not Motion.reduced):
            self.timer.setInterval(Motion.FRAME_MS)
        if not self.timer.isActive():
            self._last = time.perf_counter()
            self.timer.start()

    def _needs_frames(self) -> bool:
        if self.mode != "anchored" or self.drips or self._bd_prev is not None:
            return True
        if not Motion.reduced and getattr(self.compact, "privacy", None):
            return True
        if not Motion.reduced and getattr(self, "_privacy_flash_on", False):
            return True
        if getattr(self, "_privacy_flash_has", False):
            if time.perf_counter() - getattr(self, "_privacy_flash_t", 0.0) < PRIVACY_FLASH_FADE:
                return True
        for s in (self.sw, self.sh, self.content_a, self.neck_s):
            if not s.rest:
                return True
        if self._reveal_effect is not None:
            return True
        if not self.expanded and not self._fs_hidden and not self.edge_strip:
            return True                  # 收起态：常态动画（圆角呼吸 + 边缘流光）持续运行
        return False

    def is_animating(self) -> bool:
        """展开/切换动画进行中（供后台轮询避让，避免抢 GIL 导致掉帧）。"""
        return (self.mode != "anchored" or not self.sw.rest or not self.sh.rest
                or not self.content_a.rest or self._reveal_effect is not None)

    def _tick(self):
        now = time.perf_counter()
        dt = max(0.0, now - self._last)
        self._last = now

        if self.mode == "drag":
            if not (user32.GetAsyncKeyState(0x01) & 0x8000):
                self._end_drag()
            else:
                cp = self._drag_target()
                self.fx.to(cp.x())
                self.fy.to(cp.y())
        inline_mode = cfg.get('orbit.mode', 'auto') == 'auto'
        pointer = QtCore.QPointF(QtGui.QCursor.pos() - self._win_origin)
        if inline_mode:
            region = self.orbit.layout(self, dt, pointer)
        if not self.expanded:
            cw, ch = self.target_size()
            if abs(self.sw.target - cw) > 0.5 or abs(self.sh.target - ch) > 0.5:
                # 歌词提前扩展，收窄时稍慢；不改变其他形态的响应速度。
                tuning = Motion.CLOSE
                if self.compact.reading and self.content_a.rest:
                    tuning = (460, 1.) if cw > self.sw.x else (360, 1.)
                elif self.compact.mode() == "media" and self.compact.lyrics and self.content_a.rest:
                    tuning = (484, 1.) if cw > self.sw.x else (225, 1.)
                self.sw.glide(cw, tuning)
                self.sh.glide(ch, Motion.CLOSE)
        for spring in (self.sw, self.sh, self.fx, self.fy, self.along, self.gap, self.neck_s,
                       self.content_a, self.poke):
            spring.step(dt)
        # 已进入亚像素尾段时收束，避免几百毫秒无感的全层合成。
        for size in (self.sw, self.sh):
            if abs(size.x - size.target) < 0.5 and abs(size.v) < 12:
                size.snap(size.target)
        if self._page_effect is not None:
            self._page_t = 1.0 if Motion.reduced else min(1.0, self._page_t + dt / Motion.PAGE_S)
            if self._page_t >= 1.0:
                self._finish_page_effect()
        if self._reveal_effect is not None:
            if not self.expanded and self.content_a.x <= 0.012:
                self._hide_panel()
            elif self.expanded and self.sw.rest and self.sh.rest and self._page_effect is None:
                self.content_a.snap(1.0)
                self._panel_input(True)
                self._remove_effect()
                if not self._show_timer.isActive():
                    self.stack.currentWidget().on_settled()
        if abs(self.poke.x) > 0.01 or self.poke.target:
            if self._poke_sm.isNull():
                self._poke_sm = QtCore.QPointF(self._poke_pt)
            self._poke_sm += (self._poke_pt - self._poke_sm) * (1.0 - math.exp(-22 * dt))
        if not self.expanded:
            # 小形象看向光标；靠近时开心
            c = self.body.center() + QtCore.QPointF(self._win_origin)
            rel = QtCore.QPointF(QtGui.QCursor.pos()) - c
            self.compact.look = rel
            self.compact.near = abs(rel.x()) < self.body.width() / 2 + 40 and abs(rel.y()) < self.body.height() / 2 + 40
            self.compact.fx.step(self.compact, dt)
        for d in self.drips:
            d["r"].step(dt)
        self.drips = [d for d in self.drips if not (d["r"].rest or d["r"].x < 0.3 and d["r"].v < 0)]

        if self.mode == "snap" and self.along.rest and self.gap.rest:
            self.mode = "anchored"
            self._place_nav()
            if self.pinned():
                QtCore.QTimer.singleShot(80, self.expand)
            R = self._avail()
            horiz = self.edge in ("top", "bottom")
            self.pos_frac = clamp(((self.along.x - R.left()) / R.width()) if horiz
                                  else ((self.along.x - R.top()) / R.height()), 0, 1)
            cfg.set("island.edge", self.edge, save=False)
            cfg.set("island.pos", round(self.pos_frac, 4), save=False)
            screens = QtGui.QGuiApplication.screens()
            cfg.set("island.screen_name", self.scr.name(), save=False)
            cfg.set("island.screen", screens.index(self.scr) if self.scr in screens else 0)
            self.neck_edge = self.edge
            self.neck_s.to(1)

        self._update_geometry()
        if not inline_mode:
            region = self.orbit.layout(self, dt, pointer)
        if self._signal_keyboard and self.orbit.inline.fx.focus is None:
            self._end_signal_keys()
        if not region.isEmpty():
            self.update(region)
        if not self._needs_frames() and self.mode == "anchored":
            self.timer.stop()
            self.timer.setInterval(Motion.FRAME_MS)
        else:
            idle = (self.mode == "anchored" and not self.expanded and self.sw.rest and self.sh.rest
                    and self.poke.rest and not self.compact.busy())
            interval = Motion.FRAME_MS
            if not self.is_animating() and self.poke.rest and not self.orbit.moving:
                interval = self.compact.fx.frame_ms(idle, pet=self.compact.mode() == 'pet' or self.compact.pet_rect is not None)
            if self.timer.interval() != interval:
                self.timer.setInterval(interval)

    # ================================================================ 形状计算
    def _nearest_edge(self, body: QtCore.QRectF) -> tuple[str, float]:
        R = self._avail()
        gaps = {
            "top": body.top() - R.top(),
            "bottom": R.bottom() + 1 - body.bottom(),
            "left": body.left() - R.left(),
            "right": R.right() + 1 - body.right(),
        }
        e = min(gaps, key=gaps.get)
        return e, gaps[e]

    @staticmethod
    def _gap_to(edge: str, body: QtCore.QRectF, line: float) -> float:
        return {"top": body.top() - line, "bottom": line - body.bottom(),
                "left": body.left() - line, "right": line - body.right()}[edge]

    def _update_geometry(self, force: bool = False):
        strip = self.edge_strip and self.mode == "anchored" and not self.expanded
        w = max(STRIP_DEPTH if self.edge_strip else 40.0, self.sw.x)
        h = max(STRIP_DEPTH if self.edge_strip else 24.0, self.sh.x)
        vx = vy = 0.0
        squash = 0.0
        if self.mode == "anchored":
            pk = clamp(self.poke.x, -0.5, 1.2)
            if abs(pk) > 0.002 and not self.expanded and not strip:
                # 可穿透时被鼠标"按住"：整颗水滴朝屏幕边压扁、略微变宽，松开后带回弹
                if self.edge in ("top", "bottom"):
                    h, w = h * (1 - 0.16 * pk), w * (1 + 0.05 * pk)
                else:
                    w, h = w * (1 - 0.16 * pk), h * (1 + 0.05 * pk)
            a = self._anchor_along(w, h)
            gap = 8.0 * (1.0 - self.content_a.x) if self.shape == "capsule" and self.edge == "top" else 0.0
            c = self._center_on_edge(self.edge, a, gap, w, h)
            if strip and self.edge == "bottom":
                c.setY(c.y() - 1)
            elif strip and self.edge == "right":
                c.setX(c.x() - 1)
            self.neck_edge = self.edge
        elif self.mode == "snap":
            g = self.gap.x
            if g < 0:                       # 冲过边缘 -> 挤压
                squash = min(-g, 9.0, min(w, h) * 0.21)
                g = 0.0
            horiz = self.edge in ("top", "bottom")
            if horiz:
                h2 = max(h * 0.62, h - squash)
                w = w + squash * 1.1
                h = h2
            else:
                w2 = max(w * 0.62, w - squash)
                h = h + squash * 1.1
                w = w2
            c = self._center_on_edge(self.edge, self.along.x, g, w, h)
            va, vg = self.along.v, self.gap.v
            vx, vy = {"top": (va, vg), "bottom": (va, -vg), "left": (vg, va), "right": (-vg, va)}[self.edge]
            if self.neck_edge is None and g < JOIN:
                self.neck_edge = self.edge
                self.neck_s.snap(0)
                self.neck_s.to(1, *Motion.NECK)
        else:  # drag
            c = QtCore.QPointF(self.fx.x, self.fy.x)
            vx, vy = self.fx.v, self.fy.v
        body = QtCore.QRectF(c.x() - w / 2, c.y() - h / 2, w, h)

        if self.mode == "drag":
            if self.neck_edge:
                gn = self._gap_to(self.neck_edge, body, self._line(self.neck_edge))
                if gn > BREAK:
                    self._break_neck()
            if not self.neck_edge:
                e, g = self._nearest_edge(body)
                if g < JOIN:
                    self.neck_edge = e
                    self.neck_s.snap(0)
                    self.neck_s.to(1, *Motion.NECK)

        # ---- 窗口位置：让本体大致居中，并夹在屏幕内（避免跨屏缩放） ----
        sg = self.scr.geometry()
        if self.mode == "anchored":
            # 吸附时窗口贴住吸附边、位置固定：展开 / 收起 / 切页都不移动窗口
            # （移动分层窗口与重绘不是原子操作，会出现内容错位、没有玻璃底的帧）
            R = self._avail()
            line = self._line(self.edge)
            if self.edge in ("top", "bottom"):
                a = R.left() + self.pos_frac * R.width()
                cx_, cy_ = a, (line - 4 + WIN_H / 2) if self.edge == "top" else (line + 4 - WIN_H / 2)
            else:
                a = R.top() + self.pos_frac * R.height()
                cx_, cy_ = ((line - 4 + WIN_W / 2) if self.edge == "left" else (line + 4 - WIN_W / 2)), a
            wx = int(clamp(round(cx_ - WIN_W / 2), sg.left(), max(sg.left(), sg.right() + 1 - WIN_W)))
            wy = int(clamp(round(cy_ - WIN_H / 2), sg.top(), max(sg.top(), sg.bottom() + 1 - WIN_H)))
        else:
            wx = int(clamp(round(c.x() - WIN_W / 2), sg.left(), max(sg.left(), sg.right() + 1 - WIN_W)))
            wy = int(clamp(round(c.y() - WIN_H / 2), sg.top(), max(sg.top(), sg.bottom() + 1 - WIN_H)))
        origin = QtCore.QPoint(wx, wy)
        if origin != self._win_origin or force:
            self._win_origin = origin
            self.move(origin)
        off = QtCore.QPointF(-wx, -wy)
        lbody = header = body.translated(off)
        if not self.expanded and self.mode == 'anchored' and not strip and (self.orbit.inline.primary or self.orbit.meter.kind):
            available = self._avail().translated(off).intersected(QtCore.QRectF(self.rect()))
            lbody = self.orbit.inline.outline(header, self.edge, available)
            lbody = self.orbit.meter.attach(lbody,self.orbit.inline.above,available)
            if lbody != header:
                h = lbody.height()
                body = lbody.translated(-off)

        # ---- 半径 ----
        radius = theme.studio('radius', UI.PANEL_RADIUS)
        base_r = min(h / 2, w / 2, radius)
        if self.expanded or h > 60:
            base_r = min(radius, h / 2, w / 2)
        t_now = time.perf_counter() - self._t0
        fillet = FILLET
        if self.mode == "anchored" and not self.expanded and self.compact.fx.on("breath"):
            fillet *= 1.0 + 0.046 * math.sin(t_now*.78+.4*math.sin(t_now*.25))            # 常态：圆角轻微"呼吸"
        if not self.expanded:
            # 收起态保留很轻的速度形变；展开过程不再由速度拉扯边缘，避免“得瑟/颤抖”
            fillet += min(1.6, (abs(self.sw.v) + abs(self.sh.v)) * 0.0025)

        path = QtGui.QPainterPath()
        neck = None
        gap_n = 0.0
        if self.neck_edge and not strip:
            ne = self.neck_edge
            line = self._line(ne)
            gap_n = max(0.0, self._gap_to(ne, body, line))
            t = clamp(gap_n / BREAK, 0, 1)
            corner_r = base_r * smooth(t * 1.8)
            corner_r = lerp(base_r, corner_r, self.neck_s.x)
            radii = tuple(corner_r if flag else base_r for flag in edge_corners(ne))
            horiz = ne in ("top", "bottom")
            along_c = body.center().x() if horiz else body.center().y()
            length = w if horiz else h
            lline = line + (-wy if horiz else -wx)
            neck = neck_path(ne, lline, along_c + (-wx if horiz else -wy), length, gap_n, t,
                             self.neck_s.x, fillet, corner_r)
        else:
            radii = (base_r,) * 4

        speed = math.hypot(vx, vy)
        playing_wave = (self.compact.fx.on("music") and self.mode == "anchored" and not strip and not self.expanded and self.compact.mode() == "media"
                        and self.compact.playing() and self.compact.fx.cover_style == "tide")
        poking = self.mode == "anchored" and not strip and abs(self.poke.x) > 0.01
        if not Motion.reduced and (speed > 30 or playing_wave or poking):
            pts = body_points(lbody, radii, 4.0)
            wave = None
            poke_params = None
            if poking:
                # 按压：沿"远离屏幕边"的方向整体位移（不是沿中心放射方向），外侧半边（含两端圆角）都参与
                ppt = self._poke_sm - QtCore.QPointF(wx, wy)
                amp = clamp(self.poke.x, -0.6, 1.2) * 8.0
                farv = {"top": (0, 1), "bottom": (0, -1), "left": (1, 0), "right": (-1, 0)}[self.edge]
                horiz = farv[0] == 0
                c_u = lbody.center().x() if horiz else lbody.center().y()
                half = max(20.0, (lbody.width() if horiz else lbody.height()) / 2)
                depth = lbody.height() if horiz else lbody.width()
                u0 = clamp((ppt.x() if horiz else ppt.y()), c_u - half, c_u + half)
                sig = half * 0.5
                near_line = {"top": lbody.top(), "bottom": lbody.bottom(), "left": lbody.left(), "right": lbody.right()}[self.edge]
                poke_params = (amp, farv, horiz, u0, sig, near_line, depth)
            else:
                poke_params = None
            if playing_wave:
                pk = self.compact.fx.energy
                far = {"top": (0, 1), "bottom": (0, -1), "left": (1, 0), "right": (-1, 0)}[self.edge]
                tt = t_now

                prev = wave

                def wave(px, py, nx, ny, pk=pk, far=far, tt=tt, prev=prev):
                    extra = prev(px, py, nx, ny) if prev else 0.0
                    wgt = max(0.0, nx * far[0] + ny * far[1])
                    if wgt < 0.3:
                        return extra
                    u = px if far[0] == 0 else py
                    return extra + pk * .76 * wgt * wgt * math.sin(u * 0.09 - tt * 7.0)
            pts = deform(pts, lbody.center().x(), lbody.center().y(), vx, vy,
                         min(w, h) / 2 + 12, wave)
            if poke_params is not None:
                amp, farv, horiz, u0, sig, near_line, depth = poke_params
                out = []
                for px, py in pts:
                    v = abs((py if horiz else px) - near_line)          # 离屏幕边的距离
                    wgt = clamp((v - depth * 0.3) / (depth * 0.7), 0.0, 1.0)
                    if wgt > 0:
                        d = ((px if horiz else py) - u0) / sig
                        g = math.exp(-0.5 * d * d)
                        disp = amp * wgt * wgt * (-g + 0.35 * (1.0 - g))   # 光标处凹进，其余略鼓（体积守恒）
                        px += farv[0] * disp
                        py += farv[1] * disp
                    out.append((px, py))
                pts = out
            body_p = poly_path(pts)
        else:
            body_p = body_path(lbody, radii)
        path = body_p
        if neck is not None and not neck.isEmpty():
            path = path.united(neck)
        for d in self.drips:
            e = d["edge"]
            horiz = e in ("top", "bottom")
            lline = d["line"] + (-wy if horiz else -wx)
            dp = drip_path(e, lline, d["c"] + (-wx if horiz else -wy), max(0.0, d["r"].x))
            if not dp.isEmpty():
                path = path.united(dp)
        path.setFillRule(Qt.FillRule.WindingFill)

        old = self.path.boundingRect().toAlignedRect()
        self.path = path
        self.body = header
        new = path.boundingRect().toAlignedRect()
        dirty = old.united(new).adjusted(-16, -16, 16, 16)

        if (self.expanded and self._reveal_effect is not None and self.content_a.rest
                and self.edge in ("left", "right")):
            # 侧边的高度变化以中心展开。仅移动父层，不改变布局尺寸或各槽位。
            self.content.move(self.content.x(), round(lbody.top()))
        if self.expanded and (force or self._reveal_effect is None):
            cr = self._content_rect(*self.expanded_size())
            if cr != self.content.geometry():
                self.content.setGeometry(cr)

        if self._reveal_effect is not None:
            self._apply_reveal_effect()
        self._request_backdrop()
        self.update(dirty)

    def _content_rect(self, tw, th):
        c = self._center_on_edge(self.edge, self._anchor_along(tw, th), 0, tw, th)
        c -= QtCore.QPointF(self._win_origin)
        return QtCore.QRect(round(c.x() - tw / 2), round(c.y() - th / 2), round(tw), round(th))

    def _place_nav(self):
        """吸附在屏幕底边时，导航栏放到面板最下方（靠近吸附边），其余位置放在最上方。"""
        bottom = self.edge == "bottom"
        if bottom == self._nav_bottom:
            return
        self._nav_bottom = bottom
        lay = self._content_lay
        lay.removeWidget(self.nav)
        lay.removeWidget(self.page_view)
        if bottom:
            lay.setContentsMargins(PAD, PAD, PAD, PAD - 2)
            lay.addWidget(self.page_view, 1)
            lay.addWidget(self.nav)
        else:
            lay.setContentsMargins(PAD, PAD - 2, PAD, PAD)
            lay.addWidget(self.nav)
            lay.addWidget(self.page_view, 1)

    def _request_backdrop(self):
        if not self.backdrop.enabled or self._fs_hidden:
            return
        if self.mode == "anchored" and self._reveal_effect is not None and self.backdrop.tiny is not None:
            return
        moving = self.mode != "anchored" or not (self.sw.rest and self.sh.rest)
        if self.mode == "anchored":
            tw, th = self.target_size()
            tc = self._center_on_edge(self.edge, self._anchor_along(tw, th), 0, tw, th)
            g = QtCore.QRectF(tc.x() - tw / 2, tc.y() - th / 2, tw, th).toAlignedRect()
            if not self.expanded:
                # 收起时也预先截取展开尺寸的背景：打开的第一帧就有正确的玻璃，不会闪
                ew, eh = self.expanded_size()
                ec = self._center_on_edge(self.edge, self._anchor_along(ew, eh), 0, ew, eh)
                g = g.united(QtCore.QRectF(ec.x() - ew / 2, ec.y() - eh / 2, ew, eh).toAlignedRect())
            if not (self.sw.rest and self.sh.rest):
                g = g.united(self.body.toAlignedRect().translated(self._win_origin))
            pad = 40                      # 覆盖两侧表面张力圆角
        else:
            g = self.path.boundingRect().toAlignedRect().translated(self._win_origin)
            pad = 90
        g = g.adjusted(-pad, -pad, pad, pad)
        q = 16                            # 对齐网格：区域不随轮廓的细微变化而抖动
        x0, y0 = (g.left() // q) * q, (g.top() // q) * q
        x1, y1 = -((-(g.right() + 1)) // q) * q, -((-(g.bottom() + 1)) // q) * q
        g = QtCore.QRect(x0, y0, x1 - x0, y1 - y0)
        if moving and self.mode == "anchored":
            # 贴边时已经预取了目标区域，过渡期间复用模糊底图。
            interval = 0.5
        elif moving:
            interval = 1 / 40
        else:
            fps = max(2.0, float(cfg.get("island.blur_fps", 10)))
            interval = 1 / (fps if self.expanded else min(fps, 3.0))   # 收起静止时身后画面变化不敏感
        need = self.path.boundingRect().toAlignedRect().translated(self._win_origin).intersected(self.scr.geometry())
        self.backdrop.request(self.scr, g, interval, urgent=not self.backdrop.covers(need))

    def _on_backdrop(self, changed: bool):
        if not self.backdrop.enabled or self.backdrop.tiny is None:
            return
        theme.feed_luminance(self.backdrop.luminance)
        if not changed:
            return
        if not Motion.reduced and self._bd_shown is not None and self._bd_shown[0] is not self.backdrop.state[0]:
            self._bd_prev = self._bd_shown            # 旧背景淡出、新背景淡入
            self._bd_fade_t0 = time.perf_counter()
        self._kick()

    # ================================================================ 绘制
    def paintEvent(self, e):
        started = time.perf_counter()
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        path = self.path
        if path.isEmpty():
            return
        if self.presence.paint(p):
            p.end()
            self.metrics.rendered(started,False)
            return
        if self.edge_strip and not self.expanded and self.mode == "anchored" and min(
                self.body.width(), self.body.height()) <= STRIP_DEPTH:
            p.fillPath(path, theme.accent)
            self._bd_prev = None
            return
        # 1) 柔和阴影（几层半透明描边，廉价近似）
        fx = self.compact.fx
        compact = not self.expanded and not self.edge_strip and self.mode == 'anchored'
        media = compact and self.compact.mode() == 'media' and bool(self.compact.media.get('title'))
        floating = compact and self.shape == 'capsule' and fx.on('glass')
        depth = clamp(self.body.width()/450, .5, 1.)*(1-.54*max(0., self.poke.x)) if floating else 0.
        sp = path.translated(0, 1.5+depth*2.2)
        shadows = ((16+depth*3, 6), (9, 12), (5, 14), (2, 20)) if floating else ((14, 5), (8, 9), (4, 14))
        if media:
            shadows = ((9., 6), (4., 8))
        for wdt, a in shadows:
            p.strokePath(sp, QtGui.QPen(QtGui.QColor(0, 0, 0, a), wdt))
        if compact and not self.orbit.inline.primary:
            self.orbit.paint(p, self)
        self._paint_glass(p, path)
        bb = self.body
        if compact and self.content_a.x < .1:
            fx.surface(p, path, bb, self.backdrop.brush_for(self.backdrop.state, self._win_origin), self.compact)
        if compact:
            ui, meter=self.orbit.inline,self.orbit.meter
            if ui.primary or meter.kind:
                tint=ui.handoff.color(ui._now,ui.primary.color) if ui.primary else (
                    theme.status('warning') if meter.kind=='brightness' else theme.accent_text())
                veil(p,path,bb,ui.sheet.united(meter.rect),ui.above,tint,
                     fx.pointer if ui.animate and fx.on('refraction') else None,ui.hover)
        # 4) 轮廓：外侧极淡暗线 + 内侧高光边
        if not media:
            p.strokePath(path, QtGui.QPen(theme.outline(), 1.6))
        rg = QtGui.QLinearGradient(0, bb.top(), 0, bb.bottom())
        rg.setColorAt(0, theme.text(.23) if media else theme.rim_top())
        rg.setColorAt(1, theme.text(.12) if media else theme.rim_bottom())
        p.strokePath(path, QtGui.QPen(QtGui.QBrush(rg), .85 if media else 1.))
        now = time.perf_counter()
        privacy = getattr(self.compact, "privacy", None)
        style=cfg.get('privacy.style','halo')
        flash_on = bool(privacy) and cfg.get("privacy.flash", True) and style=='strong'
        if style!='strong':
            self._privacy_flash_has=self._privacy_flash_on=False
        if flash_on:
            cam = any((x.get("kind") in ("cam", "webcam")) for x in privacy)
            screen = any((x.get("kind") == "screen") for x in privacy)
            self._privacy_flash_col = (QtGui.QColor(255, 59, 48) if cam else
                                       (QtGui.QColor(174, 124, 255) if screen else QtGui.QColor(255, 159, 10)))
            self._privacy_flash_on = True
            self._privacy_flash_has = True
            self._privacy_flash_t = now
        if flash_on or (self._privacy_flash_has
                        and (now - self._privacy_flash_t) < PRIVACY_FLASH_FADE):
            if not flash_on and self._privacy_flash_on:
                # 隐私设备刚结束：从当前强度开始平滑渐隐
                self._privacy_flash_on = False
                self._privacy_flash_t = now
            k = 1.0 if flash_on else max(0.0, 1.0 - (now - self._privacy_flash_t) / PRIVACY_FLASH_FADE)
            k = k * k * (3.0 - 2.0 * k)
            pulse = 0.55 if Motion.reduced else 0.5 + 0.5 * math.sin((now - self._t0) * 6.5)
            base = self._privacy_flash_col
            col = QtGui.QColor(base.red(), base.green(), base.blue(), int((130 + 115 * pulse) * k))
            p.setPen(QtGui.QPen(col, 1.0 + (1.0 + 1.5 * pulse) * k))
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            if not flash_on and k <= 0.001:
                self._privacy_flash_has = False
        elif self._privacy_flash_has:
            self._privacy_flash_has = False
        self._paint_rest(p, path, bb)
        self.metrics.rendered(started, self.is_animating())

    def _paint_glass(self, p: QtGui.QPainter, path: QtGui.QPainterPath, crossfade: bool = True):
        """毛玻璃底 + 色调 + 光泽（灵动岛本体与内容渐显面纱共用）。"""
        base_opacity = p.opacity()
        try:
            glass_op = max(0.25, min(1.0, float(cfg.get("island.glass_opacity", 1.0))))
            if cfg.get('public.solid'):glass_op=1.
            elif getattr(self.page_by_key.get('studio'),'previewing',False):glass_op=theme.studio('opacity',glass_op*100.)/100.
        except Exception:
            glass_op = 1.0
        # 2) 毛玻璃底（新截图与上一张交叉淡入，避免跳变）
        state = self.backdrop.state
        br = self.backdrop.brush_for(state, self._win_origin)
        shift = self.compact.fx.parallax
        if br is not None and not self.expanded and self.mode == 'anchored' and shift.manhattanLength() > .02:
            br = QtGui.QBrush(br)
            br.setTransform(br.transform()*QtGui.QTransform.fromTranslate(-2.2*shift.x(), -1.3*shift.y()))
        fade = (time.perf_counter() - self._bd_fade_t0) / 0.25 if self._bd_prev is not None else 1.0
        if fade < 1.0:
            prev = self.backdrop.brush_for(self._bd_prev, self._win_origin)
            if prev is not None:
                if glass_op < 0.999:
                    # 半透明时不能把旧/新背景分别以 glass_op 叠加到透明画布上：
                    # SourceOver 会让总 alpha 在交叉淡入期间从 glass_op 涨到接近 2*glass_op，
                    # 每次背景刷新形成一次亮度/透明度脉冲（肉眼就是一闪一闪）。
                    # 先在离屏缓冲里以完整 alpha 混合新旧背景，再整体按 glass_op 绘制。
                    old_img = self._bd_prev[0] if self._bd_prev else None
                    new_img = state[0] if state else None
                    if (old_img is not None and new_img is not None
                            and self._bd_prev[1] == state[1]
                            and old_img.size() == new_img.size()):
                        tmp = QtGui.QImage(old_img.size(), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
                        tmp.fill(QtCore.Qt.GlobalColor.transparent)
                        tp = QtGui.QPainter(tmp)
                        tp.drawImage(0, 0, old_img)
                        tp.setOpacity(max(0.0, min(1.0, fade)))
                        tp.drawImage(0, 0, new_img)
                        tp.end()
                        tb = QtGui.QBrush(tmp)
                        tr = QtGui.QTransform()
                        tr.translate(state[1].x() - self._win_origin.x(), state[1].y() - self._win_origin.y())
                        tr.scale(state[1].width() / tmp.width(), state[1].height() / tmp.height())
                        tb.setTransform(tr)
                        p.setOpacity(base_opacity * glass_op)
                        p.fillPath(path, tb)
                        p.setOpacity(base_opacity)
                    elif br is not None:
                        # 拖动/区域变化时新旧背景坐标不同，直接只画新背景，保持 alpha 恒定
                        p.setOpacity(base_opacity * glass_op)
                        p.fillPath(path, br)
                        p.setOpacity(base_opacity)
                else:
                    p.setOpacity(base_opacity * glass_op)
                    p.fillPath(path, prev)
                    p.setOpacity(base_opacity)
                    if br is not None:
                        p.setOpacity(base_opacity * glass_op * max(0.0, fade))
                        p.fillPath(path, br)
                        p.setOpacity(base_opacity)
            elif br is not None:
                p.setOpacity(base_opacity * glass_op)
                p.fillPath(path, br)
                p.setOpacity(base_opacity)
        else:
            if crossfade:
                self._bd_prev = None
            if br is not None:
                p.setOpacity(base_opacity * glass_op)
                p.fillPath(path, br)
                p.setOpacity(base_opacity)
            else:
                p.setOpacity(base_opacity * glass_op)
                # 不捕获桌面时用主题本身的双层染色。保持不透明度恒定，不反馈远端旧帧。
                base = QtGui.QLinearGradient(self.body.topLeft(),self.body.bottomRight())
                base.setColorAt(0., QtGui.QColor(*theme.pal['tint'][:3]))
                base.setColorAt(1., QtGui.QColor(*theme.pal['tint2'][:3]))
                p.fillPath(path, base)
                p.setOpacity(base_opacity)
        if crossfade:
            self._bd_shown = state
        # 透过桌面时保留明暗保护；单层环境光代替每层重复的白色高光。
        p.setOpacity(base_opacity * glass_op)
        p.fillPath(path, theme.tint_brush(self.body))
        p.setOpacity(base_opacity)
        p.fillPath(path, theme.readability_veil(glass_op))
        p.fillPath(path, theme.ambient_brush(self.body))
        if self.body.height() > 110:
            # 低对比度的海平线折射，和主题预览同一组曲线。收起态不增加绘制负担。
            p.save()
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            p.translate(self.body.topLeft())
            w, h = self.body.width(), self.body.height()
            depth = min(120.0, h * 0.28)
            for j in range(2):
                y = h - depth * (0.62 - j * 0.24)
                wave = QtGui.QPainterPath(QtCore.QPointF(0, y))
                wave.cubicTo(0.22*w, y - depth*0.56, 0.43*w, y + depth*0.58, w, y - depth*0.14)
                wave.lineTo(w, h)
                wave.lineTo(0, h)
                wave.closeSubpath()
                color = QtGui.QColor(theme.pal["glow"])
                color.setAlphaF((0.052 + j * 0.018) * smooth((h - 110) / 120))
                p.fillPath(wave, color)
            p.restore()
        p.setOpacity(base_opacity)

    def _paint_rest(self, p: QtGui.QPainter, path: QtGui.QPainterPath, bb: QtCore.QRectF):
        # 5) 常态动画：沿边缘缓慢游走的流光
        t = time.perf_counter() - self._t0
        if not self.expanded and self.compact.mode() != "media" and self.compact.fx.on("breath"):
            ph = (math.sin(t * 0.55) * 0.5 + 0.5)
            far_y = bb.bottom() if self.edge != "bottom" else bb.top()
            pt = QtCore.QPointF(bb.left() + bb.width() * ph, far_y)
            if self.edge in ("left", "right"):
                pt = QtCore.QPointF(bb.right() if self.edge == "left" else bb.left(), bb.top() + bb.height() * ph)
            rad = QtGui.QRadialGradient(pt, max(60.0, bb.width() * 0.35))
            rad.setColorAt(0, QtGui.QColor(255, 255, 255, 80 if not theme.dark else 55))
            rad.setColorAt(1, QtGui.QColor(255, 255, 255, 0))
            p.strokePath(path, QtGui.QPen(QtGui.QBrush(rad), 1.0))
        # 6) 收起状态内容
        compact_alpha = 1.0 - smooth(self.content_a.x / 0.13)
        if self.presence.active:
            compact_alpha *= self.presence.reveal(p)
        elif self.presence.handoff and self._page_key == 'welcome' and self.content_a.x <= 0:
            # Between the final intro frame and the first spring tick keep the shared face, not the clock.
            center = bb.center()
            self.compact.pet.paint(p, center.x(), center.y(), 1., 1., self.compact.look, self.compact.near)
            compact_alpha = 0.
        if self._reveal_effect is not None and (self._reveal_effect.pilot is not None or self._reveal_effect.artwork is not None):
            compact_alpha = 0.
        if compact_alpha > 0.01 and (not self.edge_strip or self.mode == "drag"):
            if self.content_a.x > 0.001 and self.mode == "anchored":
                # 收束期间始终以胶囊自身的尺寸排版，不把时钟拉到面板尺度。
                cw, ch = self.compact.size_hint()
                anchor = _edge_anchor(self.edge, bb)
                bb = QtCore.QRectF(0, 0, min(cw, bb.width()), min(ch, bb.height()))
                bb.translate(anchor - _edge_anchor(self.edge, bb))
            pk = clamp(self.poke.x, -0.5, 1.2) if (self.mode == "anchored" and not self.expanded) else 0.0
            _horiz = self.edge in ("top", "bottom")
            _cu = bb.center().x() if _horiz else bb.center().y()
            _half = max(1.0, (bb.width() if _horiz else bb.height()) / 2)
            _pp = self._poke_sm - QtCore.QPointF(self._win_origin)
            _rel = clamp(((_pp.x() if _horiz else _pp.y()) - _cu) / _half, -1.0, 1.0) if pk > 0.005 else 0.0
            self.compact.press = (max(0.0, pk), _rel)
            horiz = self.edge in ("top", "bottom")
            self.compact.squash = ((1 + 0.05 * pk, 1 - 0.16 * pk) if horiz else (1 - 0.16 * pk, 1 + 0.05 * pk))
            p.save()
            p.setClipPath(path)               # 内容（含表情）不超出灵动岛
            self.compact.paint(p, bb, compact_alpha, self.peak_fn() if self.compact.mode() == "media" else 0.0)
            if not self.expanded and self.orbit.inline.primary:
                self.orbit.inline.paint_rows(p, bb)
            if not self.expanded:
                self.orbit.meter.paint(p)
            p.restore()
        p.end()

    # ================================================================ 鼠标
    def _inside(self, gp: QtCore.QPoint) -> bool:
        lp = QtCore.QPointF(gp - self._win_origin)
        if self.edge_strip and not self.expanded and self.mode == "anchored":
            return self.path.contains(lp + QtCore.QPointF(0.5, 0.5))
        if not self.expanded and self.orbit.hit(lp):
            return True
        if self.path.contains(lp):
            return True
        return self.body.adjusted(-4, -4, 4, 4).contains(lp)

    def _poll_hover(self):
        # 输入框的键盘焦点：切到别的窗口后立即释放，否则会一直保持展开
        if "focus" in self.locks and user32.GetForegroundWindow() != int(self.winId()):
            self._prev_fg = None
            self._signal_keyboard = False
            self.orbit.inline.fx.focus = None
            self.release_focus()
        if self._fs_hidden or self.mode != "anchored":
            self._hover_since = self._out_since = None
            return
        inside = self._inside(QtGui.QCursor.pos())
        now = time.monotonic()
        if self._await_leave and not self.expanded:
            if inside:return
            self._await_leave=False
        if self.expanded and self._page_key=='find':
            finder=self.stack.currentWidget()
            if hasattr(finder,'keyboard_until'):
                if inside:
                    finder.pointer_seen=True
                if 'focus' in self.locks and not inside and (finder.pointer_seen or now>=finder.keyboard_until):
                    if not self.locks.intersection(('menu','dialog')) and not finder.composing:
                        self.release_focus()
        if not self.expanded and not self.edge_strip and self.compact.fx.on("touch"):
            # 收起时（任何展开方式）：鼠标靠近就把水滴"挤"一下，离开后带回弹地恢复
            # 只有鼠标进入灵动岛范围才挤压；越靠近中心挤压越强（边缘处几乎不变形）。
            # 靠近但没碰到时只有表情变化（由小形象自己处理），不挤压。
            gp = QtCore.QPointF(QtGui.QCursor.pos())
            lp = gp - QtCore.QPointF(self._win_origin)
            b = self.body
            if b.contains(lp) and not self.orbit.inline.holds(lp) and not self.orbit.inline.reveal.target:
                nx = (lp.x() - b.center().x()) / max(1.0, b.width() / 2)
                ny = (lp.y() - b.center().y()) / max(1.0, b.height() / 2)
                depth = 1.0 - min(1.0, math.hypot(nx, ny))           # 0 = 边缘，1 = 中心
                target = depth ** 1.4
                self._poke_pt = gp
                if abs(self.poke.target - target) > 0.01:
                    self.poke.to(target, 410, 0.86)
                    self._kick()
            elif self.poke.target != 0.0:
                self.poke.to(0.0, 390, 0.64)          # 仅保留一次轻回弹
                self._kick()
        on_btn = inside and self._on_play_button(QtCore.QPointF(QtGui.QCursor.pos()) - QtCore.QPointF(self._win_origin))
        hv = 1.0 if on_btn and not self.passthrough() else 0.0
        if abs(self.compact.play_hover - hv) > 0.01:
            self.compact.play_hover += (hv - self.compact.play_hover) * 0.5
            self._kick()
        local = QtCore.QPointF(QtGui.QCursor.pos()) - QtCore.QPointF(self._win_origin)
        self.compact.work_hover = bool(not self.expanded and self.compact.work_rect and self.compact.work_rect.contains(local))
        if not self.expanded and (self._signal_keyboard or self.orbit.meter.drag or self.orbit.meter.rect.contains(local) or self.orbit.inline.holds(local) or self.orbit.inline.hover
                                  or self.orbit.inline.leave_at > now):
            self._hover_since = None
            return
        if inside and self._compact_link(local):
            self._hover_since = None
            return
        if on_btn and not self.expanded:
            self._hover_since = None              # 在播放键上停留不展开
            return
        if inside and self.passthrough() and not self.expanded:
            # 可穿透：收起态不响应悬停展开（只保留托盘/右键钩子）。
            # 已展开的页面/歌词保持可见，不能因为开启穿透被立即收起；
            # 展开态仍按正常鼠标位置体验，移开后按悬停规则收起。
            inside = False
            self._hover_since = None
            return
        if inside:
            self._out_since = None
            if not self.expanded and self.expand_mode() != "never":
                if self._hover_since is None:
                    self._hover_since = now
                elif (now - self._hover_since) * 1000 >= cfg.get("island.hover_expand_ms", 220) \
                        and not (user32.GetAsyncKeyState(0x01) & 0x8000):
                    self._hover_since = None
                    self.expand()
        else:
            self._hover_since = None
            if self.expanded:
                if self.locks or self.pinned():
                    self._out_since = None
                    return
                if self._out_since is None:
                    self._out_since = now
                elif (now - self._out_since) * 1000 >= cfg.get("island.collapse_delay_ms", 450):
                    self._out_since = None
                    self.collapse()

    def mousePressEvent(self, e):
        if not self._inside(e.globalPosition().toPoint()):
            e.ignore()
            return
        if e.button()==Qt.MouseButton.MiddleButton and self.orbit.inline.sheet.contains(e.position()):
            self.focus_signal()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            meter = self.orbit.meter
            if not self.expanded and meter.rect.contains(e.position()):
                self._press = None
                if meter.track.adjusted(-6,0,6,0).contains(e.position()):
                    meter.drag = True
                    meter.adjust(e.position(), self.meter_changed.emit)
                elif e.position().x()<meter.track.left() and meter.kind=='volume':
                    self.signal_action.emit('mute',None)
                return
            if not self.expanded and not self.orbit.hit(e.position()) and self.compact.fx.on('touch'):
                self.compact.fx.pulse((e.position().x()-self.body.x())/max(1., self.body.width()))
                self._poke_pt = e.globalPosition()
                self.poke.v += 9.
                self.compact.pet.tap()
                self._kick()
            self._press = e.position()
            self._pressed_link = self._compact_link(self._press)
            self._pressed_inline = self.orbit.inline.holds(self._press)
            self._pressed_badge = self.orbit.current if self._pressed_inline else None
            if self._pressed_inline and self._pressed_link:
                route,action=self._pressed_link
                self.orbit.inline.fx.press(action if route=='@action' else route, self._press)
                self._kick()
        elif e.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self.orbit.meter.drag:
            if not e.buttons() & Qt.MouseButton.LeftButton:
                self.orbit.meter.drag = False
                return
            self.orbit.meter.adjust(e.position(),self.meter_changed.emit)
            return
        # 按住并移动即开始拖动（不需要长按）；固定时不允许拖动
        if self._press is not None and (e.position() - self._press).manhattanLength() > Motion.DRAG_PX:
            if self._pressed_inline:
                self._press = None
                return
            if not self.draggable():
                self._press = None
                return
            self._press = None
            self.begin_drag(QtGui.QCursor.pos())

    def _compact_link(self, point):
        if self.expanded or self.edge_strip or self.expand_mode() == 'never':
            return None
        orbit_link = self.orbit.hit(point)
        if orbit_link:
            return orbit_link
        c = self.compact
        mode = c.mode()
        if (mode not in ('activity', 'subtitle') and c.jobs and c.work_rect is not None
                and c.work_rect.adjusted(-2, -4, 2, 4).contains(point)):
            return c.jobs[0].route if len(c.jobs) == 1 else ('home', 'tasks')
        if mode == 'media' and c.cover_rect is not None and c.cover_rect.adjusted(-3, -4, 3, 4).contains(point):
            if 'lyrics' in self.nav.keys():
                return ('lyrics', None)
        if 'weather' in self.nav.keys() and 'weather' in c.visible_modules() and c.weather_rect and c.weather_rect.contains(point):
            return ('weather', None)
        if mode == 'media' and not c.cover_rect and c.lyric_rect and c.lyric_rect.contains(point) and 'lyrics' in self.nav.keys():
            return ('lyrics', None)
        if mode == 'activity' and c.activity.get('target') in self.nav.keys():
            return (c.activity['target'], c.activity.get('item'))
        return None

    def _on_play_button(self, local: QtCore.QPointF) -> bool:
        if self.orbit.inline.holds(local):
            return False
        r = self.compact.play_rect
        return (not self.edge_strip and r is not None and not self.expanded and self.compact.mode() == "media"
                and r.adjusted(-6, -8, 6, 8).contains(local))

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.orbit.meter.drag:
            self.orbit.meter.drag = False
            self.orbit.meter.adjust(e.position(),self.meter_changed.emit)
            return
        self.orbit.inline.fx.release()
        if self._press is not None and self._pressed_inline and self._pressed_badge is not self.orbit.current:
            self._press = self._pressed_badge = None
            return
        self._pressed_badge = None
        if self._press is not None and self._on_play_button(e.position()) and self._on_play_button(self._press):
            self._press = None
            self.play_pause_requested.emit()
            return
        if self._press is not None and self._inside(e.globalPosition().toPoint()):
            link = self._compact_link(e.position())
            if link and link == self._pressed_link:
                if link[0] == '@action':
                    self._run_action(link[1])
                elif link[0] == '@next':
                    self._end_signal_keys()
                    self.orbit.next_notice()
                    self._kick()
                elif link[0] == '@close':
                    self.presence.stop_demo()
                    self._end_signal_keys()
                    self.orbit.dismiss()
                    self._kick()
                elif link[0] == '@privacy':
                    if self.compact.privacy:
                        self.show_privacy_notice(self.compact.privacy)
                elif link[0] == '@notice':
                    key, duration, args = link[1]
                    page = self.page_by_key.get('agents')
                    if (key == 'agent_notice' and 'agents' in self.nav.keys() and page is not None
                            and hasattr(page, 'has_turn') and page.has_turn(args[1])):
                        from .workfeed import task_key
                        self.follow('agents', task_key(args[1]))
                    else:
                        # 同一会话已开新一轮时，展示到达时的快照，不能跳到另一条结果。
                        self._show_notice(key, duration, *args, from_orbit=True)
                else:
                    self.follow(*link)
            elif not self._pressed_inline and not self.orbit.inline.holds(e.position()):
                self._single_click()
        self._press = None

    def _single_click(self):
        if self.mode == "anchored" and not self._fs_hidden and not self.expanded and self.expand_mode() != "never":
            self.expand()
            self.locks.add("click")
            self._click_hold.start()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._on_play_button(e.position()):
            self.play_pause_requested.emit()       # 快速连点播放键：当作第二次点击，不切换长关
            return
        # 双击不再切换展开方式。此前双击岛内任意位置会把 hover 切到 never（长关），
        # 用户在页面里双击文字/控件时经常误触，导致“展开方式自动变成长关”。
        # 展开方式现在只在 设置 → 外观 中主动修改。
        self._press = None

    # ---------------- 穿透模式 ----------------
    def passthrough(self) -> bool:
        return bool(cfg.get("island.passthrough", False))

    def set_passthrough(self, on: bool):
        cfg.set("island.passthrough", bool(on))
        self._apply_passthrough()
        self.passthrough_changed.emit(bool(on))

    def _apply_passthrough(self):
        """穿透 = 鼠标完全穿过（WS_EX_TRANSPARENT），只靠钩子响应右键。"""
        hwnd = int(self.winId())
        ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        on = self.passthrough()
        transparent = on
        ex = (ex | WS_EX_TRANSPARENT) if transparent else (ex & ~WS_EX_TRANSPARENT)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex)
        if self.isVisible():
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_FRAMECHANGED)
        if on:
            self._rhook.install()
        else:
            self._rhook.remove()

    def capture_visible(self) -> bool:
        return not bool(cfg.get("island.exclude_from_capture", False))

    def set_capture_visible(self, on: bool):
        cfg.set("island.exclude_from_capture", not on)
        self.apply_capture_mode()

    def apply_capture_mode(self):
        """窗口捕获策略只由主线程显式设置，绝不为抓取背景来回切换。"""
        exclude = not self.capture_visible()
        self.backdrop.enable(False)
        self._bd_shown = self._bd_prev = None
        self._bd_fade_t0 = 0.
        ok = exclude_from_capture(int(self.winId()), exclude)
        if exclude and ok and not self._fs_hidden and not cfg.get('public.remote',False):
            self.backdrop.enable(True)
            self._request_backdrop()
        for widget in getattr(getattr(self, 'hub', None), 'widgets', {}).values():
            exclude_from_capture(int(widget.winId()), exclude)
        self.update()

    def expand_mode(self) -> str:
        m = cfg.get("island.expand_mode")
        if m not in ("hover", "always", "never"):
            m = "always" if cfg.get("island.pinned", False) else "hover"
        return m

    def set_expand_mode(self, mode: str):
        """hover = 鼠标悬停展开、离开收起；always = 一直展开；never = 一直收起（悬停 / 单击都不展开）。"""
        if mode not in ("hover", "always", "never"):
            return
        cfg.set("island.expand_mode", mode, save=False)
        cfg.set("island.pinned", mode == "always")
        if mode == "always":
            self.expand()
        elif mode == "never":
            # 不立即收起：鼠标离开灵动岛后才收起（之后悬停 / 单击都不再展开）
            self.locks.discard("pin")
            if not self._inside(QtGui.QCursor.pos()):
                self.collapse()
        self.mode_changed.emit(mode)
        self.pin_changed.emit(mode == "always")

    def pinned(self) -> bool:
        return self.expand_mode() == "always"

    def set_pinned(self, on: bool):
        self.set_expand_mode("always" if on else "hover")
        return

    def _set_pinned_old(self, on: bool):
        """图钉：保持展开（不会因鼠标移开而收起），仍可拖动。"""
        cfg.set("island.pinned", bool(on))
        if on and not self.expanded:
            self.expand()
        self.pin_changed.emit(bool(on))

    def _wheel_delta(self, delta):
        if not self.expanded:
            step = self._wheel.feed(0, delta)
            if step:
                self.wheel_compact.emit(step)

    def wheelEvent(self, e):
        if not self.expanded:
            step = self._wheel.event(e)
            if step and self.orbit.meter.rect.contains(e.position()):
                self.orbit.meter.adjust(e.position(),self.meter_changed.emit,step)
            elif step:
                self.wheel_compact.emit(step)
            e.accept()
        else:
            e.ignore()

    # ================================================================ 焦点（输入框需要键盘）
    def focus_signal(self):
        ui=self.orbit.inline
        controls=ui.controls()
        if self.expanded or self.passthrough() or self.expand_mode()=='never' or not controls or ui.sheet.isEmpty():
            return
        self._signal_keyboard=True
        self.request_focus()
        self.setFocus(Qt.FocusReason.ShortcutFocusReason)
        ui.fx.focus=controls[0][1]
        self._kick()

    def _end_signal_keys(self):
        if self._signal_keyboard:
            self._signal_keyboard=False
            self.orbit.inline.fx.focus=None
            self.release_focus()

    def _signal_key(self,event):
        ui=self.orbit.inline
        if not self._signal_keyboard or self.expanded:
            return False
        keys=[key for _,key in ui.controls()]
        key=event.key()
        if not keys or ui.fx.focus not in keys:
            self._end_signal_keys()
            return False
        if key in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab,Qt.Key.Key_Left,Qt.Key.Key_Right):
            delta=-1 if key in (Qt.Key.Key_Backtab,Qt.Key.Key_Left) or event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            ui.fx.focus=keys[(keys.index(ui.fx.focus)+delta)%len(keys)]
        elif key in (Qt.Key.Key_Space,Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Escape):
            if event.isAutoRepeat():
                return True
            action='@close' if key==Qt.Key.Key_Escape else ui.fx.focus
            if action in keys:
                ui.fx.press(action,ui.controls()[keys.index(action)][0].center())
                ui.fx.release()
            if action in ('@next','@close'):
                self._end_signal_keys()
                if action=='@next':
                    self.orbit.next_notice()
                else:
                    self.orbit.dismiss()
                    ui.hover=False
            else:
                self._run_action(action)
        else:
            return False
        event.accept()
        self._kick()
        return True

    def event(self,e):
        if (e.type()==QtCore.QEvent.Type.KeyPress and getattr(self,'_signal_keyboard',False)
                and self._signal_key(e)):
            return True
        return super().event(e)

    def focus_navigation(self):
        if self.expanded and not self.passthrough():
            self.request_focus()
            target = self.stack.currentWidget().next if self._page_key == 'welcome' else self.nav
            target.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def dragEnterEvent(self,event):
        mime=event.mimeData()
        if not protected(self.compact.privacy) and (mime.hasUrls() or mime.hasImage() or mime.hasText()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.react('surprise')

    def dropEvent(self,event):
        from .floaters import dropped
        if dropped(self,event.mimeData()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def keyPressEvent(self, event):
        if self.expanded and event.modifiers()==Qt.KeyboardModifier.ControlModifier and Qt.Key.Key_1 <= event.key() <= Qt.Key.Key_9:
            visible = self.nav._visible(self.nav.width())
            index = event.key()-Qt.Key.Key_1
            if index<len(visible):
                self.follow(self.nav.keys()[visible[index]])
            return
        if (self.expanded and self._return_to and not self._notice_key and event.key() == Qt.Key.Key_Left
                and event.modifiers() == Qt.KeyboardModifier.AltModifier):
            self.go_back()
            return
        if event.key() == Qt.Key.Key_Escape and self.expanded:
            if self._notice_key:
                self._finish_notice()
            elif self._page_key=='welcome':
                self.stack.currentWidget().cancel()
            elif self._page_key=='find':
                self.close_finder()
            elif self.pinned():
                self.release_focus()
            else:
                self.collapse()
            return
        if event.key() == Qt.Key.Key_F6 and self.expanded:
            self.focus_navigation()
            return
        super().keyPressEvent(event)

    def request_focus(self):
        hwnd = int(self.winId())
        fg = user32.GetForegroundWindow()
        if fg and fg != hwnd:
            self._prev_fg = fg
        ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex & ~WS_EX_NOACTIVATE)
        cur = user32.GetCurrentThreadId() if hasattr(user32, "GetCurrentThreadId") else ctypes.windll.kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        if fg_tid and fg_tid != cur:
            user32.AttachThreadInput(cur, fg_tid, True)
        user32.SetForegroundWindow(hwnd)
        self.activateWindow()
        if fg_tid and fg_tid != cur:
            user32.AttachThreadInput(cur, fg_tid, False)
        self.locks.add("focus")

    def release_focus(self):
        if "focus" not in self.locks:
            return
        self.locks.discard("focus")
        hwnd = int(self.winId())
        ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE)
        fw = QtWidgets.QApplication.focusWidget()
        if fw is not None:
            fw.clearFocus()
        if self._prev_fg and user32.IsWindow(self._prev_fg):
            user32.SetForegroundWindow(self._prev_fg)
        self._prev_fg = None

    # ================================================================ 原生：热键、闪烁、样式
    def showEvent(self, e):
        super().showEvent(e)
        hwnd = int(self.winId())
        ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE)
        self.ensure_topmost()
        self.apply_capture_mode()
        if not self._shell_msg:
            self._shell_msg = user32.RegisterWindowMessageW("SHELLHOOK")
            user32.RegisterShellHookWindow(hwnd)
        if not self._registered_hotkeys and not self._hotkeys_attempted:
            self.presence.begin()
            self.register_hotkeys()
        self._apply_passthrough()
        if self.pinned():
            QtCore.QTimer.singleShot(600, self.expand)
        self.poll.start()
        self.topmost_watch.start()
        self.backdrop.start()
        self._kick()

    def ensure_topmost(self):
        """仅修复丢失的置顶样式，不与远控工具条争抢同层顺序。"""
        try:
            if not self.isVisible() or self._fs_hidden:
                return
            app = QtWidgets.QApplication
            if app.activePopupWidget() is not None:
                return
            modal = app.activeModalWidget()
            if modal is not None and modal.window() is not self:
                return
            hwnd = int(self.winId())
            if not hwnd:
                return
            ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
            if ex & WS_EX_TOPMOST:
                return
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
        except Exception:  # noqa: BLE001
            pass

    def register_hotkeys(self):
        self._hotkeys_attempted = True
        hwnd = int(self.winId())
        for hid in list(self._registered_hotkeys):
            user32.UnregisterHotKey(hwnd, hid)
        self._registered_hotkeys.clear()
        self.effective_hotkeys.clear()
        fallback = []
        for index, (name, spec) in enumerate((cfg.get("hotkeys") or {}).items()):
            self.effective_hotkeys[name] = ""
            hk = parse_hotkey(spec)
            if not hk:
                continue
            hid = 0xB000 + index
            if user32.RegisterHotKey(hwnd, hid, *hk):
                self._registered_hotkeys[hid] = name
                self.effective_hotkeys[name] = spec
            else:
                fallback.append((hid, name, "Ctrl+Shift+Alt+" + spec.split("+")[-1]))
        # 先注册全部首选组合，避免备用键抢占其他功能的首选键。
        for hid, name, spec in fallback:
            hk = parse_hotkey(spec)
            if hk and user32.RegisterHotKey(hwnd, hid, *hk):
                self._registered_hotkeys[hid] = name
                self.effective_hotkeys[name] = spec
        return self.effective_hotkeys.copy()

    def nativeEvent(self, etype, message):
        try:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0218 and msg.wParam == 0x8013:  # WM_POWERBROADCAST / PBT_POWERSETTINGCHANGE
                event = self.power_events.handle(msg.lParam)
                if event:
                    self.power_changed.emit(*event)
            elif msg.message == WM_HOTKEY:
                name = self._registered_hotkeys.get(int(msg.wParam))
                if name:
                    self.hotkey.emit(name)
                    return True, 0
            elif self._shell_msg and msg.message == self._shell_msg:
                if int(msg.wParam) == HSHELL_FLASH:
                    self.flash.emit(int(msg.lParam or 0))
        except Exception:  # noqa: BLE001
            pass
        return False, 0

    def set_fullscreen_hidden(self, hidden: bool):
        if hidden == self._fs_hidden:
            return
        self._fs_hidden = hidden
        if hidden:
            self._end_signal_keys()
            self.orbit.clear()
            self.backdrop.enable(False)
            self._bd_prev = self._bd_shown = None
            self.collapse()
            self.hide()
            self.timer.stop()
        else:
            self.show()
            self.ensure_topmost()
            # 固定展开时，hideEvent 会停掉首页小脸，但不会再次触发页面切换。
            if self.expanded and not self.is_animating():
                self.stack.currentWidget().on_settled()
            self._kick()

    def closeEvent(self, e):
        self.power_events.stop()
        hwnd = int(self.winId())
        for hid in self._registered_hotkeys:
            user32.UnregisterHotKey(hwnd, hid)
        try:
            user32.DeregisterShellHookWindow(hwnd)
        except Exception:  # noqa: BLE001
            pass
        self.backdrop.stop()
        self._rhook.remove()
        cfg.save()
        super().closeEvent(e)



_ = G
