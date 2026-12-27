# -*- coding: utf-8 -*-
"""应用版本与发布仓库信息（单一版本来源）。"""
from __future__ import annotations

APP_VERSION = "1.5.1.fix"
GITHUB_OWNER = "EquinoxXawa"
GITHUB_REPO = "LumaIsle"
RELEASES_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
LATEST_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"


def version_tuple(value: str) -> tuple[int, int, int]:
    """把 v1.2.3 / 1.2.3 转成可比较元组；无效返回 (0, 0, 0)。"""
    text = str(value or "").strip().lstrip("vV")
    parts = text.split(".")
    try:
        nums = [int(parts[0]), int(parts[1]), int(parts[2])]
    except (ValueError, IndexError):
        return (0, 0, 0)
    return (nums[0], nums[1], nums[2])


def is_newer(candidate: str, current: str = APP_VERSION) -> bool:
    return version_tuple(candidate) > version_tuple(current)
