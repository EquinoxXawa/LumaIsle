# -*- coding: utf-8 -*-
"""Build and publish a LumaIsle GitHub Release.

Usage:
    python packaging/release.py                 # bump patch from latest release
    python packaging/release.py --version 1.3.0 # explicit version
    python packaging/release.py --skip-build     # upload existing dist assets

The script:
  1. resolves version from latest GitHub release (or --version),
  2. updates version references in packaging/README,
  3. builds the standard Inno installer (Python 3.12 + uv),
  4. builds the PySide6 custom installer shell,
  5. writes dist/SHA256SUMS.txt,
  6. commits + pushes main, creates/pushes tag vX.Y.Z,
  7. creates a public GitHub Release and uploads both installers + checksums.

Credentials come from `git credential fill` for github.com; no token is stored.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"
DIST = ROOT / "dist"
OWNER = "EquinoxXawa"
REPO = "LumaIsle"
INNO = Path(r"C:\Users\sunsh\AppData\Local\Programs\Inno Setup 6\ISCC.exe")
PY312 = Path(r"C:\Users\sunsh\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe")
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
GIT_CANDIDATES = [
    Path(r"C:\Users\sunsh\AppData\Local\GitHubDesktop\app-3.6.5\resources\app\git\cmd\git.exe"),
]
RELEASE_BODY = """## LumaIsle（光屿）v{version}

Windows 10 / 11 x64 液态毛玻璃灵动岛桌面控制中心。

### 功能亮点
- 音乐播放与歌词：逐字卡拉 OK、翻译、字号/时间偏移、胶囊自适应
- 消息中心：QQ / 微信 / 邮件通知汇总与内容展示
- 天气预报、24 小时 / 7 日预报与多城市切换
- 网络代理：Clash 状态、节点、流量、TUN 与系统代理控制
- 系统检测：CPU / GPU / 内存 / 网络 / 磁盘与高占用进程
- 设备电量、控制中心、剪贴板 / 文件暂存、实时翻译、用量统计
- 隐私提醒：麦克风 / 摄像头 / 屏幕共享 / 录制的指示灯与 24h 访问记录
- 液态玻璃外观、BrimDeck 主题与多套配色

### 安装包
- `LumaIsle-Setup-Custom-{version}.exe`：推荐，带液态玻璃安装向导（推荐）
- `lumaisle-{version}-windows-x64-setup.exe`：标准 Inno Setup 安装包
- `SHA256SUMS.txt`：安装包校验值

### 安装说明
1. 下载并运行 `LumaIsle-Setup-Custom-{version}.exe`。
2. 选择安装目录与是否开机自启。
3. 安装完成后 LumaIsle 将自动启动并常驻屏幕顶部。

