# -*- coding: utf-8 -*-
"""LumaIsle · 初次登屿。 --preview never runs the installer or the installed application.

PySide6 liquid-glass installer window. The actual file extraction/uninstall logic
is delegated to the embedded Inno Setup core in silent mode.
"""

from __future__ import annotations

import ctypes
import mmap
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import uuid
from ctypes import wintypes
from math import exp, pi, sin
from pathlib import Path

from landing_art import (
    AA,
    C,
    H,
    P,
    Qt,
    R,
    Seascape,
    V,
    W,
    blob,
    clamp,
    color,
    ease,
    face,
    font,
    glow,
    grad,
    label,
    pen,
    rect,
    star,
    stroke,
)
from landing_art import Path as Shape
from PySide6 import QtCore, QtGui, QtWidgets

APP_VERSION = "2.0.0"
UNINSTALL_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{AC875173-B628-420D-9BD5-CE4CA81AF3F9}_is1"
)
CORE_NAME = f"lumaisle-{APP_VERSION}-windows-x64-setup.exe"


def resource_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    if (base / "payload" / CORE_NAME).exists():
        return base
    return Path(__file__).resolve().parents[1]


def core_installer() -> Path:
    base = resource_dir()
    for p in (base / "payload" / CORE_NAME, base / "dist" / CORE_NAME):
        if p.exists():
            return p
    raise FileNotFoundError(CORE_NAME)


def _silent_tasks() -> str:
    """静默更新时尽量保持用户原来的快捷方式与开机自启选择。"""
    tasks = []
    try:
        if (Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop" / "LumaIsle.lnk").exists():
            tasks.append("desktopicon")
    except Exception:
        pass
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
        ) as key:
            winreg.QueryValueEx(key, "LumaIsle")
        tasks.append("autostart")
    except Exception:
        pass
    return ",".join(tasks)


def installed_directory():
    """只接受本产品已登记且包含完整启动器的本机安装目录。"""
    import winreg

    subkey = UNINSTALL_KEY
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as key:
            path = Path(winreg.QueryValueEx(key, "InstallLocation")[0])
        if (
            path.is_absolute()
            and not path.drive.startswith("\\")
            and (path / "run.pyw").is_file()
            and (path / "runtime/pythonw.exe").is_file()
        ):
            return str(path)
    except (OSError, TypeError, ValueError):
        pass
    return ""


def prepare_upgrade(target):
    """就地升级：安装包不携带私有文件。若无恢复点，只给有效配置创建一次本地备份。"""
    import json

    target = Path(target)
    if not target.is_absolute() or target.drive.startswith("\\") or target == target.parent:
        raise ValueError("请使用本机的应用目录")
    source = target / "config.json"
    if not (target / "run.pyw").is_file() or not source.is_file():
        return
    backup = target / "config.backup.json"
    if backup.exists():
        return
    raw = source.read_bytes()
    if not isinstance(json.loads(raw.decode("utf-8-sig")), dict):
        raise ValueError("请先修复异常配置")
    with backup.open("xb") as output:
        output.write(raw)


