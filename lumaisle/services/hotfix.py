# -*- coding: utf-8 -*-
"""实时热修复服务。

低内存设计：
- 复用单个 QNetworkAccessManager，不创建线程/子进程轮询；
- 用 ETag 条件请求，304 时零响应体；
- 默认每 3 分钟检查一次（GitHub 匿名 API 限额 60 次/小时），并在网络恢复时立刻补检；
- 下载的 zip 很小，直接流式写入磁盘，校验 SHA-256 后再原子切换到 data/hotfix/。
"""
from __future__ import annotations

import hashlib
import json
import os
import py_compile
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any

from PySide6 import QtCore, QtNetwork

from ..core import bg
from ..core import hotfix_loader
from ..core.config import DATA_DIR, ROOT, cfg
from ..core.version import APP_VERSION, GITHUB_OWNER, GITHUB_REPO

HOTFIX_DIR = DATA_DIR / "hotfix"
STATE_PATH = HOTFIX_DIR / "state.json"
VERSIONS_DIR = HOTFIX_DIR / "versions"
PENDING_DIR = HOTFIX_DIR / "pending"
DEFAULT_INTERVAL_S = 180
MAX_ZIP_BYTES = 8 * 1024 * 1024
HOTFIX_LIST_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases?per_page=10"


def compatible_version(version: str) -> bool:
    """只接收当前基线的正整数补丁号，保留历史版本的兼容限制。"""
    text = str(version or "").strip().lstrip("vV")
    m = re.fullmatch(re.escape(APP_VERSION) + r"\.(\d+)", text)
    if not m:
        return False
    # 1.5.2-hotfix.1 / .2 含已删除的 usage 页面引用，源码已合并其修复，禁止拉取
    return int(m.group(1)) > (2 if APP_VERSION in ("1.5.2-hotfix", "1.6.0") else 0)


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data, encoding="utf-8")
    os.replace(tmp, path)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_rel(rel: str) -> bool:
    parts = Path(rel).parts
    return bool(
        rel.startswith("lumaisle/")
        and rel.endswith(".py")
        and ".." not in parts
        and not Path(rel).is_absolute()
    )


def stage_hotfix(zip_path: Path, expected_digest: str = "", expected_version: str = "") -> str:
    """校验 zip、解压到新版本目录并原子更新 state.json；返回版本号。"""
    if zip_path.stat().st_size > MAX_ZIP_BYTES:
        raise ValueError("热修复包过大")
    if expected_digest:
        algo, _, want = expected_digest.partition(":")
        if algo.lower() != "sha256" or not want:
            raise ValueError("不支持的校验摘要")
        if _sha256_file(zip_path).lower() != want.lower():
            raise ValueError("热修复包 SHA-256 不匹配")
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        if "hotfix.json" not in names:
            raise ValueError("缺少 hotfix.json")
        manifest = json.loads(zf.read("hotfix.json").decode("utf-8"))
        version = str(manifest.get("version") or expected_version or "").strip()
        if not version or not re.fullmatch(r"[0-9A-Za-z._+\-]+", version):
            raise ValueError("热修复版本号无效")
        if expected_version and version != expected_version:
            raise ValueError("热修复版本与 Release 不一致")
        if not compatible_version(version):
            raise ValueError("热修复版本与当前应用版本不兼容")
        files = manifest.get("files")
        if not isinstance(files, dict) or not files:
            raise ValueError("hotfix.json 缺少 files")
        from ..core.update_policy import PUBLIC_KEY, verify
        if PUBLIC_KEY:
            verify('hotfix',dict(version=version,files=files),manifest.get('signature'))
        safe_ver = re.sub(r"[^0-9A-Za-z._\-]", "_", version)
        target = VERSIONS_DIR / safe_ver
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)
        verified: dict[str, str] = {}
        try:
            for rel, digest in files.items():
                if not isinstance(rel, str) or not isinstance(digest, str) or not _safe_rel(rel):
                    raise ValueError(f"非法热修复路径：{rel!r}")
                if rel not in names:
                    raise ValueError(f"热修复包缺少文件：{rel}")
                data = zf.read(rel)
                got = hashlib.sha256(data).hexdigest()
                if got.lower() != digest.lower():
                    raise ValueError(f"文件校验失败：{rel}")
                dest = target / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                py_compile.compile(str(dest), doraise=True)
                verified[rel] = digest.lower()
            # 加载器自身和核心启动文件允许被补丁覆盖，但必须是已校验通过的 py 文件。
            state = {"version": version, "dir": f"versions/{safe_ver}", "files": verified}
            if PUBLIC_KEY:
                state['signature'] = manifest['signature']
            _atomic_write(STATE_PATH, json.dumps(state, ensure_ascii=False, indent=2))
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise
    # 延后重启时，旧进程可能还需按需导入已挂载版本的模块。
    try:
        for item in VERSIONS_DIR.iterdir():
            if item.is_dir() and item.name not in (safe_ver, hotfix_loader.running_version):
                shutil.rmtree(item, ignore_errors=True)
    except Exception:
        pass
    return version


