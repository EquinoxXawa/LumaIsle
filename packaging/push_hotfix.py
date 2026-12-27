# -*- coding: utf-8 -*-
"""一键把当前改动的 lumaisle Python 文件发布为热修复 Release。

示例（在 LumaIsle 仓库根目录）：
    python packaging/push_hotfix.py --dry-run
    python packaging/push_hotfix.py
    python packaging/push_hotfix.py --files lumaisle/services/lyrics.py

流程：自动生成下一个 `1.5.2-hotfix.N` 版本 → 提交并推送 main → 生成带
SHA-256 清单的 `*.hotfix.zip` → 创建 GitHub Release 并上传 zip 与校验文件。
release tag 与 hotfix.json 的 version 相同；运行中的 LumaIsle 会在下一次
实时检查时发现并自动安装，普通更新检查因三元版本相同不会弹出整包更新。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.parse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lumaisle.core.version import APP_VERSION, GITHUB_OWNER, GITHUB_REPO  # noqa: E402


def git(*args: str, check: bool = True):
    exe = shutil.which("git") or r"C:\Users\sunsh\AppData\Local\GitHubDesktop\app-3.6.5\resources\app\git\cmd\git.exe"
    return subprocess.run([exe, "-C", str(ROOT), *args], text=True, capture_output=True, check=check)


def credential_token() -> str:
    data = "protocol=https\nhost=github.com\n\n"
    out = subprocess.run(
        [shutil.which("git") or r"C:\Users\sunsh\AppData\Local\GitHubDesktop\app-3.6.5\resources\app\git\cmd\git.exe",
         "credential", "fill"], input=data, text=True, capture_output=True, check=True
    ).stdout
    for line in out.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1]
    raise SystemExit("无法从 git credential 获取 GitHub token")


def api(method: str, path: str, token: str, payload: dict | None = None) -> dict:
    url = "https://api.github.com" + path
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "LumaIsle-hotfix",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8") or "{}")


def push_with_retry(ref: str = "main") -> None:
    for attempt in range(1, 8):
        r = git("push", "origin", ref, check=False)
        if r.returncode == 0:
            return
        if attempt == 7:
            raise SystemExit(f"git push 失败: {r.stderr.strip()}")
        time.sleep(min(20, attempt * 3))


def changed_py_files() -> list[str]:
    candidates: set[str] = set()
    for args in (("diff", "--name-only", "origin/main"), ("ls-files", "--others", "--exclude-standard")):
        r = git(*args, check=False)
        if r.returncode == 0:
            candidates.update(line.strip() for line in r.stdout.splitlines() if line.strip())
    return sorted(
        f for f in candidates
        if f.startswith("lumaisle/") and f.endswith(".py") and (ROOT / f).is_file()
    )


def next_version(base: str) -> str:
    r = git("tag", "--list", f"v{base}.*", check=False)
    n = 0
    for line in r.stdout.splitlines():
        m = re.fullmatch(re.escape(base) + r"\.(\d+)", line.strip().lstrip("vV"))
        if m:
            n = max(n, int(m.group(1)))
    return f"{base}.{n + 1}"


def build_zip(version: str, files: list[str]) -> Path:
    out_dir = ROOT / "dist"
    out_dir.mkdir(exist_ok=True)
    # 必须以 .hotfix.zip 结尾：已发布客户端的 HotfixService 按该后缀识别补丁资产。
    out = out_dir / f"LumaIsle-{version}.hotfix.zip"
    manifest: dict[str, str] = {}
    for raw in files:
        p = (ROOT / raw).resolve()
        rel = p.relative_to(ROOT).as_posix()
        if not (rel.startswith("lumaisle/") and rel.endswith(".py") and p.is_file()):
            raise SystemExit(f"非法热修复文件: {raw}")
        manifest[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("hotfix.json", json.dumps({"version": version, "files": manifest},
                                              ensure_ascii=False, indent=2))
        for rel in manifest:
            zf.write(ROOT / rel, rel)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    (out.with_suffix(out.suffix + ".sha256")).write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    print(f"hotfix zip: {out}\nsha256: {digest}")
    return out


def upload_asset(upload_url: str, token: str, path: Path) -> None:
    url = upload_url.split("{")[0] + "?name=" + urllib.parse.quote(path.name)
    data = path.read_bytes()
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "LumaIsle-hotfix",
        "Content-Type": "application/octet-stream",
        "Content-Length": str(len(data)),
    })
    with urllib.request.urlopen(req, timeout=300) as resp:
        resp.read()


def main() -> int:
    parser = argparse.ArgumentParser(description="One-click publish LumaIsle hotfix")
    parser.add_argument("--version", default="")
    parser.add_argument("--files", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args()
    version = args.version or next_version(APP_VERSION)
    files = args.files or changed_py_files()
    if not files:
        raise SystemExit("没有发现可热修复的 lumaisle/**/*.py 改动")
    print(f"version={version}\nfiles={files}")
    if args.dry_run:
        return 0
    if not args.build_only:
        if git("status", "--porcelain").stdout.strip():
            git("add", "-A")
            git("commit", "-m", f"hotfix: v{version}")
        push_with_retry("main")
    out = build_zip(version, files)
    if args.build_only:
        return 0
    token = credential_token()
    tag = f"v{version}"
    existing = git("rev-parse", "-q", "--verify", f"refs/tags/{tag}", check=False)
    if existing.returncode != 0:
        git("tag", tag)
        push_with_retry(tag)
    body = (f"## 热修复 v{version}\n\n" +
            "\n".join(f"- `{rel}`" for rel in files) +
            "\n\n运行中的 LumaIsle 会自动检测并安装本热修复；已安装完整包的用户无需重新下载。")
    release = api("POST", f"/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases", token, {
        "tag_name": tag, "target_commitish": "main", "name": f"LumaIsle Hotfix v{version}",
        "body": body, "draft": True, "prerelease": True,
    })
    upload_asset(release["upload_url"], token, out)
    upload_asset(release["upload_url"], token, out.with_suffix(out.suffix + ".sha256"))
    api("PATCH", f"/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/{release['id']}", token,
        {"draft": False, "prerelease": True})
    print(f"published: {release['html_url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
