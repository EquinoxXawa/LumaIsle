# -*- coding: utf-8 -*-
"""安全检查与下载 LumaIsle 更新（尊重用户：不自动下载、不自动安装）。"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from PySide6 import QtCore, QtNetwork

from ..core.config import DATA_DIR, ROOT, cfg
from ..core.version import APP_VERSION, LATEST_API, is_newer


class UpdateService(QtCore.QObject):
    checking = QtCore.Signal()
    available = QtCore.Signal(dict)
    up_to_date = QtCore.Signal(str)
    failed = QtCore.Signal(str)
    download_progress = QtCore.Signal(int, int)
    downloaded = QtCore.Signal(str)
    download_failed = QtCore.Signal(str)

    AUTO_INTERVAL_MS = 6 * 60 * 60 * 1000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mgr = QtNetwork.QNetworkAccessManager(self)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(self.AUTO_INTERVAL_MS)
        self._timer.timeout.connect(self._auto_check)
        self._reply = None
        self._dl_reply = None
        self._checking = False
        self._downloading = False
        self.latest_info: dict = {}
        self.downloaded_path: str = ""
        self.last_error: str = ""
        self.auto_checked_at: float = 0.0

    # ---------------- lifecycle ----------------
    def start(self):
        self.resume()

    def pause(self):
        self._timer.stop()

    def resume(self):
        if not self._timer.isActive():
            self._timer.start()
        QtCore.QTimer.singleShot(9000, self._auto_check)

    def stop(self):
        self._timer.stop()
        for reply in (self._reply, self._dl_reply):
            if reply is not None:
                try:
                    reply.abort()
                except Exception:
                    pass
        self._checking = False
        self._downloading = False

    def _auto_check(self):
        try:
            if bool(cfg.get("update.auto_check", True)):
                self.check(manual=False)
        except Exception:  # noqa: BLE001
            pass

    # ---------------- check ----------------
    def check(self, manual: bool = False):
        if self._checking:
            return
        self._checking = True
        self.last_error = ""
        self.checking.emit()
        req = QtNetwork.QNetworkRequest(QtCore.QUrl(LATEST_API))
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        req.setRawHeader(b"X-GitHub-Api-Version", b"2022-11-28")
        req.setRawHeader(b"User-Agent", f"LumaIsle/{APP_VERSION}".encode())
        try:
            req.setTransferTimeout(15000)
        except Exception:
            pass
        self.auto_checked_at = time.time()
        self._reply = self._mgr.get(req)

        def done():
            reply = self._reply
            self._reply = None
            self._checking = False
            if reply is None:
                return
            try:
                status = reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                raw = bytes(reply.readAll())
                if status is not None and int(status) >= 400:
                    raise RuntimeError(f"HTTP {int(status)}")
                import json
                info = json.loads(raw.decode("utf-8"))
                tag = str(info.get("tag_name") or "").strip()
                if not tag:
                    raise RuntimeError("发布信息缺少版本号")
                if is_newer(tag, APP_VERSION):
                    assets = info.get("assets") or []
                    asset = next((a for a in assets if str(a.get("name", "")).endswith(".exe")), None)
                    if asset is None:
                        raise RuntimeError("该版本没有可下载的安装包")
                    self.latest_info = {
                        "version": tag.lstrip("vV"),
                        "tag": tag,
                        "name": str(info.get("name") or tag),
                        "notes": str(info.get("body") or ""),
                        "html_url": str(info.get("html_url") or ""),
                        "published_at": str(info.get("published_at") or ""),
                        "asset_name": str(asset.get("name") or ""),
                        "asset_url": str(asset.get("browser_download_url") or ""),
                        "asset_size": int(asset.get("size") or 0),
                    }
                    self.available.emit(dict(self.latest_info))
                else:
                    self.up_to_date.emit(APP_VERSION)
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"{type(exc).__name__}: {exc}"
                self.failed.emit(self.last_error)
            finally:
                try:
                    reply.deleteLater()
                except Exception:
                    pass

        self._reply.finished.connect(done)

    # ---------------- download ----------------
    def download(self):
        if self._downloading or self._dl_reply is not None:
            return
        info = self.latest_info or {}
        url = str(info.get("asset_url") or "")
        name = str(info.get("asset_name") or "").replace("/", "_").replace("\\", "_")
        if not url or not name:
            self.download_failed.emit("没有可下载的更新包")
            return
        target_dir = DATA_DIR / "updates"
        target_dir.mkdir(parents=True, exist_ok=True)
        final = target_dir / name
        part = final.with_suffix(final.suffix + ".part")
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        f = open(part, "wb")
        req = QtNetwork.QNetworkRequest(QtCore.QUrl(url))
        req.setRawHeader(b"User-Agent", f"LumaIsle/{APP_VERSION}".encode())
        try:
            req.setTransferTimeout(30000)
        except Exception:
            pass
        self._downloading = True
        self.downloaded_path = ""
        self._dl_reply = self._mgr.get(req)

        def progress(received, total):
            self.download_progress.emit(int(received), int(total))

        def ready(data):
            try:
                f.write(bytes(data))
            except Exception:
                pass

        def done():
            reply = self._dl_reply
            self._dl_reply = None
            self._downloading = False
            try:
                f.close()
            except Exception:
                pass
            if reply is None:
                return
            try:
                err = reply.error()
                status = reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                if err != QtNetwork.QNetworkReply.NetworkError.NoError or (status is not None and int(status) >= 400):
                    raise RuntimeError(f"下载失败（HTTP {status}）: {reply.errorString()}")
                if not part.exists() or part.stat().st_size <= 0:
                    raise RuntimeError("下载文件为空")
                try:
                    final.unlink(missing_ok=True)
                except Exception:
                    pass
                part.replace(final)
                self.downloaded_path = str(final)
                self.downloaded.emit(self.downloaded_path)
            except Exception as exc:  # noqa: BLE001
                try:
                    part.unlink(missing_ok=True)
                except Exception:
                    pass
                self.last_error = str(exc)
                self.download_failed.emit(str(exc))
            finally:
                try:
                    reply.deleteLater()
                except Exception:
                    pass

        self._dl_reply.readyRead.connect(lambda: ready(self._dl_reply.readAll()) if self._dl_reply else None)
        self._dl_reply.downloadProgress.connect(progress)
        self._dl_reply.finished.connect(done)

    def cancel_download(self):
        if self._dl_reply is not None:
            try:
                self._dl_reply.abort()
            except Exception:
                pass

    # ---------------- install ----------------
    def install(self) -> bool:
        """只打开用户已确认的安装包，由安装向导再次确认，不静默覆盖。"""
        path = self.downloaded_path
        if not path or not Path(path).is_file():
            self.download_failed.emit("安装包尚未下载完成")
            return False
        try:
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            # 新版安装器支持 --silent：由刘海屏设置页内触发后台更新，不弹出独立安装窗口。
            subprocess.Popen([str(Path(path)), "--update", str(ROOT), "--silent"],
                             creationflags=flags, close_fds=True)
            return True
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            self.failed.emit(str(exc))
            return False
