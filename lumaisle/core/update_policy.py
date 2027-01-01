"""Signed, repository-scoped full release and hotfix metadata. No network or config access."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import re

from .version import GITHUB_OWNER, GITHUB_REPO
from .publisher import PUBLIC_KEY

REPO = f"{GITHUB_OWNER}/{GITHUB_REPO}"
RELEASE_URL = f"https://github.com/{REPO}/releases"
MARKER = "<!-- lumaisle-policy-v1:"
MAX_SIZE = 1024**3


def version(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}", value
    ):
        raise ValueError("完整版本号必须为 X.Y.Z")
    return tuple(map(int, value.split(".")))


def checksum(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for part in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def canonical(kind, fields):
    return json.dumps(
        [REPO, kind, 1, fields], sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")


def verify(kind, fields, signature):
    if not PUBLIC_KEY:
        raise ValueError("尚未配置发布公钥")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY))
        key.verify(base64.b64decode(signature, validate=True), canonical(kind, fields))
    except (InvalidSignature, TypeError, ValueError) as exc:
        raise ValueError("发布签名无效，已停止更新") from exc


def policy_fields(target, minimum, digest, size, reason=""):
    if version(minimum) > version(target):
        raise ValueError("最低支持版本不能高于发布版本")
    if not isinstance(reason, str) or len(reason) > 160 or any(ord(c) < 32 for c in reason):
        raise ValueError("更新原因必须为不超过 160 字的单行文本")
    if minimum != "0.0.0" and not reason.strip():
        raise ValueError("强制更新必须填写原因")
    if not re.fullmatch("[0-9a-f]{64}", str(digest)) or type(size) is not int or not 0 < size <= MAX_SIZE:
        raise ValueError("更新包摘要或大小无效")
    return dict(target=target, minimum=minimum, sha256=digest, size=size, reason=reason)


def encode(fields, sign):
    envelope = dict(policy=fields, signature=sign("installer", fields))
    raw = json.dumps(envelope, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return MARKER + base64.b64encode(raw).decode("ascii") + " -->"


def parse_release(release, current, installed):
    if release.get("draft") or release.get("prerelease"):
        raise ValueError("不是正式版本")
    tag = str(release.get("tag_name") or "")
    target = tag.removeprefix("v")
    if version(target) <= version(current):
        return {}
    name = f"LumaIsle-{target}-windows-x64.exe"
    url = f"{RELEASE_URL}/download/{tag}/{name}"
    assets = [a for a in release.get("assets", []) if a.get("name") == name]
    if len(assets) != 1 or assets[0].get("browser_download_url") != url:
        raise ValueError("找不到本仓库对应版本的 Windows 安装器")
    asset = assets[0]
    notes = str(release.get("body") or "")
    digest = str(asset.get("digest") or "").removeprefix("sha256:")
    minimum, reason = "0.0.0", ""
    if MARKER in notes:
        if notes.count(MARKER) != 1:
            raise ValueError("更新策略重复")
        notes, token = notes.split(MARKER)
        token = token.strip()
        if len(token) > 4096 or not token.endswith(" -->"):
            raise ValueError("更新策略格式错误")
        envelope = json.loads(base64.b64decode(token[:-4], validate=True))
        fields = envelope["policy"]
        verify("installer", fields, envelope["signature"])
        minimum, reason = fields["minimum"], fields["reason"]
        if not digest:
            digest = fields["sha256"]
        if fields != policy_fields(target, minimum, digest, asset["size"], reason):
            raise ValueError("签名与安装包版本或摘要不一致")
    elif PUBLIC_KEY or installed:
        raise ValueError("缺少正式版发布签名，请前往仓库核实")
    else:
        policy_fields(target, minimum, digest, asset["size"])
    return dict(
        version=target,
        tag=tag,
        notes=notes.strip(),
        html_url=f"{RELEASE_URL}/tag/{tag}",
        asset_url=url,
        asset_name=name,
        asset_size=asset["size"],
        sha256=digest,
        minimum=minimum,
        reason=reason,
        required=bool(installed and version(current) < version(minimum)),
    )
