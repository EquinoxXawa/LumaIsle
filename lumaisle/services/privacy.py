# -*- coding: utf-8 -*-
"""Windows 隐私设备使用状态（麦克风 / 摄像头）。

读取 HKCU CapabilityAccessManager ConsentStore 的 LastUsedTimeStart/Stop。
只读，不修改任何系统设置；用于灵动岛指示灯和系统检测页。
"""
from __future__ import annotations

import os
import json
import time
import winreg
from pathlib import Path

from PySide6 import QtCore

_ROOT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
_KINDS = (
    ("microphone", "麦克风", "mic"),
    ("webcam", "摄像头", "cam"),
    ("graphicsCaptureProgrammatic", "屏幕共享", "screen"),
    ("graphicsCaptureWithoutBorder", "屏幕录制", "screen"),
)
_HISTORY_PATH = Path(__file__).resolve().parents[2] / "data" / "privacy_history.json"

_APP_ALIASES = {
    "Microsoft.WindowsCamera": "Windows 相机",
    "Microsoft.WindowsSoundRecorder": "Windows 录音机",
    "Microsoft.ScreenSketch": "截图工具",
    "MicrosoftWindows.Client.CBS": "Windows 截图",
    "Microsoft.Teams": "Microsoft Teams",
    "Microsoft.SkypeApp": "Skype",
    "Microsoft.WindowsCalculator": "计算器",
    "Microsoft.ZuneMusic": "媒体播放器",
    "Microsoft.YourPhone": "手机连接",
    "Microsoft.PowerToys": "PowerToys",
}


def friendly_app(app: str | None) -> str:
    """把注册表里的应用包名转换成更容易看懂的显示名。"""
    name = (app or "").strip() or "未知应用"
    if name.lower().endswith(".exe"):
        name = name[:-4]
    base = name.split("_", 1)[0]
    alias = _APP_ALIASES.get(base)
    if alias:
        return alias
    if base in ("svchost", "System", "Registry"):
        return f"系统服务（{base}）"
    if "." in base:
        base = base.rsplit(".", 1)[-1]
    return base or "未知应用"