> 本版本为社区开源项目，源码见仓库。软件未签名，首次运行如遇 SmartScreen 提示请确认文件来源后选择“仍要运行”。
"""


def find_git() -> str:
    found = shutil.which("git")
    if found:
        return found
    for p in GIT_CANDIDATES:
        if p.exists():
            return str(p)
    raise FileNotFoundError("git executable not found")


def git(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run([find_git(), "-C", str(ROOT), *args], text=True,
                            capture_output=True, encoding="utf-8", errors="replace")
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr or result.stdout}")
    return result


def retry_git(args: list[str], attempts: int = 6) -> None:
    last = ""
    for i in range(1, attempts + 1):
        result = git(args, check=False)
        if result.returncode == 0:
            print(f"[git] {' '.join(args)} OK (attempt {i})")
            return
        last = result.stderr or result.stdout
        print(f"[git] attempt {i} failed: {last.strip().splitlines()[-1] if last.strip() else 'unknown'}")
        time.sleep(4)
    raise RuntimeError(f"git {' '.join(args)} failed after {attempts} attempts: {last}")


def get_token() -> str:
    proc = subprocess.run([find_git(), "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                          text=True, capture_output=True)
    values = {}
    for line in proc.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            values[k] = v
    token = values.get("password")
    if not token:
        raise RuntimeError("No GitHub credential available via git credential fill")
    return token


def api(method: str, path: str, token: str, payload: dict | None = None, timeout: int = 60):
    url = f"https://api.github.com{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "LumaIsle-release",
        "Accept": "application/vnd.github+json",
    }
    if data is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"GitHub API {method} {path} -> {exc.code}: {body}") from exc


def latest_version(token: str) -> tuple[str, int, int, int] | None:
    releases = api("GET", f"/repos/{OWNER}/{REPO}/releases?per_page=10", token)
    versions = []
    for rel in releases if isinstance(releases, list) else []:
        m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", rel.get("tag_name", ""))
        if m and not rel.get("draft"):
            versions.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    if not versions:
        return None
    v = max(versions)
    return f"{v[0]}.{v[1]}.{v[2]}", *v


def bump_patch(version: str) -> str:
    a, b, c = (int(x) for x in version.split("."))
    return f"{a}.{b}.{c + 1}"


def update_version_files(version: str) -> bool:
    changed = False
    gui = PACKAGING / "lumaisle_installer_gui.py"
    text = gui.read_text(encoding="utf-8")
    new, n = re.subn(r'APP_VERSION\s*=\s*"[^"]+"', f'APP_VERSION = "{version}"', text, count=1)
    if n != 1:
        raise RuntimeError("APP_VERSION not found in lumaisle_installer_gui.py")
    if new != text:
        gui.write_text(new, encoding="utf-8")
        changed = True
    build = PACKAGING / "build_installer.py"
    text = build.read_text(encoding="utf-8")
    new, n = re.subn(r'(parser\.add_argument\("--version",\s*default=")([^"]+)("\))',
                     lambda m: m.group(1) + version + m.group(3), text, count=1)
    if n != 1:
        raise RuntimeError("default --version not found in build_installer.py")
    if new != text:
        build.write_text(new, encoding="utf-8")
        changed = True
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    new = text.replace("build_installer.py --version 1.", f"build_installer.py --version {version} ") if False else text
    new, n = re.subn(r'(build_installer\.py --version )\d+\.\d+\.\d+', lambda m: m.group(1) + version, text, count=1)
    if n == 1 and new != text:
        readme.write_text(new, encoding="utf-8")
        changed = True
    return changed


def run(cmd: list[str], cwd: Path = ROOT, env: dict | None = None, timeout: int = 900) -> None:
    print("[run]", " ".join(str(x) for x in cmd), flush=True)
    subprocess.run(cmd, cwd=str(cwd), env=env, check=True, timeout=timeout)


def build_installers(version: str) -> tuple[Path, Path, Path]:
    if not PY312.exists():
        raise FileNotFoundError(f"Python 3.12 not found: {PY312}")
    if not INNO.exists():
        raise FileNotFoundError(f"Inno Setup ISCC not found: {INNO}")
    if not VENV_PY.exists():
        raise FileNotFoundError(f"Project venv not found: {VENV_PY}")
    env = os.environ.copy()
    env["PATH"] = str(ROOT / ".venv" / "Scripts") + os.pathsep + env.get("PATH", "")
    # Standard Inno installer (bundled CPython 3.12 runtime)
    run([str(PY312), str(PACKAGING / "build_installer.py"), "--version", version,
         "--iscc", str(INNO), "--output", str(DIST)], env=env, timeout=1200)
    standard = DIST / f"lumaisle-{version}-windows-x64-setup.exe"
    if not standard.exists():
        raise FileNotFoundError(standard)
    # Custom liquid-glass installer shell (PyInstaller onefile)
    run([str(VENV_PY), "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
         "--name", "LumaIsle-Setup-Custom", "--icon", str(ROOT / "assets/brand/lumaisle.ico"),
         "--add-binary", f"{standard};payload",
         "--add-data", f"{ROOT / 'assets/brand/lumaisle.ico'};assets/brand",
         "--add-data", f"{ROOT / 'assets/brand/lumaisle_256.png'};assets/brand",
         "--distpath", str(DIST), "--workpath", str(ROOT / "build/pyinstaller-shell"),
         "--specpath", str(ROOT / "build"), str(PACKAGING / "lumaisle_installer_gui.py")],
        env=env, timeout=900)
    built_custom = DIST / "LumaIsle-Setup-Custom.exe"
    custom = DIST / f"LumaIsle-Setup-Custom-{version}.exe"
    if not built_custom.exists():
        raise FileNotFoundError(built_custom)
    custom.write_bytes(built_custom.read_bytes())
    # checksums
    sums = DIST / "SHA256SUMS.txt"
    lines = []
    for asset in (standard, custom):
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()
        lines.append(f"{digest}  {asset.name}")
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return standard, custom, sums


def upload_asset(upload_url: str, token: str, path: Path) -> None:
    url = upload_url.split("{")[0] + "?name=" + urllib.parse.quote(path.name)
    size = path.stat().st_size
    last = ""
    for attempt in range(1, 6):
        try:
            conn = http.client.HTTPSConnection("uploads.github.com", timeout=900)
            headers = {
                "Authorization": f"Bearer {token}",
                "User-Agent": "LumaIsle-release",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/octet-stream",
                "Content-Length": str(size),
            }
            with path.open("rb") as fh:
                conn.request("POST", url.split("uploads.github.com", 1)[1], body=fh, headers=headers)
                resp = conn.getresponse()
                body = resp.read().decode("utf-8", "replace")
            conn.close()
            if resp.status in (200, 201):
                print(f"[upload] {path.name} OK ({size} bytes)", flush=True)
                return
            last = f"{resp.status} {body[:300]}"
        except Exception as exc:  # network errors are retried
            last = str(exc)
        print(f"[upload] {path.name} attempt {attempt} failed: {last}", flush=True)
        time.sleep(5)
    raise RuntimeError(f"upload {path.name} failed: {last}")


def copy_installers_release(version: str, release: dict, token: str, standard: Path, custom: Path, sums: Path) -> None:
    assets = release.get("assets") or []
    existing = {a["name"] for a in assets}
    for path in (custom, standard, sums):
        if path.name in existing:
            print(f"[release] asset already exists, skipping: {path.name}")
            continue
        upload_asset(release["upload_url"], token, path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and publish a LumaIsle GitHub Release")
    parser.add_argument("--version", help="Explicit semantic version, e.g. 1.3.0")
    parser.add_argument("--skip-build", action="store_true", help="Use existing dist assets")
    parser.add_argument("--skip-push", action="store_true", help="Do not git commit/push/tag")
    args = parser.parse_args()
    token = get_token()
    latest = latest_version(token)
    if args.version:
        version = args.version
    elif latest:
        version = bump_patch(latest[0])
    else:
        # First release: take current APP_VERSION from the GUI installer source
        text = (PACKAGING / "lumaisle_installer_gui.py").read_text(encoding="utf-8")
        m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', text)
        version = m.group(1) if m else "1.0.0"
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"invalid version: {version}")
    print(f"[release] latest={latest[0] if latest else None} -> target={version}", flush=True)
    changed = update_version_files(version)
    if args.skip_build:
        standard = DIST / f"lumaisle-{version}-windows-x64-setup.exe"
        custom = DIST / f"LumaIsle-Setup-Custom-{version}.exe"
        sums = DIST / "SHA256SUMS.txt"
    else:
        standard, custom, sums = build_installers(version)
    for p in (standard, custom, sums):
        if not p.exists():
            raise FileNotFoundError(p)
    print(f"[assets] {standard.name} {standard.stat().st_size} bytes\n[assets] {custom.name} {custom.stat().st_size} bytes", flush=True)
    if not args.skip_push:
        git(["add", "-A"])
        staged = git(["diff", "--cached", "--quiet"], check=False).returncode != 0
        if staged:
            git(["commit", "-m", f"release: v{version}"])
        retry_git(["push", "origin", "main"])
        # Create the tag, or move it if it exists at an older commit.
        tag_commit = git(["rev-parse", "-q", "--verify", f"refs/tags/v{version}^{{commit}}"], check=False)
        head = git(["rev-parse", "HEAD"]).stdout.strip()
        if tag_commit.returncode != 0:
            git(["tag", "-a", f"v{version}", "-m", f"LumaIsle v{version}"])
            retry_git(["push", "origin", f"v{version}"])
        elif tag_commit.stdout.strip() != head:
            git(["tag", "-f", "-a", f"v{version}", "-m", f"LumaIsle v{version}"])
            retry_git(["push", "--force", "origin", f"v{version}"])
        else:
            retry_git(["push", "origin", f"v{version}"])
    # create release with draft=True first so assets can attach before public visibility
    existing = None
    try:
        existing = api("GET", f"/repos/{OWNER}/{REPO}/releases/tags/v{version}", token)
    except Exception:
        existing = None
    if existing:
        release = existing
    else:
        release = api("POST", f"/repos/{OWNER}/{REPO}/releases", token, {
            "tag_name": f"v{version}",
            "target_commitish": "main",
            "name": f"LumaIsle v{version}",
            "body": RELEASE_BODY.format(version=version),
            "draft": True,
            "prerelease": False,
        })
    copy_installers_release(version, release, token, standard, custom, sums)
    # publish after upload
    if release.get("draft"):
        api("PATCH", f"/repos/{OWNER}/{REPO}/releases/{release['id']}", token, {"draft": False})
    final = api("GET", f"/repos/{OWNER}/{REPO}/releases/tags/v{version}", token)
    print(json.dumps({
        "tag": final.get("tag_name"),
        "name": final.get("name"),
        "url": final.get("html_url"),
        "draft": final.get("draft"),
        "prerelease": final.get("prerelease"),
        "assets": [{"name": a["name"], "size": a["size"], "url": a["browser_download_url"]} for a in final.get("assets", [])],
    }, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
