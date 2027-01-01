# -*- coding: utf-8 -*-
"""启动期热修复加载器：从 data/hotfix/state.json 指向的覆盖目录按需加载补丁模块。

补丁只允许覆盖 ``lumaisle/**/*.py`` 单个模块文件；不执行任意脚本或动态代码。
所有文件在安装前已经通过 SHA-256 与语法校验，加载阶段再次校验，失败自动回退原版。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

from .version import APP_VERSION

ROOT = Path(__file__).resolve().parents[2]
HOTFIX_DIR = ROOT / "data" / "hotfix"
STATE_PATH = HOTFIX_DIR / "state.json"


def compatible_version(version: str) -> bool:
    """旧版本残留的热修复不能覆盖新完整版模块。"""
    text = str(version or "").strip().lstrip("vV")
    m = re.fullmatch(re.escape(APP_VERSION) + r"\.(\d+)", text)
    if not m:
        return False
    # 1.5.2-hotfix.1 / .2 的覆盖层仍引用已移除的 usage 页面，源码已包含其修复，禁止再加载。
    # 1.6.0 起的正式版本允许任意从 1 开始的修复序号（旧版本残留的 1.5.2-hotfix.1/.2 仍被拒绝）。
    return int(m.group(1)) > (2 if APP_VERSION in ('1.5.2-hotfix','1.6.0') else 0)


def read_state() -> dict[str, Any] | None:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if (isinstance(data, dict) and isinstance(data.get("files"), dict)
                and compatible_version(str(data.get("version") or ""))):
            return data
    except Exception:
        pass
    return None


def active_version() -> str:
    state = read_state()
    return str(state.get("version") or "") if state else ""


def _sha256(path: Path) -> str:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


class _HotfixFinder:
    """只接管 state.json 中列出的模块名，不存在时交回默认 PathFinder。"""

    def __init__(self, modules: dict[str, Path]):
        self.modules = modules

    def find_spec(self, fullname, path=None, target=None):
        file = self.modules.get(fullname)
        if file is None:
            return None
        try:
            if not file.is_file():
                return None
            return importlib.util.spec_from_file_location(fullname, str(file))
        except Exception:
            return None


def load_manifest() -> tuple[Path, dict[str, str], str] | None:
    state = read_state()
    if not state:
        return None
    version = str(state.get("version") or "")
    if not compatible_version(version):
        return None
    base = (HOTFIX_DIR / str(state.get("dir") or "")).resolve()
    try:
        base.relative_to(HOTFIX_DIR.resolve())
    except Exception:
        return None
    if not base.is_dir():
        return None
    from .update_policy import PUBLIC_KEY, verify
    if PUBLIC_KEY:
        try:
            verify('hotfix',dict(version=version,files=state['files']),state.get('signature'))
        except (ValueError,TypeError,ImportError):
            return None
    files: dict[str, str] = {}
    for rel, expected in state.get("files", {}).items():
        if not isinstance(rel, str) or not isinstance(expected, str):
            return None
        parts = Path(rel).parts
        if (
            not rel.startswith("lumaisle/")
            or not rel.endswith(".py")
            or ".." in parts
            or Path(rel).is_absolute()
        ):
            return None
        target = base / rel
        if not target.is_file() or _sha256(target).lower() != expected.lower():
            return None
        files[rel] = expected
    if not files:
        return None
    return base, files, version


# 与磁盘上的待重启版本分开记录，不能把刚下载的补丁当作已加载。
running_version = ""


def install() -> str:
    """把有效热修复模块加入 sys.meta_path 最前；返回生效版本或空字符串。"""
    global running_version
    manifest = load_manifest()
    if not manifest:
        return ""
    base, files, version = manifest
    modules: dict[str, Path] = {}
    for rel in files:
        modname = rel[:-3].replace("/", ".")
        modules[modname] = base / rel
    # 避免重复安装
    for finder in sys.meta_path:
        if isinstance(finder, _HotfixFinder):
            return running_version
    sys.meta_path.insert(0, _HotfixFinder(modules))
    running_version = version
    return version