class PrivacyService(QtCore.QObject):
    changed = QtCore.Signal(list)
    history_changed = QtCore.Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[dict] = []
        self.history: list[dict] = self._load_history()
        self._history_timer = QtCore.QTimer(self)
        self._history_timer.setInterval(60_000)
        self._history_timer.timeout.connect(self._trim_history)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.poll)

    def start(self):
        self.poll()
        self._timer.start()
        self._history_timer.start()

    def stop(self):
        self._timer.stop()
        self._history_timer.stop()

    @staticmethod
    def _load_history() -> list[dict]:
        try:
            raw = json.loads(_HISTORY_PATH.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return []
            cutoff = time.time() - 24 * 3600
            return [x for x in raw if isinstance(x, dict) and float(x.get("ts") or 0) >= cutoff][-400:]
        except Exception:
            return []

    def _save_history(self):
        try:
            _HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            _HISTORY_PATH.write_text(json.dumps(self.history[-400:], ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _trim_history(self):
        cutoff = time.time() - 24 * 3600
        trimmed = [x for x in self.history if float(x.get("ts") or 0) >= cutoff][-400:]
        if trimmed != self.history:
            self.history = trimmed
            self._save_history()
            self.history_changed.emit(list(self.history))

    @staticmethod
    def _key(item: dict) -> tuple:
        return (str(item.get("kind") or ""), str(item.get("app") or "").lower())

    def _record_change(self, old: list[dict], new: list[dict]):
        old_map = {self._key(x): x for x in old}
        new_map = {self._key(x): x for x in new}
        now = time.time()
        changed = False
        for key, item in new_map.items():
            if key not in old_map:
                self.history.append({"ts": now, "event": "start", "kind": item.get("kind"),
                                     "device": item.get("device"), "app": item.get("app")})
                changed = True
        for key, item in old_map.items():
            if key not in new_map:
                self.history.append({"ts": now, "event": "stop", "kind": item.get("kind"),
                                     "device": item.get("device"), "app": item.get("app")})
                changed = True
        if changed:
            self.history = self.history[-400:]
            self._save_history()
            self.history_changed.emit(list(self.history))

    @staticmethod
    def _app_tokens(app: str | None) -> list[str]:
        name = (app or "").strip()
        if not name:
            return []
        base = os.path.basename(name.replace("\\", "/")) or name
        if base.lower().endswith(".exe"):
            base = base[:-4]
        head = base.split("_", 1)[0]
        tokens = []
        for cand in (head, head.rsplit(".", 1)[-1] if "." in head else head):
            cand = cand.strip().lower()
            if len(cand) >= 4 and cand not in tokens and cand not in ("svchost", "system", "registry", "windows"):
                tokens.append(cand)
        return tokens

    def find_processes(self, app: str | None) -> list:
        try:
            import psutil
        except Exception:
            return []
        tokens = self._app_tokens(app)
        if not tokens:
            return []
        found = []
        for p in psutil.process_iter(["pid", "name", "exe"]):
            try:
                nm = (p.info.get("name") or "").lower()
                exe = (p.info.get("exe") or "").lower()
                if any(t in nm or t in exe for t in tokens):
                    found.append(p)
            except Exception:
                continue
        return found

    def end_process(self, app: str | None) -> tuple[bool, str]:
        procs = self.find_processes(app)
        if not procs:
            return False, "未找到对应的占用进程"
        for p in procs:
            try:
                p.terminate()
            except Exception:
                pass
        gone, alive = __import__("psutil").wait_procs(procs, timeout=1.5)
        for p in alive:
            try:
                p.kill()
            except Exception:
                pass
        return True, f"已结束 {len(procs)} 个进程"

    @staticmethod
    def _active(hive, path: str) -> str | None:
        """活动的 LastUsedTimeStart 对应应用名（目录名或 exe 名）。"""
        try:
            key = winreg.OpenKey(hive, path)
        except OSError:
            return None
        active = []
        try:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                i += 1
                if name == "LastUsedTimeStart":
                    try:
                        start = int(value)
                    except Exception:
                        start = 0
                    if start <= 0:
                        continue
                    try:
                        stop, _ = winreg.QueryValueEx(key, "LastUsedTimeStop")
                        stop = int(stop)
                    except Exception:
                        stop = 0
                    # Stop=0 表示当前仍在使用；过滤崩溃/卸载后残留的超老记录。
                    now_ft = int((time.time() + 11644473600) * 10_000_000)
                    if (stop == 0 or stop < start) and now_ft - start < 12 * 3600 * 10_000_000:
                        active.append(start)
        finally:
            winreg.CloseKey(key)
        if not active:
            return None
        return os.path.basename(path) or path

    def _scan_kind(self, kind: str, label: str, short: str) -> list[dict]:
        out = []
        base = rf"{_ROOT}\{kind}"
        # 直接子项（打包应用 / 系统组件）和 NonPackaged 下的 exe 路径
        for prefix in (base, rf"{base}\NonPackaged"):
            try:
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, prefix)
            except OSError:
                continue
            names = []
            try:
                i = 0
                while True:
                    try:
                        names.append(winreg.EnumKey(key, i))
                    except OSError:
                        break
                    i += 1
            finally:
                winreg.CloseKey(key)
            if prefix == base:
                # 根项本身记录浅层容器，不单独当作活动设备。
                pass
            for n in names:
                path = rf"{prefix}\{n}"
                # 子项里也可能自身有状态；嵌套目录逐级检查一层
                app = self._active(winreg.HKEY_CURRENT_USER, path)
                if app and app not in ("NonPackaged",):
                    out.append({"device": label, "kind": short, "app": app})
                elif prefix == rf"{base}\NonPackaged":
                    pass
                else:
                    # 一些应用把 exe 放在更深的子目录
                    try:
                        k2 = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
                    except OSError:
                        continue
                    try:
                        j = 0
                        while True:
                            try:
                                sub = winreg.EnumKey(k2, j)
                            except OSError:
                                break
                            j += 1
                            if sub == "NonPackaged":
                                continue
                            app2 = self._active(winreg.HKEY_CURRENT_USER, rf"{path}\{sub}")
                            if app2:
                                out.append({"device": label, "kind": short, "app": app2})
                    finally:
                        winreg.CloseKey(k2)
        return out

    def poll(self):
        items = []
        seen = set()
        for kind, label, short in _KINDS:
            for it in self._scan_kind(kind, label, short):
                key = (it["kind"], it["app"])
                if key not in seen:
                    seen.add(key)
                    items.append(it)
        if items != self.items:
            old = list(self.items)
            self._record_change(old, items)
            self.items = items
            self.changed.emit(list(items))
