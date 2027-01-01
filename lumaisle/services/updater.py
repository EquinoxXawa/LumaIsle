"""正常版按需下载；只有签名的最低支持版本能触发安装版强制升级。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from PySide6 import QtCore, QtNetwork
from ..core.config import DATA_DIR, ROOT, cfg
from ..core.version import APP_VERSION, LATEST_API
from ..core.update_policy import PUBLIC_KEY, parse_release, checksum, version
from ..core.bg import run_bg


class UpdateService(QtCore.QObject):
    checking = QtCore.Signal()
    available = QtCore.Signal(dict)
    up_to_date = QtCore.Signal(str)
    failed = QtCore.Signal(str)
    download_progress = QtCore.Signal(int, int)
    downloaded = QtCore.Signal(str)
    download_failed = QtCore.Signal(str)
    required_changed = QtCore.Signal(dict)
    installing = QtCore.Signal()
    AUTO_INTERVAL_MS = 6 * 60 * 60 * 1000
    OFFLINE_LIMIT = 72 * 3600

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mgr = QtNetwork.QNetworkAccessManager(self)
        self._timer = QtCore.QTimer(self, interval=self.AUTO_INTERVAL_MS, timeout=self._auto_check)
        self._deadline = QtCore.QTimer(self, singleShot=True, interval=30000, timeout=self._timeout)
        self._initial_check = QtCore.QTimer(self, singleShot=True, timeout=self._auto_check)
        self._expiry = QtCore.QTimer(self, singleShot=True, timeout=self._expire)
        self._reply = self._dl_reply = None
        self._checking = self._downloading = self._verifying = self._stopped = False
        self.latest_info = {}
        self.downloaded_path = self.last_error = ""
        self.auto_checked_at = 0.0
        self.installed = (ROOT / "runtime/pythonw.exe").is_file() and not (ROOT / ".git").exists()
        self._cache = DATA_DIR / "updates" / "policy.json"

    @property
    def required(self):
        return bool(self.latest_info.get("required"))

    def start(self):
        self._stopped = False
        if self.installed and PUBLIC_KEY:
            try:
                stamp, release = json.loads(self._cache.read_text(encoding="utf8"))
                if 0 <= time.time() - stamp < self.OFFLINE_LIMIT:
                    self.accept(release, cached_at=stamp)
            except (OSError, TypeError, AttributeError, KeyError, ValueError):
                pass
        self.resume()

    def pause(self):
        if not self.installed:
            self._timer.stop()

    def resume(self):
        if not self._timer.isActive():
            self._timer.start()
        if not self._initial_check.isActive() and not self.auto_checked_at:
            self._initial_check.start(1200 if self.required else 9000)

    def stop(self):
        self._stopped = True
        for timer in (self._timer, self._initial_check, self._expiry, self._deadline):
            timer.stop()
        for reply in (self._reply, self._dl_reply):
            if reply is not None:
                reply.abort()

    def _timeout(self):
        if self._reply is not None:
            self._reply.abort()

    def _auto_check(self):
        if cfg.get("update.auto_check", True) or (self.installed and PUBLIC_KEY):
            self.check()

    def _expire(self):
        if self.required:
            self._set_info({})
            self.failed.emit("离线强制策略已过期，请联网重新检查。")

    def _set_info(self, info):
        old = self.latest_info
        self.latest_info = info
        if info.get("sha256") != old.get("sha256") or info.get("version") != old.get("version"):
            self.downloaded_path = ""
            self.cancel_download()
        if old.get("required") and not self.required:
            self._expiry.stop()
            self.required_changed.emit({})

    def accept(self, release, manual=False, cached_at=None):
        info = parse_release(release, APP_VERSION, self.installed)
        if self.required and (not info or version(info["version"]) < version(self.latest_info["version"])):
            raise ValueError("收到较旧的更新信息，请重新检查")
        if cached_at is not None and not info.get("required"):
            return
        if cached_at is None and self.installed and PUBLIC_KEY:
            try:
                self._cache.parent.mkdir(parents=True, exist_ok=True)
                tmp = self._cache.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps([time.time(), release if info.get("required") else {}]), encoding="utf8"
                )
                os.replace(tmp, self._cache)
            except OSError:
                pass
        if not manual and not info.get("required") and not cfg.get("update.auto_check", True):
            if self.required:
                self._set_info({})
                self.up_to_date.emit(APP_VERSION)
            return
        self._set_info(info)
        if not info:
            self.up_to_date.emit(APP_VERSION)
            return
        self.available.emit(dict(info, manual=manual))
        if self.required:
            ttl = self.OFFLINE_LIMIT - (time.time() - cached_at if cached_at is not None else 0.0)
            self._expiry.start(max(1, int(ttl * 1000)))
            self.required_changed.emit(dict(info))
            if cached_at is None and not self.downloaded_path:
                self.download()

    def check(self, manual=False):
        if self._checking or self._downloading or self._verifying or self._stopped:
            return
        self._checking = True
        silent = not manual and not self.required and not cfg.get("update.auto_check", True)
        self.last_error = ""
        if not silent:
            self.checking.emit()
        req = QtNetwork.QNetworkRequest(QtCore.QUrl(LATEST_API))
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        req.setRawHeader(b"User-Agent", f"LumaIsle/{APP_VERSION}".encode())
        req.setTransferTimeout(15000)
        self.auto_checked_at = time.time()
        reply = self._reply = self._mgr.get(req)
        self._deadline.start()

        def done():
            self._deadline.stop()
            self._reply = None
            self._checking = False
            try:
                if self._stopped:
                    return
                status = reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                if status != 200 or reply.error() != QtNetwork.QNetworkReply.NetworkError.NoError:
                    raise ValueError(f"无法读取发布信息（HTTP {status}）")
                raw = bytes(reply.readAll())
                if len(raw) > 2 * 1024**2:
                    raise ValueError("发布信息过大")
                self.accept(json.loads(raw), manual)
            except Exception as exc:
                self.last_error = str(exc)
                if not silent:
                    self.failed.emit(self.last_error)
            finally:
                reply.deleteLater()

        reply.finished.connect(done)

    def download(self):
        if self._checking or self._downloading or self._verifying or self._stopped:
            return
        info = self.latest_info.copy()
        if not info:
            self.download_failed.emit("请先检查更新")
            return
        final = DATA_DIR / "updates" / info["asset_name"]
        try:
            final.parent.mkdir(parents=True, exist_ok=True)
            import tempfile

            f = tempfile.NamedTemporaryFile(dir=final.parent, suffix=".part", delete=False)
        except OSError:
            self.download_failed.emit("下载目录不可写，请检查磁盘空间和权限。")
            return
        part = Path(f.name)
        digest = hashlib.sha256()
        errors = []
        req = QtNetwork.QNetworkRequest(QtCore.QUrl(info["asset_url"]))
        req.setTransferTimeout(30000)
        req.setAttribute(
            QtNetwork.QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QtNetwork.QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        self._downloading = True
        self.downloaded_path = ""
        reply = self._dl_reply = self._mgr.get(req)
        reply.setReadBufferSize(2 * 1024 * 1024)

        def ready():
            if errors or f.closed:
                return
            try:
                chunk = bytes(reply.readAll())
                if f.tell() + len(chunk) > info["asset_size"] or f.write(chunk) != len(chunk):
                    raise OSError("大小不符")
                digest.update(chunk)
            except OSError:
                errors.append("写入失败或文件过大，请检查磁盘后重试")
                reply.abort()

        def done():
            self._dl_reply = None
            self._downloading = False
            try:
                if self._stopped or self.latest_info != info:
                    return
                if (
                    reply.error() != QtNetwork.QNetworkReply.NetworkError.NoError
                    or reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute) != 200
                ):
                    raise ValueError(errors[0] if errors else "下载中断，请重试")
                ready()
                f.close()
                if (
                    errors
                    or part.stat().st_size != info["asset_size"]
                    or digest.hexdigest() != info["sha256"]
                ):
                    raise ValueError("安装包校验失败，未安装")
                os.replace(part, final)
                self.downloaded_path = str(final)
                self.downloaded.emit(self.downloaded_path)
            except (OSError, ValueError) as exc:
                self.last_error = str(exc)
                self.download_failed.emit(self.last_error)
            finally:
                try:
                    f.close()
                except OSError:
                    pass
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    pass
                reply.deleteLater()

        reply.readyRead.connect(ready)
        reply.downloadProgress.connect(
            lambda received, total: self.download_progress.emit(int(received), info["asset_size"])
        )
        reply.finished.connect(done)

    def cancel_download(self):
        if self._dl_reply is not None:
            self._dl_reply.abort()

    def install(self):
        if self._verifying or self._stopped:
            return False
        info = self.latest_info.copy()
        path = Path(self.downloaded_path)
        if not info or path != DATA_DIR / "updates" / info["asset_name"] or not path.is_file():
            self.download_failed.emit("请重新下载安装包")
            return False
        self._verifying = True

        def failed(_):
            self._verifying = False
            if self._stopped:
                return
            self.downloaded_path = ""
            self.download_failed.emit("安装器校验或启动失败，请重新下载。")

        def launch(actual):
            self._verifying = False
            if self._stopped or self.latest_info != info:
                return
            if actual != info["sha256"]:
                return failed(None)
            try:
                # 源码目录只启动交互向导，绝不覆盖开发工作区。
                args = [str(path)] + (["--update", str(ROOT), "--silent"] if self.installed else [])
                subprocess.Popen(args, creationflags=0x00000008 | 0x00000200, close_fds=True)
                self.installing.emit()
            except OSError:
                failed(None)

        run_bg(checksum, path, on_done=launch, on_error=failed)
        return True
