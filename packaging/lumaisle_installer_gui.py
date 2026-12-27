# -*- coding: utf-8 -*-
"""LumaIsle Route B installer shell.

PySide6 liquid-glass installer window. The actual file extraction/uninstall logic
is delegated to the embedded Inno Setup core in silent mode.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

APP_VERSION = "1.5.2-hotfix"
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
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            winreg.QueryValueEx(key, "LumaIsle")
        tasks.append("autostart")
    except Exception:
        pass
    return ",".join(tasks)


def run_silent_update(target_dir: str) -> int:
    """被刘海屏设置页触发时使用：静默调用安装核心，完成后自动重启 LumaIsle。"""
    target = Path(target_dir) if target_dir else (
        Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "LumaIsle")
    try:
        core = core_installer()
    except Exception as exc:  # noqa: BLE001
        print(f"silent update: missing core: {exc}", file=sys.stderr)
        return 2
    args = [
        str(core), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
        "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS", f"/DIR={target}",
        "/TASKS=" + _silent_tasks(),
    ]
    try:
        rc = subprocess.run(args, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except Exception as exc:  # noqa: BLE001
        print(f"silent update: failed to start core: {exc}", file=sys.stderr)
        return 3
    if rc in (0, 3010):
        exe = target / "runtime" / "pythonw.exe"
        script = target / "run.pyw"
        if exe.exists() and script.exists():
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            try:
                subprocess.Popen([str(exe), "-B", str(script)], cwd=str(target),
                                 creationflags=flags, close_fds=True)
            except Exception:
                pass
    return rc


def icon_path() -> Path:
    base = resource_dir()
    for p in (base / "assets" / "brand" / "lumaisle.ico",
              base / "assets" / "brand" / "lumaisle_256.png",
              base.parent / "assets" / "brand" / "lumaisle.ico"):
        if p.exists():
            return p
    return base


class GlassInstaller(QtWidgets.QWidget):
    def __init__(self):
        super().__init__(None, QtCore.Qt.WindowType.FramelessWindowHint | QtCore.Qt.WindowType.Window)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("LumaIsle Setup")
        self.setWindowIcon(QtGui.QIcon(str(icon_path())))
        self.resize(720, 500)
        self._drag = None
        self._proc = None
        self._phase = "ready"  # ready | installing | done | failed
        self._angle = 0.0
        self._update_mode = "--update" in sys.argv[1:]
        self._update_dir = ""
        if self._update_mode:
            try:
                i = sys.argv.index("--update")
                if i + 1 < len(sys.argv):
                    self._update_dir = sys.argv[i + 1]
            except Exception:
                self._update_dir = ""
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self._build_ui()
        self._timer.start()

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(34, 26, 34, 28)
        root.setSpacing(14)

        top = QtWidgets.QHBoxLayout()
        self.logo = QtWidgets.QLabel()
        ico = icon_path()
        pm = QtGui.QPixmap(str(ico)) if ico.suffix.lower() == ".png" else QtGui.QIcon(str(ico)).pixmap(64, 64)
        self.logo.setPixmap(pm.scaled(58, 58, QtCore.Qt.AspectRatioMode.KeepAspectRatio, QtCore.Qt.TransformationMode.SmoothTransformation))
        top.addWidget(self.logo)
        title_col = QtWidgets.QVBoxLayout()
        title_col.setSpacing(1)
        t = QtWidgets.QLabel("LumaIsle")
        t.setStyleSheet("color:#f2f8ff;font-size:26px;font-weight:700;")
        s = QtWidgets.QLabel(f"光屿 · 桌面第二条状态栏     v{APP_VERSION}")
        s.setStyleSheet("color:#9fb4d6;font-size:12px;")
        title_col.addWidget(t)
        title_col.addWidget(s)
        top.addLayout(title_col)
        top.addStretch(1)
        close = QtWidgets.QPushButton("✕")
        close.setFixedSize(32, 32)
        close.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet("QPushButton{border:none;background:transparent;color:#9fb4d6;font-size:16px;border-radius:10px;}QPushButton:hover{background:rgba(255,80,110,0.25);color:white;}")
        close.clicked.connect(self.close)
        top.addWidget(close, alignment=QtCore.Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        self.headline = QtWidgets.QLabel("更新 LumaIsle，把光留在任务栏之上。" if self._update_mode else "把光，放到任务栏之上。")
        self.headline.setStyleSheet("color:#d8ecff;font-size:20px;font-weight:600;margin-top:4px;")
        root.addWidget(self.headline)
        self.sub = QtWidgets.QLabel("检测到更新：将替换当前版本的安装文件，保留你的配置与数据，无需管理员权限。" if self._update_mode else "安装会把这套液态桌面体验放进你的账户目录，无需管理员权限。")
        self.sub.setStyleSheet("color:#92a8c8;font-size:12px;")
        self.sub.setWordWrap(True)
        root.addWidget(self.sub)

        self.panel = QtWidgets.QFrame()
        self.panel.setObjectName("panel")
        self.panel.setStyleSheet(
            "#panel{background:rgba(13,22,40,0.78);border:1px solid rgba(150,205,255,0.20);border-radius:18px;}"
            "QLabel{color:#c7d7ee;font-size:12px;}"
            "QLineEdit{background:rgba(7,13,25,0.9);border:1px solid rgba(130,180,240,0.22);border-radius:10px;color:#e8f5ff;padding:9px 12px;font-size:12px;}"
            "QPushButton#browse{background:rgba(255,255,255,0.07);border:1px solid rgba(160,200,255,0.18);border-radius:10px;color:#cfe6ff;padding:8px 12px;}"
            "QPushButton#browse:hover{background:rgba(120,180,255,0.18);}"
        )
        pl = QtWidgets.QVBoxLayout(self.panel)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.setSpacing(11)
        row = QtWidgets.QHBoxLayout()
        lab = QtWidgets.QLabel("安装位置")
        lab.setFixedWidth(70)
        row.addWidget(lab)
        default_dir = str(Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "LumaIsle")
        self.path_edit = QtWidgets.QLineEdit(self._update_dir or default_dir)
        row.addWidget(self.path_edit, 1)
        browse = QtWidgets.QPushButton("浏览")
        browse.setObjectName("browse")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        pl.addLayout(row)
        self.opt_desktop = QtWidgets.QCheckBox("创建桌面快捷方式")
        self.opt_auto = QtWidgets.QCheckBox("随 Windows 启动 LumaIsle（灵动岛开机自动显示）")
        self.opt_launch = QtWidgets.QCheckBox("安装完成后立即启动 LumaIsle")
        self.opt_desktop.setChecked(False)
        self.opt_auto.setChecked(True)
        self.opt_launch.setChecked(True)
        for cb in (self.opt_desktop, self.opt_auto, self.opt_launch):
            cb.setStyleSheet("QCheckBox{color:#c7d7ee;font-size:12px;spacing:9px;} QCheckBox::indicator{width:16px;height:16px;border-radius:5px;border:1px solid rgba(150,200,255,0.35);background:rgba(255,255,255,0.04);} QCheckBox::indicator:checked{background:#8fd7ff;border:1px solid #b6ecff;}")
            pl.addWidget(cb)
        root.addWidget(self.panel)

        self.status = QtWidgets.QLabel("准备就绪")
        self.status.setStyleSheet("color:#8fb8e8;font-size:12px;")
        root.addWidget(self.status)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet("QProgressBar{background:rgba(255,255,255,0.07);border:none;border-radius:3px;}QProgressBar::chunk{border-radius:3px;background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #7fe6ff,stop:0.55 #9eb7ff,stop:1 #d39aff);}")
        root.addWidget(self.bar)

        btns = QtWidgets.QHBoxLayout()
        btns.addStretch(1)
        self.btn_install = QtWidgets.QPushButton("开始更新" if self._update_mode else "开始安装")
        self.btn_install.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_install.setFixedSize(168, 44)
        self.btn_install.setStyleSheet("QPushButton{border:none;border-radius:22px;color:#08111f;font-size:14px;font-weight:700;background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #86e7ff,stop:0.55 #9fb9ff,stop:1 #e3a6ff);}QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #a9f2ff,stop:0.55 #b7ccff,stop:1 #efbaff);}QPushButton:disabled{background:rgba(150,170,200,0.20);color:#8fa3c0;}")
        self.btn_install.clicked.connect(self._start)
        btns.addWidget(self.btn_install)
        root.addLayout(btns)

    def _browse(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "选择 LumaIsle 安装位置", self.path_edit.text())
        if d:
            self.path_edit.setText(str(Path(d) / "LumaIsle") if Path(d).name.lower() != "lumaisle" else d)

    def _tick(self):
        if self._phase == "installing":
            self._angle = (self._angle + 2.2) % 360.0
            self.bar.setValue(int(self.bar.value()) if self.bar.value() < 92 else 92)
            if self.bar.value() < 20:
                self.bar.setValue(self.bar.value() + 1)
        self.update()

    def _start(self):
        if self._phase == "installing":
            return
        target = self.path_edit.text().strip()
        if not target:
            self.status.setText("请选择安装位置")
            return
        try:
            core = core_installer()
        except Exception as e:
            self._phase = "failed"
            self.status.setText(f"缺少安装核心：{e}")
            return
        tasks = []
        if self.opt_desktop.isChecked():
            tasks.append("desktopicon")
        if self.opt_auto.isChecked():
            tasks.append("autostart")
        args = [str(core), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS", f"/DIR={target}",
                "/TASKS=" + ",".join(tasks)]
        self._phase = "installing"
        self.btn_install.setEnabled(False)
        self.btn_install.setText("安装中…")
        self.status.setText("正在释放 LumaIsle 组件，请稍候…")
        self.bar.setValue(8)
        try:
            self._proc = subprocess.Popen(args, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            self._phase = "failed"
            self.status.setText(f"启动安装核心失败：{e}")
            self.btn_install.setEnabled(True)
            self.btn_install.setText("重试")
            return
        self._po = QtCore.QTimer(self)
        self._po.setInterval(120)
        self._po.timeout.connect(self._poll)
        self._po.start()

    def _poll(self):
        if not self._proc:
            return
        rc = self._proc.poll()
        if rc is None:
            self.bar.setValue(min(92, self.bar.value() + 2))
            return
        self._po.stop()
        if rc in (0, 3010):
            self._phase = "done"
            self.bar.setValue(100)
            self.headline.setText("更新完成，光已就位。" if self._update_mode else "安装完成，光已就位。")
            self.sub.setText("LumaIsle 已更新到所选目录。" if self._update_mode else "LumaIsle 已安装到所选目录。")
            self.status.setText("安装完成")
            self.btn_install.setText("完成")
            self.btn_install.setEnabled(True)
            try:
                self.btn_install.clicked.disconnect()
            except Exception:
                pass
            self.btn_install.clicked.connect(self.close)
            if self.opt_launch.isChecked():
                exe = Path(self.path_edit.text().strip()) / "runtime" / "pythonw.exe"
                script = Path(self.path_edit.text().strip()) / "run.pyw"
                if exe.exists() and script.exists():
                    subprocess.Popen([str(exe), "-B", str(script)], cwd=str(exe.parent.parent))
        else:
            self._phase = "failed"
            self.status.setText(f"安装失败，核心退出码 {rc}")
            self.btn_install.setEnabled(True)
            self.btn_install.setText("重试")

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.MouseButton.LeftButton and e.position().y() < 96:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag = None
        super().mouseReleaseEvent(e)

    def paintEvent(self, ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        r = QtCore.QRectF(self.rect()).adjusted(8, 8, -8, -8)
        path = QtGui.QPainterPath()
        path.addRoundedRect(r, 26, 26)
        bg = QtGui.QLinearGradient(0, 0, self.width(), self.height())
        bg.setColorAt(0.0, QtGui.QColor("#0b1426"))
        bg.setColorAt(0.55, QtGui.QColor("#10182e"))
        bg.setColorAt(1.0, QtGui.QColor("#1b1434"))
        p.fillPath(path, bg)
        p.save()
        p.setClipPath(path)
        g1 = QtGui.QRadialGradient(QtCore.QPointF(self.width() * 0.18, self.height() * 0.05), self.width() * 0.7)
        g1.setColorAt(0.0, QtGui.QColor(90, 200, 255, 70))
        g1.setColorAt(1.0, QtGui.QColor(90, 200, 255, 0))
        p.fillRect(r, g1)
        g2 = QtGui.QRadialGradient(QtCore.QPointF(self.width() * 0.92, self.height() * 0.95), self.width() * 0.72)
        g2.setColorAt(0.0, QtGui.QColor(170, 130, 255, 85))
        g2.setColorAt(1.0, QtGui.QColor(170, 130, 255, 0))
        p.fillRect(r, g2)
        p.restore()
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        rim = QtGui.QLinearGradient(0, 0, self.width(), self.height())
        rim.setColorAt(0.0, QtGui.QColor(220, 245, 255, 120))
        rim.setColorAt(0.5, QtGui.QColor(140, 180, 255, 45))
        rim.setColorAt(1.0, QtGui.QColor(225, 170, 255, 105))
        p.setPen(QtGui.QPen(rim, 1.5))
        p.drawPath(path)
        if self._phase == "installing":
            cx, cy = self.width() - 54, 56
            p.setPen(QtGui.QPen(QtGui.QColor(150, 220, 255, 180), 2.5))
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawArc(QtCore.QRectF(cx - 12, cy - 12, 24, 24), int(-self._angle * 16), 120 * 16)
        p.end()


def main():
    if "--silent" in sys.argv[1:]:
        target = ""
        if "--update" in sys.argv[1:]:
            i = sys.argv.index("--update")
            if i + 1 < len(sys.argv):
                target = sys.argv[i + 1]
        sys.exit(run_silent_update(target))
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("LumaIsle Setup")
    app.setWindowIcon(QtGui.QIcon(str(icon_path())))
    win = GlassInstaller()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