def run_silent_update(target_dir: str) -> int:
    """被刘海屏设置页触发时使用：静默调用安装核心，完成后自动重启 LumaIsle。"""
    target = (
        Path(target_dir)
        if target_dir
        else (Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "LumaIsle")
    )
    try:
        core = core_installer()
    except Exception as exc:  # noqa: BLE001
        print(f"silent update: missing core: {exc}", file=sys.stderr)
        return 2
    args = [
        str(core),
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/SP-",
        "/CLOSEAPPLICATIONS",
        "/FORCECLOSEAPPLICATIONS",
        f"/DIR={target}",
        "/TASKS=" + _silent_tasks(),
    ]
    try:
        prepare_upgrade(target)
        rc = subprocess.run(args, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except Exception as exc:  # noqa: BLE001
        print(f"silent update: failed to start core: {exc}", file=sys.stderr)
        return 3
    if rc in (0, 3010):
        exe = target / "runtime" / "pythonw.exe"
        script = target / "run.pyw"
        if exe.exists() and script.exists():
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
            try:
                subprocess.Popen(
                    [str(exe), "-B", str(script)], cwd=str(target), creationflags=flags, close_fds=True
                )
            except Exception:
                pass
    return rc


def icon_path() -> Path:
    base = resource_dir()
    for p in (
        base / "assets" / "brand" / "lumaisle.ico",
        base / "assets" / "brand" / "lumaisle_256.png",
        base.parent / "assets" / "brand" / "lumaisle.ico",
    ):
        if p.exists():
            return p
    return base


PROGRESS_MESSAGE = 0x85A1


def reduce_motion():
    enabled = ctypes.c_int(1)
    if sys.platform == "win32":
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    return not bool(enabled.value)


def required_size():
    for p in [
        resource_dir() / "payload" / "payload-bytes.txt",
        resource_dir() / "dist" / "payload-bytes.txt",
    ]:
        try:
            return int(p.read_text(encoding="ascii"))
        except (OSError, ValueError):
            pass
    return 0


def check_target(value, required):
    # Read-only preflight: Inno still performs the definitive space and permissions checks.
    dest = Path(value)
    if (
        not re.fullmatch("[a-zA-Z]:", dest.drive)
        or not dest.is_absolute()
        or dest == dest.parent
        or ".." in dest.parts
    ):
        raise ValueError("请选择本机磁盘上的应用文件夹，不能直接安装到根目录。")
    if any(
        re.search(r'[<>:"|?*\x00-\x1f]|[ .]$', part)
        or part.split(".")[0].upper()
        in {"CON", "PRN", "NUL", "AUX", *[f"{k}{n}" for k in ("COM", "LPT") for n in range(1, 10)]}
        for part in dest.parts[1:]
    ):
        raise ValueError("文件夹名称包含 Windows 不支持的字符，请重新选择。")
    here = dest
    while not here.exists() and here != here.parent:
        here = here.parent
    if not here.is_dir():
        raise ValueError("磁盘不可用或目录与已有文件重名。")
    if not os.access(here, os.W_OK):
        raise ValueError("目录不可写，请选择个人文件夹。")
    if (
        dest.exists()
        and not ((dest / "run.pyw").is_file() and (dest / "runtime/pythonw.exe").is_file())
        and any(dest.iterdir())
    ):
        raise ValueError("请选择空文件夹，或已有的 LumaIsle 安装目录。")
    if (dest / ".git").exists() or (dest / ".venv").exists():
        raise ValueError("不能覆盖开发工程，请选择单独的安装位置。")
    free = shutil.disk_usage(here).free
    if required and free < required:
        raise ValueError("磁盘空间不足，请更换安装位置。")
    return free


def tone(event):
    """Short, local UI transients, never change the device volume."""
    import threading

    def play():
        import io
        import wave
        import winsound

        base = {"start": 710, "done": 1020, "land": 860}[event]
        data = io.BytesIO()
        with wave.open(data, "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", "NONE"))
            samples = bytearray()
            for n in range(8160):
                t = n / 24000
                phase = 2 * pi * base * t
                env = (1 - exp(-t * 240)) * exp(-t * 17) * (1 - n / 8160)
                samples += struct.pack(
                    "<h",
                    int(
                        3900
                        * env
                        * (sin(phase) + 0.31 * sin(2.014 * phase) * exp(-12 * t) + 0.14 * sin(3.14 * phase))
                    ),
                )
            w.writeframes(samples)
        try:
            winsound.PlaySound(data.getvalue(), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except RuntimeError:
            pass

    if sys.platform == "win32":
        threading.Thread(target=play, daemon=True).start()


class Action(QtWidgets.QAbstractButton):
    def __init__(self, owner, role, title, callback, check=False):
        super().__init__(owner)
        self.host = owner
        self.role = role
        self.hot = 0.0
        self.slide = 0.0
        self.setCheckable(check)
        self.setText(title)
        self.setAccessibleName(title)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(callback)
        self.hover = QtCore.QVariantAnimation(self, duration=170)
        self.hover.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        self.hover.valueChanged.connect(self._hot)
        self.knob = QtCore.QVariantAnimation(self, duration=200)
        self.knob.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        self.knob.valueChanged.connect(self._slide)
        self.toggled.connect(self.toggle_slide)
        if role in ("min", "close", "sound"):
            self.setToolTip(title)

    def _hot(self, v):
        self.hot = v
        self.update()

    def _slide(self, v):
        self.slide = v
        self.update()

    def tween(self, animation, a, b, apply):
        animation.stop()
        if self.host.reduced or not self.isVisible():
            apply(b)
            return
        animation.setStartValue(a)
        animation.setEndValue(b)
        animation.start()

    def toggle_slide(self, b):
        self.tween(self.knob, self.slide, float(b), self._slide)

    def enterEvent(self, e):
        self.tween(self.hover, self.hot, 1.0, self._hot)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.tween(self.hover, self.hot, 0.0, self._hot)
        super().leaveEvent(e)

    def hideEvent(self, e):
        self.hover.stop()
        self.hot = 0.0
        self.knob.stop()
        self.slide = float(self.isChecked())
        super().hideEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not e.isAutoRepeat():
                self.click()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        with P(self) as p:
            p.setRenderHint(AA)
            s = self.host.scale
            p.scale(s, s)
            w, h = self.width() / s, self.height() / s
            y = h / 2
            x = w / 2
            role = self.role
            fg = "#e7f4ff"
            a = self.hot
            bg = "#0a172e"
            q = R(2, 2, w - 4, h - 4)
            if not self.isEnabled():
                p.setOpacity(0.47)
            if self.isDown():
                p.translate(0, 1.4)
            if role == "main":
                p.translate(x, y)
                scale = 0.976 if self.isDown() else 1
                p.scale(scale, scale)
                p.translate(-x, -y)
                if self.host.phase == "done":
                    base = ("#fff3ce", "#ffbf94")
                else:
                    base = ("#b6fff2", "#7ce4e7")
                clip = rect(p, q, grad(1, 3, w, h, *base), y, color("#ecffff", 0.9))
                p.setClipPath(clip)
                if a:
                    glow(p, x + 52, y, 76, "white", 0.46 * a)
                label(p, 28, y + 6, self.text(), 17, bg, True)
                xx = w - 36 + 3 * a
                stroke(p, [(xx - 10, y), (xx + 6, y)], bg, 2)
                stroke(p, [(xx, y - 6), (xx + 6, y), (xx, y + 6)], bg, 2)
            elif role == "switch":
                if a:
                    rect(p, q, color("#b1ddf8", 0.08 * a), 10)
                label(p, 12, y + 5, self.text(), 14, fg)
                v = self.slide
                rect(p, R(w - 53, y - 11, 40, 22), "#6ce5d6" if self.isChecked() else "#35445f", 11)
                blob(p, w - 42 + 18 * v, y, 8, "#102c40" if self.isChecked() else "#e8eff9")
            elif role in ("min", "sound", "close"):
                if a:
                    blob(
                        p,
                        x,
                        y,
                        16,
                        color(
                            "#ff626c" if role == "close" else "#cbecff",
                            a * (0.67 if role == "close" else 0.17),
                        ),
                    )
                if role == "min":
                    stroke(p, [(x - 5.5, y + 1), (x + 5.5, y + 1)], fg, 1.45)
                elif role == "close":
                    for d in (-1, 1):
                        stroke(p, [(x - 5, y - 5 * d), (x + 5, y + 5 * d)], fg, 1.5)
                else:
                    stroke(
                        p,
                        [
                            (x - 9, y - 3),
                            (x - 5, y - 3),
                            (x, y - 7),
                            (x, y + 7),
                            (x - 5, y + 3),
                            (x - 9, y + 3),
                            (x - 9, y - 3),
                        ],
                        fg,
                        1.4,
                    )
                    if self.isChecked():
                        for r in (5, 8):
                            p.setPen(pen(fg, 1.35))
                            p.drawArc(R(x - r, y - r, 2 * r, 2 * r), -42 * 16, 84 * 16)
                    else:
                        for d in (-1, 1):
                            stroke(p, [(x + 4, y - 2.5 * d), (x + 9, y + 2.5 * d)], fg, 1.3)
            elif role == "options":
                if a:
                    rect(p, q, color("#b1ddf8", 0.09 * a), 14)
                for j, d in enumerate([7, 14, 5]):
                    yy = y + (j - 1) * 6
                    stroke(p, [(13, yy), (32, yy)], "#92eadd", 1.4)
                    blob(p, 13 + d, yy, 2.4, "#92eadd")
                label(p, 44, y + 5, self.text(), 15, fg, True)
                stroke(p, [(120, y + 2), (125, y - 3), (130, y + 2)], fg, 1.4)
            else:
                if role in ("browse", "save") or a:
                    rect(p, q, color("#a5f0ef", 0.1 + 0.08 * a), 13)
                p.setFont(font(14, True))
                p.setPen(C("#a1eee6" if role != "later" else fg))
                p.drawText(q, Qt.AlignCenter, self.text())
            if self.hasFocus() and self.host.keyboard:
                p.setClipping(False)
                p.setBrush(Qt.NoBrush)
                p.setPen(pen("#f5d391", 1.7))
                p.drawRoundedRect(R(0.9, 0.9, w - 1.8, h - 1.8), min(18, y), min(18, y))


class GlassInstaller(QtWidgets.QWidget):
    def __init__(self, preview=False, update_dir=""):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window | Qt.WindowMinimizeButtonHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("光屿 · 安装体验预览" if preview else "LumaIsle Setup")
        self.setWindowIcon(QtGui.QIcon(str(icon_path())))
        self.preview = preview
        self.update_dir = update_dir if preview else update_dir or installed_directory()
        self.upgrading = bool(self.update_dir)
        self.version_caption = f"v{APP_VERSION}     /     Windows   x64"
        if self.upgrading and not self.preview:
            try:
                import winreg

                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as reg:
                    current = winreg.QueryValueEx(reg, "DisplayVersion")[0]
                if re.fullmatch(r"[0-9.]{1,20}", str(current)):
                    self.version_caption = f"v{current}    →    v{APP_VERSION}     /     Windows   x64"
            except OSError:
                pass
        self.reduced = reduce_motion()
        self.keyboard = False
        self.anim_t = 0.0
        self.start = time.monotonic()
        self.last = self.start
        self.phase = "ready"
        self.phase_at = self.start
        self.sky = Seascape()
        self.stamp = QtGui.QPixmap(str(resource_dir() / "assets" / "brand" / "sunrise.png"))
        self.target = 0.0
        self.fold = 0.0
        self.offset = V()
        self.press = None
        self.grin = 0.0
        self.taps = []
        self.message = ""
        self.warning = ""
        self.slot = None
        self.child = None
        self._proc = None
        self.progress = None
        self.day = 0.0
        self._screen = self.screen().availableGeometry()
        self.scale = min(1.0, (self._screen.width() - 16) / W, (self._screen.height() - 16) / H)
        self.setFixedSize(round(W * self.scale), round(H * self.scale))
        self.move(self._screen.center() - self.rect().center())
        self.required = 0 if preview else required_size()
        self.close_btn = Action(self, "close", "关闭", self.close)
        self.min_btn = Action(self, "min", "最小化", self.showMinimized)
        self.sound = Action(self, "sound", "安装提示音", self._sound, True)
        self.sound.setChecked(not preview and not self.reduced)
        self.options = Action(self, "options", "安装选项", self.toggle_options)
        self.main_btn = Action(self, "main", "", self.primary)
        self.later = Action(self, "later", "稍后启动", self.close)
        self.path_edit = QtWidgets.QLineEdit(self)
        self.path_edit.setAccessibleName("安装位置")
        self.path_edit.setClearButtonEnabled(not self.upgrading)
        self.path_edit.setStyleSheet(
            "QLineEdit{background:#0a162b;color:#edf6ff;border:1px solid #344966;border-radius:10px;padding:0 12px;}QLineEdit:focus{border-color:#87e8da;}"
        )
        self.path_edit.setFont(font(max(11, round(14 * self.scale))))
        default = (
            r"C:\Users\Demo\AppData\Local\Programs\LumaIsle"
            if preview
            else str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "LumaIsle")
        )
        self.path_edit.setText(self.update_dir or default)
        self.path_edit.setReadOnly(self.upgrading)
        self.path_edit.setToolTip(self.path_edit.text())
        self.browse = Action(self, "browse", "更改位置", self.browse_folder)
        self.browse.setEnabled(not self.upgrading)
        self.checks = [
            Action(self, "switch", v, lambda: self.update(), True)
            for v in ("创建桌面快捷方式", "随 Windows 启动", "完成后自动打开光屿")
        ]
        existing = _silent_tasks().split(",") if self.upgrading and not preview else []
        self.checks[0].setChecked("desktopicon" in existing)
        self.checks[1].setChecked(not self.upgrading or "autostart" in existing)
        self.save = Action(self, "save", "完成", self.toggle_options)
        self.path_edit.textChanged.connect(self.path_changed)
        self.path_edit.returnPressed.connect(self.toggle_options)
        self.controls = [self.path_edit, self.browse, *self.checks, self.save]
        self._layout()
        self.timer = QtCore.QTimer(self, interval=16, timeout=self.tick)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.start()
        self.poll = QtCore.QTimer(self, interval=85, timeout=self.poll_core)
        self.check_delay = QtCore.QTimer(self, singleShot=True, interval=250, timeout=self.preflight)
        self.opened = self.reduced
        self._buttons()
        self.hint = ""
        self.finished_auto = QtCore.QTimer(self, singleShot=True, interval=1700, timeout=self.launch)

    def _layout(self):
        def place(w, x, y, a, b):
            w.setGeometry(*(round(k * self.scale) for k in (x, y, a, b)))

        place(self.sound, 716, 16, 38, 38)
        place(self.min_btn, 758, 16, 38, 38)
        place(self.close_btn, 800, 16, 38, 38)
        place(self.options, 37, 438, 148, 44)
        place(self.main_btn, 615, 443, 197, 62)
        place(self.later, 427, 450, 154, 48)
        y = round((1 - self.fold) * 336)
        place(self.path_edit, 58, 279 + y, 601, 41)
        place(self.browse, 670, 278 + y, 132, 43)
        for j, b in enumerate(self.checks):
            place(b, 46, 365 + 46 * j + y, 384, 42)
        place(self.save, 671, 455 + y, 131, 49)

    def _buttons(self):
        ready = self.phase in ("ready", "failed")
        done = self.phase in ("done", "launch_error")
        show = getattr(self, "opened", False)
        for b in (self.min_btn, self.close_btn, self.sound):
            b.setVisible(show and self.phase != "fly")
        self.close_btn.setEnabled(self.preview or self.phase not in ("installing", "launching"))
        text = {
            "ready": "更新光屿" if self.upgrading else "安装光屿",
            "failed": "重新尝试",
            "done": "开启光屿",
            "launch_error": "重新启动",
            "restart": "完成",
        }.get(self.phase, "")
        self.main_btn.setText(text)
        self.main_btn.setAccessibleName(text)
        outside = show and not self.target and self.fold < 0.03
        self.options.setVisible(outside and ready)
        self.main_btn.setVisible(outside and bool(text))
        self.later.setVisible(outside and done)
        for b in self.controls:
            b.setVisible(bool(self.target or self.fold > 0.01))
            b.setEnabled(bool(self.target and self.fold > 0.93))
        self.browse.setEnabled(self.browse.isEnabled() and not self.upgrading)
        if self.upgrading:
            for b in self.checks[:2]:
                b.setEnabled(False)
        self.update()

    def focusNextPrevChild(self, forward):
        self.keyboard = True
        return super().focusNextPrevChild(forward)

    def _sound(self):
        if self.sound.isChecked():
            tone("start")

    def cue(self, event):
        if self.sound.isChecked():
            tone(event)

    def phase_to(self, key):
        self.phase = key
        self.phase_at = time.monotonic()
        self._buttons()

    def toggle_options(self):
        if self.phase not in ("ready", "failed"):
            return
        self.keyboard = False
        self.target = 1.0 - self.target
        self.fold_start = self.fold
        self.fold_at = time.monotonic()
        self.preflight()
        self._buttons()
        if self.reduced:
            self.tick()

    def browse_folder(self):
        if self.preview:
            self.path_edit.setText(
                r"D:\Apps\LumaIsle"
                if self.path_edit.text().startswith("C:")
                else r"C:\Users\Demo\AppData\Local\Programs\LumaIsle"
            )
            return
        value = QtWidgets.QFileDialog.getExistingDirectory(self, "选择光屿安装位置", self.path_edit.text())
        if value:
            directory = Path(value)
            if directory.name.lower() != "lumaisle" and not (directory / "run.pyw").is_file():
                directory /= "LumaIsle"
            self.path_edit.setText(str(directory))

    def path_changed(self, text):
        self.path_edit.setToolTip(text)
        self.check_delay.start()

    def preflight(self):
        self.warning = ""
        self.hint = ""
        if self.preview:
            self.hint = "预览模式下，所有选项仅在本次演示中有效。"
            return True
        try:
            free = check_target(self.path_edit.text().strip(), self.required)
            self.hint = (
                f"安装文件约 {self.required / 1048576:.0f} MB    ·    " if self.required else ""
            ) + f"磁盘可用 {free / 1073741824:.1f} GB"
            return True
        except (OSError, ValueError) as exc:
            self.warning = str(exc) if isinstance(exc, ValueError) else "无法访问安装位置，请尝试其他文件夹。"
            return False
        finally:
            self.update()

    def primary(self):
        if self.phase in ("ready", "failed"):
            self.install()
        elif self.phase in ("done", "launch_error"):
            self.launch()
        elif self.phase == "restart":
            self.close()

    def fail(self, message):
        self.message = message
        self.phase_to("failed")
        self.progress = None

    def install(self):
        if self.phase not in ("ready", "failed") or self.target or self.fold or not self.opened:
            return
        if not self.preflight():
            self.toggle_options()
            return
        self.message = ""
        self.progress = None
        self.cue("start")
        self.phase_to("installing")
        if self.preview:
            return
        try:
            core = core_installer()
            target = self.path_edit.text().strip()
            prepare_upgrade(target)
            tasks = ",".join(k for k, b in zip(("desktopicon", "autostart"), self.checks) if b.isChecked())
            args = [
                str(core),
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                "/SP-",
                "/CLOSEAPPLICATIONS",
                f"/DIR={target}",
                "/TASKS=" + tasks,
            ]
            env = dict(os.environ, LUMAISLE_PROGRESS_HWND=str(ctypes.c_int32(int(self.winId())).value))
            self._proc = subprocess.Popen(args, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
            self.poll.start()
        except FileNotFoundError:
            self.fail("安装文件不完整，请重新下载完整安装包。")
        except PermissionError:
            self.fail("当前目录不可写，请在安装选项中更改位置。")
        except ValueError:
            self.fail("旧配置无法备份，请先检查原安装目录。")
        except OSError as e:
            self.fail(f"无法运行安装核心，请检查磁盘与权限。错误码 {e.winerror or e.errno}")

    def nativeEvent(self, kind, msg):
        if sys.platform == "win32" and getattr(self, "phase", None) == "installing" and not self.preview:
            m = wintypes.MSG.from_address(int(msg))
            if m.message == PROGRESS_MESSAGE and 0 <= m.wParam <= 1000:
                self.progress = m.wParam / 1000
                self.update()
                return True, 0
        return super().nativeEvent(kind, msg)

    def poll_core(self):
        rc = self._proc.poll()
        if rc is None:
            return
        self.poll.stop()
        self._proc = None
        if rc not in (0, 3010):
            self.fail(
                {
                    1: "安装程序无法初始化，请重新下载。",
                    2: "安装已取消，可以重新尝试。",
                    4: "文件写入失败，请检查权限和磁盘空间。",
                    5: "安装已取消，可以重新尝试。",
                    8: "请先重启 Windows，再继续安装。",
                }.get(rc, f"请退出正在使用光屿的程序后重试。错误码 {rc}")
            )
            return
        if rc == 3010:
            self.phase_to("restart")
            return
        target = Path(self.path_edit.text().strip())
        if not ((target / "runtime/pythonw.exe").is_file() and (target / "run.pyw").is_file()):
            self.fail("未找到完整的启动文件，请重新安装。")
            return
        self.finish()

    def finish(self):
        self.phase_to("done")
        self.cue("done")
        if self.checks[2].isChecked():
            self.finished_auto.start()

    def launch(self):
        if self.phase not in ("done", "launch_error"):
            return
        self.finished_auto.stop()
        self.message = ""
        self.phase_to("launching")
        if self.preview:
            return
        target = Path(self.path_edit.text().strip())
        key = "LumaIsleLanding" + uuid.uuid4().hex
        try:
            self.slot = mmap.mmap(-1, 32, tagname=key)
            self.slot[:4] = b"WAIT"
            self.child = subprocess.Popen(
                [str(target / "runtime/pythonw.exe"), "-B", str(target / "run.pyw")],
                cwd=str(target),
                env=dict(os.environ, LUMAISLE_ARRIVAL=key),
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                close_fds=True,
            )
        except OSError:
            self.launch_error()

    def launch_error(self):
        if self.slot:
            self.slot.close()
            self.slot = None
        self.phase_to("launch_error")

    def depart(self, point):
        self.dest = point
        self.initial_pos = self.pos()
        self.cue("land")
        self.phase_to("fly")

    def handoff(self, elapsed):
        if self.phase == "launching":
            if self.preview:
                if elapsed > 0.38:
                    self.depart(
                        self.screen().availableGeometry().topLeft()
                        + QtCore.QPoint(self.screen().availableGeometry().width() // 2, 24)
                    )
            elif self.slot[:4] == b"HERE":
                self.depart(QtCore.QPoint(*struct.unpack("<ii", self.slot[4:12])))
            elif self.child.poll() is not None or elapsed > 35:
                self.launch_error()
        elif self.phase == "fly":
            k = 1.0 if self.reduced else ease((elapsed - 0.34) / 0.52)
            if not self.reduced:
                pos = (
                    self.initial_pos * (1 - k)
                    + (self.dest - self.rect().center()) * k
                    + QtCore.QPoint(round(38 * sin(k * pi)), 0)
                )
                self.move(pos)
            if k >= 1.0:
                if self.preview:
                    if elapsed > 1.24 or self.reduced:
                        self.move(self.initial_pos)
                        self.phase_to("ready")
                        self.start = time.monotonic()
                        self.opened = self.reduced
                        self.day = 0.0
                        self._buttons()
                elif self.slot[:4] == b"SEEN":
                    self.close()
                elif self.child.poll() is not None or elapsed > 3:
                    self.move(self.initial_pos)
                    self.launch_error()
                else:
                    self.slot[:4] = b"LAND"

    def tick(self):
        now = time.monotonic()
        dt = min(0.09, now - self.last)
        self.last = now
        elapsed = now - self.phase_at
        if self.preview and self.phase == "installing":
            self.progress = clamp(elapsed / 5.2)
            if elapsed >= 5.2:
                self.finish()
                elapsed = 0.0
        if self.phase in ("launching", "fly"):
            self.handoff(elapsed)
        if not self.opened and (self.reduced or now - self.start > 0.68):
            self.opened = True
            self._buttons()
        if self.target != self.fold:
            self.fold = self.fold_start + (self.target - self.fold_start) * (
                1.0 if self.reduced else ease((now - self.fold_at) / 0.36)
            )
            self._layout()
            self._buttons()
            if self.target == self.fold:
                (self.path_edit if self.target else self.options).setFocus(Qt.OtherFocusReason)
        if self.phase in ("done", "restart"):
            self.day = 1 if self.reduced else ease(elapsed / 1.15)
        elif self.phase in ("launching", "launch_error", "fly"):
            self.day = 1.0
        if self.isMinimized() and self.phase != "fly":
            self.timer.setInterval(100)
            return
        fast = (
            not self.opened
            or self.target != self.fold
            or self.phase in ("installing", "fly", "launching")
            or (0 < self.day < 1)
        )
        interval = 80 if self.reduced else 16 if fast else 33
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)
        if not self.reduced:
            self.anim_t += dt
            mouse = self.mapFromGlobal(QtGui.QCursor.pos())
            aim = (
                V(
                    max(-1.0, min(1.0, (mouse.x() / self.scale - 430) / 410)),
                    max(-1.0, min(1.0, (mouse.y() / self.scale - 270) / 260)),
                )
                if self.underMouse()
                else V()
            )
            self.offset += (aim - self.offset) * (1 - exp(-dt * 7.0))
        if not self.reduced or self.phase in ("installing", "fly") or elapsed < 0.2 or now < self.grin + 0.15:
            self.update()

    def event(self, e):
        if e.type() == QtCore.QEvent.Type.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self.keyboard = True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if self.target:
                self.toggle_options()
            else:
                self.close()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat() and not self.target:
            self.primary()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        if self.phase in ("installing", "launching") and not self.preview:
            self.message = "请等待当前操作完成，也可以最小化窗口。"
            self.update()
            e.ignore()
            return
        if self.slot:
            if self.phase == "fly" and self.slot[:4] == b"HERE":
                self.slot[:4] = b"LAND"
            self.slot.close()
            self.slot = None
        self.timer.stop()
        self.poll.stop()
        self.finished_auto.stop()
        e.accept()

    def mousePressEvent(self, e):
        self.keyboard = False
        if e.button() != Qt.LeftButton or self.phase == "fly":
            return
        pt = e.position() / self.scale
        if self.fold < 0.05 and R(475, 182, 165, 105).contains(pt):
            now = time.monotonic()
            self.grin = now + 1.0
            self.taps = [x for x in self.taps[-2:] if now - x < 1.15] + [now]
            self.update()
            return
        self.press = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self.press is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self.press)

    def mouseReleaseEvent(self, e):
        self.press = None

    def paintEvent(self, event):
        now = time.monotonic()
        age = now - self.start
        t = self.anim_t
        elapsed = now - self.phase_at
        incoming = 1.0 if self.opened else ease((age - 0.12) / 0.52)
        outgoing = ease(elapsed / 0.41) if self.phase == "fly" and not self.reduced else 0.0
        reveal = incoming * (1.0 - outgoing)
        scope = ease(reveal / 0.78)
        with P(self) as p:
            p.setRenderHints(AA | P.SmoothPixmapTransform)
            p.scale(self.scale, self.scale)
            box = R(0, 0, 114 + (W - 114) * scope, 51 + (H - 51) * scope)
            box.moveCenter(V(W / 2, H / 2))
            clip = Shape()
            clip.addRoundedRect(box, 26, 26)
            p.setClipPath(clip)
            p.fillPath(clip, C("#0a162d"))
            if reveal > 0:
                p.save()
                p.setOpacity(ease(reveal / 0.58))
                self.sky.paint(p, min(2.0, self.devicePixelRatioF() * self.scale), t, self.day, self.offset)
                p.restore()
            p.save()
            p.setOpacity(ease((reveal - 0.41) / 0.58))
            self.copy(p, t, elapsed)
            p.restore()
            pos = (
                V(W / 2, H / 2) * (1 - reveal)
                + (V(552, 227 + sin(t * 1.62) * 4 - self.fold * 96) + self.offset * 8) * reveal
            )
            s = 0.79 + reveal * 0.31 - self.fold * 0.28 - 0.17 * outgoing
            if not self.reduced and self.phase == "installing" and self.progress is not None:
                pos += V(56 * (self.progress - 0.5), 10 * sin(self.progress * pi))
            if not self.reduced and len(self.taps) == 3:
                shy = sin(pi * clamp((now - self.taps[-1]) / 0.86)) ** 2
                s *= 1.0 - 0.22 * shy
                pos += V(0, 36 * shy)
                for side in (-1, 1):
                    star(p, pos.x() + side * 82, pos.y() - 30, 9 * shy, "#ffe9a1")
            blink = 1.0 if self.reduced else 1.0 - 0.87 * exp(-((((t + 1.5) % 4.73 - 0.19) / 0.077) ** 2))
            if not self.opened:
                blink *= 0.15 + 0.85 * ease(age / 0.19)
            look = self.offset if not self.target else V(-0.6, 0.8)
            if self.main_btn.underMouse():
                look = V(0.82, 0.86)
            if self.phase == "installing":
                look = V((self.progress or 0.5) * 1.8 - 0.9, 1.0)
            face(
                p,
                pos.x(),
                pos.y(),
                s,
                t,
                look,
                (now < self.grin or self.phase in ("done", "fly") or self.main_btn.underMouse())
                and self.phase not in ("failed", "launch_error"),
                self.phase in ("failed", "launch_error"),
                blink,
            )
            if self.fold:
                p.fillRect(R(0, 0, W, H), color("#081123", 0.16 * self.fold))
                p.save()
                p.translate(0, (1 - self.fold) * 336)
                self.sheet(p)
                p.restore()
            p.setClipping(False)
            p.setBrush(Qt.NoBrush)
            p.setPen(
                pen(
                    grad(28, 1, W, H, color("#d7f9ff", 0.42), color("#abd6fc", 0.11), color("#7ea7d7", 0.38)),
                    1.1,
                )
            )
            p.drawRoundedRect(box.adjusted(0.7, 0.7, -0.7, -0.7), 26, 26)

    def copy(self, p, t, elapsed):
        if not self.stamp.isNull():
            p.drawPixmap(R(30, 19, 34, 34), self.stamp, R(self.stamp.rect()))
        label(p, 73, 42, "光屿", 16, "#edf8ff", True)
        stroke(p, [(121, 29), (121, 43)], "#53627a")
        label(
            p,
            135,
            41,
            "体验预览  ·  不执行安装" if self.preview else "更新向导" if self.upgrading else "安装向导",
            13,
            "#c4d4ed",
        )
        p.save()
        p.setOpacity(p.opacity() * (1 - ease(self.fold / 0.6)))
        stage = self.phase
        if stage in ("ready", "installing"):
            label(p, 47, 209, "LumaIsle", 72, grad(49, 135, 345, 214, "#ffffff", "#e0f7ff"), True, True)
            label(
                p, 53, 255, "欢迎回来。" if self.upgrading else "把光屿，带到你的桌面。", 24, "#f1f5ff", True
            )
            label(
                p,
                54,
                294,
                "保留已有配置与个人数据。" if self.upgrading else "歌词、任务与提醒，停在屏幕边缘。",
                15,
                "#c0d0e9",
            )
        else:
            title = {
                "done": "光屿已就位。",
                "launching": "正在唤醒光屿",
                "fly": "桌面见。",
                "failed": "安装未完成",
                "launch_error": "光屿未能启动",
                "restart": "需要重新启动",
            }.get(stage, "")
            desc = {
                "done": "它会出现在桌面边缘，等你移近。",
                "launching": "等待桌面小岛准备好…",
                "fly": "",
                "failed": self.message,
                "launch_error": "请先退出已有光屿实例，再重新启动。",
                "restart": "请在方便时重启 Windows 以完成安装。",
            }.get(stage, "")
            label(p, 52, 164, "LumaIsle", 22, "#ffe0ca" if self.day else "#99e7ea", True, True)
            label(p, 49, 228, title, 44, "#fff8f3", True)
            p.setFont(font(15))
            p.setPen(C("#dae8fb"))
            p.drawText(R(54, 252, 370, 70), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, desc)
        label(p, 55, 348, self.version_caption, 13, "#96b0d2", False, True)
        p.restore()
        p.save()
        p.setOpacity(p.opacity() * (1 - self.fold))
        stroke(
            p,
            [(50, 415), (810, 415)],
            grad(50, 0, 810, 0, color("#accfff", 0.21), color("#a4dcec", 0.1), color("#a8c6e7", 0.23)),
        )
        if stage in ("ready", "failed"):
            label(
                p,
                52,
                498,
                "沿用原安装目录与启动选项" if self.upgrading else "仅为当前用户安装   ·   无需管理员权限",
                13,
                "#a0b5d0",
            )
            glow(p, 717, 465, 132, "#41e7d3", 0.09 + 0.06 * self.main_btn.hot)
        elif stage == "installing":
            self.meter(p, t)
        elif stage == "launching":
            label(p, 52, 476, self.message or "等待应用响应…", 15, "#abc6df")
        elif stage == "done":
            blob(p, 65, 474, 11, "#ffe3b1")
            stroke(p, [(60, 474), (64, 478), (71, 470)], "#4a312d", 2)
            label(
                p,
                87,
                480,
                "安装演示完成" if self.preview else "更新成功" if self.upgrading else "安装成功",
                16,
                "#ffe6c0",
                True,
            )
        p.restore()

    def meter(self, p, t):
        # The button collapses to a point, then opens into the transfer rail.
        morph = 1.0 if self.reduced else ease((time.monotonic() - self.phase_at) / 0.38)
        if morph < 1:
            w = 193 + (752 - 193) * morph
            h = 58 - 53 * morph
            x = 617 - 564 * morph
            rect(p, R(x, 474 + 12.5 * morph - h / 2, w, h), grad(x, 0, x + w, 0, "#589fff", "#85f4df"), h / 2)
            return
        progress = self.progress
        k = progress if progress is not None else 0.5 + 0.46 * sin(t * 2.5)
        title = (
            "正在准备安装…"
            if progress is None
            else "正在写入程序文件"
            if k < 1
            else "文件已写入，正在完成安装…"
        )
        if self.preview:
            title = "安装演示   /   " + title
        label(p, 52, 460, self.message or title, 15, "#e1f4ff", True)
        if progress is not None:
            label(p, 746, 460, f"{int(progress * 100)}%", 19, "#92f9e6", True, True)
        x = 53 + 752 * k
        rect(p, R(53, 484, 752, 5), "#233651", 2.5)
        if progress is not None:
            rect(p, R(53, 484, 752 * k, 5), grad(53, 0, 805, 0, "#629fff", "#76fff0"), 2.5)
        glow(p, x, 486.5, 38, "#56eee7", 0.44)
        blob(p, x, 486.5, 5, "#c6fffa")
        if not self.reduced:
            for j in range(2):
                q = Shape(V(max(53, x - 95), 487))
                for n in range(-94, 95, 3):
                    if 53 <= x + n <= 805:
                        q.lineTo(x + n, 486 + 10 * sin(t * 4 + n * 0.093 + j * 2) * exp(-((n / 46) ** 2)))
                p.strokePath(q, pen(color("#85faff", 0.4), 1.1))

    def sheet(self, p):
        rect(p, R(23, 203, 814, 377), grad(0, 203, 0, 532, "#182944", "#0d192e"), 24, color("#93c9f0", 0.28))
        label(p, 57, 254, "安装位置", 19, "#f2f9ff", True)
        label(p, 60, 348, self.warning or self.hint, 13, "#ffbea7" if self.warning else "#afc7dd")
        stroke(p, [(459, 370), (459, 492)], color("#98bdde", 0.16))
        label(
            p,
            493,
            390,
            "更新时保留现有启动选项。" if self.upgrading else "仅为当前用户安装",
            14,
            "#dcebf8",
            True,
        )
        label(
            p,
            493,
            418,
            "已有的个人设置和数据会保留。" if self.upgrading else "之后可从托盘菜单更改启动偏好。",
            13,
            "#a3bcd7",
        )


def main():
    args = sys.argv[1:]
    preview = "--preview" in args
    target = ""
    if "--update" in args:
        idx = args.index("--update")
        if idx + 1 >= len(args) or args[idx + 1].startswith("--"):
            return 2
        target = args[idx + 1]
    if "--silent" in args and not preview:
        return run_silent_update(target)
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("LumaIsle Setup")
    app.setWindowIcon(QtGui.QIcon(str(icon_path())))
    win = GlassInstaller(preview, target)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