class HotfixService(QtCore.QObject):
    checked = QtCore.Signal(str)
    applied = QtCore.Signal(str)
    failed = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source_checkout = (ROOT / ".git").exists()
        self.running_version = hotfix_loader.running_version
        self.pending_version = ""
        self._applying = False
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.check_now)
        self._wake_timer = QtCore.QTimer(self, singleShot=True, timeout=self.check_now)
        self._nam: QtNetwork.QNetworkAccessManager | None = None
        self._netinfo = None
        self._reply = None
        self._etag = ""
        self._busy = False
        self._last_check = 0.0
        self._download_file = None
        self._download_path: Path | None = None
        self._download_tag = ""
        self._download_digest = ""

    @staticmethod
    def _interval():
        try:
            return min(3600, max(30, int(cfg.get("update.hotfix_interval_s", DEFAULT_INTERVAL_S))))
        except (TypeError, ValueError, OverflowError):
            return DEFAULT_INTERVAL_S

    def start(self):
        # 热修复独立于完整版检查，旧配置中的关闭/忽略选项不再生效。
        if self._timer.isActive():
            return
        try:
            HOTFIX_DIR.mkdir(parents=True, exist_ok=True)
            VERSIONS_DIR.mkdir(parents=True, exist_ok=True)
            PENDING_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        interval = self._interval()
        self._timer.setInterval(interval * 1000)
        self._timer.start()
        # 启动后稍等后台稳定再首检；不阻塞启动。
        self._wake_timer.start(4500)
        # 网络恢复/重新联网时立刻触发（节流到最少 15 秒一次）。
        try:
            from PySide6 import QtNetwork as _QN
            if _QN.QNetworkInformation.loadBackendByFeatures(_QN.QNetworkInformation.Feature.Reachability):
                self._netinfo = _QN.QNetworkInformation.instance()
                self._netinfo.reachabilityChanged.connect(self._on_reachability)
        except Exception:
            self._netinfo = None

    def stop(self):
        self._timer.stop()
        self._wake_timer.stop()
        if self._netinfo is not None:
            self._netinfo.reachabilityChanged.disconnect(self._on_reachability)
            self._netinfo = None
        # abort() 可能同步发出 finished；先断开并清掉引用，不能取消下一次检查。
        reply, self._reply = self._reply, None
        if reply is not None:
            reply.abort()
            reply.deleteLater()
        self._close_download()
        self._busy = self._applying
        self._etag = ""
        self._last_check = 0.0

    def _on_reachability(self, reachability):
        name = str(reachability)
        if "Internet" not in name:
            return
        if time.monotonic() - self._last_check < 15:
            return
        self._wake_timer.start(1500)

    def check_now(self):
        if self._busy:
            return
        now = time.monotonic()
        interval = self._interval()
        if self._last_check and now - self._last_check < max(15, interval * 0.8):
            return
        self._last_check = now
        self._busy = True
        if self._nam is None:
            self._nam = QtNetwork.QNetworkAccessManager(self)
        req = QtNetwork.QNetworkRequest(QtCore.QUrl(HOTFIX_LIST_API))
        req.setRawHeader(b"User-Agent", b"LumaIsle/" + APP_VERSION.encode("utf-8", "ignore"))
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        if self._etag:
            req.setRawHeader(b"If-None-Match", self._etag.encode("utf-8", "ignore"))
        req.setTransferTimeout(15000)
        reply = self._nam.get(req)
        self._reply = reply
        reply.finished.connect(self._on_release_reply)

    def _on_release_reply(self):
        reply = self._reply
        self._reply = None
        if reply is None:
            self._busy = False
            return
        try:
            status = reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if status == 304:
                self.checked.emit("up_to_date")
                return
            if reply.error() != QtNetwork.QNetworkReply.NetworkError.NoError or status != 200:
                self.failed.emit(f"check:{status}:{reply.errorString()}")
                return
            etag = bytes(reply.rawHeader("ETag")).decode("utf-8", "ignore")
            payload = json.loads(bytes(reply.readAll()).decode("utf-8"))
            releases = payload if isinstance(payload, list) else [payload]
            asset = None
            tag = ""
            versions = (self.running_version, self.pending_version, hotfix_loader.active_version())
            floor = max((int(v.rsplit(".", 1)[1]) for v in versions if v), default=0)
            # 当前开发基线已包含 1.6.0.4 的全部模块，不能用发布过的旧文件覆盖源码。
            if self.source_checkout and APP_VERSION == "1.6.0":
                floor = max(floor, 4)
            for release in releases:
                if not isinstance(release, dict) or release.get("draft"):
                    continue
                cur_tag = str(release.get("tag_name") or "").strip().lstrip("vV")
                if not cur_tag:
                    continue
                if not compatible_version(cur_tag):
                    continue
                number = int(cur_tag.rsplit(".", 1)[1])
                if number <= floor or cur_tag == "1.6.0.3":
                    continue
                for item in release.get("assets") or []:
                    name = str(item.get("name") or "")
                    lname = name.lower()
                    if lname.endswith(".hotfix.zip") or lname.endswith("-hotfix.zip"):
                        asset = item
                        tag = cur_tag
                        floor = number
                        break
            if not asset:
                self._etag = etag
                self.checked.emit("up_to_date")
                return
            # 仅缓存无需下载的响应。网络或校验失败后下一轮仍应重试同一版本。
            self._etag = ""
            digest = str(asset.get("digest") or "")
            if not digest.lower().startswith("sha256:") or not asset.get("browser_download_url"):
                self.failed.emit("hotfix digest/url missing")
                return
            self._download_tag = tag
            self._download_digest = digest
            self._download_path = PENDING_DIR / "incoming.zip"
            try:
                self._download_path.unlink(missing_ok=True)
            except Exception:
                pass
            self._download_file = open(self._download_path, "wb")
            req = QtNetwork.QNetworkRequest(QtCore.QUrl(str(asset["browser_download_url"])))
            req.setRawHeader(b"User-Agent", b"LumaIsle/" + APP_VERSION.encode("utf-8", "ignore"))
            req.setAttribute(
                QtNetwork.QNetworkRequest.Attribute.RedirectPolicyAttribute,
                QtNetwork.QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
            )
            req.setTransferTimeout(30000)
            dl = self._nam.get(req)
            self._reply = dl
            dl.readyRead.connect(self._on_download_ready)
            dl.finished.connect(self._on_download_reply)
        except Exception as exc:
            self.failed.emit(f"check-exc:{exc}")
        finally:
            if self._reply is None:
                self._busy = False
            try:
                reply.deleteLater()
            except Exception:
                pass

    def _on_download_ready(self):
        reply = self._reply
        if reply is None or self._download_file is None:
            return
        try:
            data = bytes(reply.readAll())
            if data:
                self._download_file.write(data)
        except Exception:
            pass

    def _close_download(self):
        if self._download_file is not None:
            try:
                self._download_file.close()
            except Exception:
                pass
            self._download_file = None

    def _on_download_reply(self):
        reply = self._reply
        if reply is None:
            return
        self._reply = None
        try:
            if reply is not None:
                try:
                    data = bytes(reply.readAll())
                    if data and self._download_file is not None:
                        self._download_file.write(data)
                except Exception:
                    pass
            self._close_download()
            if reply is None or reply.error() != QtNetwork.QNetworkReply.NetworkError.NoError:
                # 下载失败通常只是瞬时网络/502：不能永久拉黑该版本，也不能卡住 _busy。
                self._busy = False
                self.failed.emit("download")
                return
            if self._download_path is None:
                self._busy = False
                return
            path = self._download_path

            def work():
                return stage_hotfix(path, self._download_digest, self._download_tag)

            self._applying = True
            bg.run_bg(
                work,
                on_done=lambda ver: self._on_hotfix_applied(str(ver)),
                on_error=lambda exc: self._on_hotfix_error(str(exc)),
            )
        except Exception as exc:
            self._applying = False
            self.failed.emit(f"apply-exc:{exc}")
            self._busy = False
        finally:
            if reply is not None:
                try:
                    reply.deleteLater()
                except Exception:
                    pass

    def _on_hotfix_applied(self, version: str):
        self._applying = self._busy = False
        try:
            if self._download_path is not None:
                self._download_path.unlink(missing_ok=True)
        except Exception:
            pass
        if version:
            self.pending_version = version
            self.applied.emit(version)

    def _on_hotfix_error(self, message: str):
        self._applying = self._busy = False
        try:
            if self._download_path is not None:
                self._download_path.unlink(missing_ok=True)
        except Exception:
            pass
        self.failed.emit(f"apply:{message}")
