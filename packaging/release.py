# -*- coding: utf-8 -*-
"""Build and publish a LumaIsle GitHub Release.

Usage:
    python packaging/release.py                 # bump patch from latest release
    python packaging/release.py --version 1.3.0 # explicit version
    python packaging/release.py --skip-build     # upload existing dist assets

The script:
  1. resolves version from latest GitHub release (or --version),
  2. updates version references in packaging/README,
  3. builds the standard Inno payload (Python 3.12 + uv),
  4. wraps it in the PySide6 custom liquid-glass installer,
  5. names the single installer asset LumaIsle-<version>-windows-x64.exe,
     and writes a matching LumaIsle-<version>-SHA256SUMS.txt checksum file,
  6. commits + pushes main, creates/pushes tag vX.Y.Z,
  7. creates a public GitHub Release and uploads only the signed-policy custom installer.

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
INNO = Path(os.environ.get('LUMA_ISCC',shutil.which('ISCC') or str(Path(os.environ.get('LOCALAPPDATA',''))/'Programs/Inno Setup 6/ISCC.exe')))
PY312 = Path(os.environ.get('LUMA_PY312',''))
if not PY312.is_file():
    PY312 = next((Path(os.environ.get('APPDATA',''))/'uv/python').glob('cpython-3.12*-windows-x86_64-none/python.exe'),Path('python312.exe'))
VENV_PY = ROOT / '.venv' / 'Scripts' / 'python.exe'
GIT_CANDIDATES = list((Path(os.environ.get('LOCALAPPDATA',''))/'GitHubDesktop').glob('app-*/resources/app/git/cmd/git.exe'))
RELEASE_BODY = """## 较上一版本 {previous} 更新了什么

{changes}

### 安装包
- `LumaIsle-{version}-windows-x64.exe`：唯一的发布资产，PySide6 液态玻璃自定义安装向导，内置完整运行环境

### 安装说明
1. 下载并运行 `LumaIsle-{version}-windows-x64.exe`。
2. 选择安装目录与是否开机自启。
3. 安装完成后点「开启光屿」，也可以在安装选项中选择完成后自动打开。

> 本版本为社区开源项目，源码见仓库。安装包未使用 Windows Authenticode 签名。请从本仓库下载并核对 SHA-256；更新策略签名与 Windows 代码签名不同。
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


def _release_changes(previous_version: str | None) -> str:
    """Release notes must directly list what changed since the previous release."""
    subject_zh = {
        "fix: keep expanded island open when enabling passthrough": "修复开启可穿透时展开的灵动岛意外收起的问题",
        "chore: license project under Apache-2.0": "开源协议更新：项目切换为 Apache-2.0 许可证",
        "fix: smooth island expand with rounded snapshot reveal": "修复灵动岛展开卡顿、抖动与突兀切换，优化展开过渡动画",
        "fix: keep island visible while capturing expand snapshot": "修复展开过渡期间灵动岛可能短暂不可见的问题",
        "feat: live clip-scale reveal for island transitions": "展开与切页改为真实内容实时圆角裁切缩放动效，去掉快照与冻结逻辑",
        "feat: per-theme dark glass palettes and controls": "新增每个主题专属的暗色液态玻璃配色与控件材质",
        "feat: flat glass settings rows and underline navigation": "设置页改为无卡片分组列表，顶栏改用极简下划线导航",
        "fix: stabilize top navigation icon spacing": "修复顶栏图标间距不一致、切换叠加与瞬间跳跃的问题",
        "fix: replace nav hover circle with animated underline": "顶栏悬停实心圆改为平滑渐显的主题色细线",
        "fix: enforce topmost z-order with native watchdog": "增强置顶层级守护，避免灵动岛被全屏应用或其他置顶窗口遮挡",
        "feat: generic Windows proxy and TUN detection without Clash": "网络页新增通用 Windows 代理与 TUN 虚拟网卡检测，不再只依赖 Clash",
        "feat: show proxy status notice when proxy turns on or off": "代理启用或关闭时，灵动岛弹出状态提醒，与隐私提示保持一致",
        "fix: weather direct fallback and richer idle clock": "修复系统代理残留时天气无法连接的问题，并补全收起态日期与天气显示",
        "fix: keep proxy detection running silently in background": "修复收起时无法检测代理状态的问题，代理检测改为后台静默运行",
        "fix: show complete release notes and about content": "修复更新界面与关于界面内容显示不全的问题，完整展示 Release 说明与作者信息",
        "hotfix: v1.5.2-hotfix.1": "修复热更新版本兼容性与旧热更新覆盖层问题，新增版本后缀兼容匹配",
    }
    if not previous_version:
        return "- 首次发布：完整运行环境、液态玻璃安装向导与 LumaIsle 全部功能。"
    tag = f"v{previous_version}"
    result = git(["log", "--pretty=format:%s", f"{tag}..HEAD"], check=False)
    subjects: list[str] = []
    if result.returncode == 0:
        for raw in result.stdout.splitlines():
            subject = raw.strip()
            if not subject or re.match(r"^(release:\s*v\d|发布\s*v\d)", subject, re.I):
                continue
            if not re.search(r"[\u4e00-\u9fff]", subject):
                subject = subject_zh.get(subject, subject)
            if not re.search(r"[\u4e00-\u9fff]", subject):
                raise RuntimeError(
                    "GitHub 发布说明必须使用中文提交说明，请把提交信息改为清晰易懂的中文后再发布："
                    f"{subject}"
                )
            if subject not in subjects:
                subjects.append(subject)
    if not subjects:
        # Uncommitted source changes are still visible as differences from the tag.
        diff = git(["diff", "--name-only", tag], check=False)
        files = [line.strip() for line in diff.stdout.splitlines() if line.strip()]
        if files:
            shown = "、".join(files[:8])
            more = f" 等 {len(files)} 个文件" if len(files) > 8 else ""
            subjects.append(f"更新文件：{shown}{more}")
        else:
            subjects.append("本次更新包含功能优化与问题修复。")
    return "\n".join(f"- {s}" for s in subjects)


def build_release_body(version: str, previous_version: str | None) -> str:
    previous = f"v{previous_version}" if previous_version else "（无）"
    body = RELEASE_BODY.format(
        version=version,
        previous=previous,
        changes=_release_changes(previous_version),
    )
    notes = ROOT / 'docs' / 'releases' / f'{version}.md'
    if notes.is_file():
        if version == '2.0.0' and previous_version != '1.6.0':
            raise SystemExit('2.0.0 的对比基线必须为 v1.6.0，请核对远端版本。')
        git(['rev-parse', '--verify', f'{previous}^{{commit}}'])
        body = notes.read_text(encoding='utf-8').strip() + '\n\n' + body.replace(
            '## 较上一版本 ' + previous + ' 更新了什么', '## 自 ' + previous + ' 以来的提交记录')
    if version == "1.5.0":
        body = body.replace(
            "## 较上一版本",
            "## 大型 UI 与动效重做 · v1.5.0\n\n"
            "本版本是一次大型 UI 与动效重做：清透液态玻璃、主题专属暗玻璃配色、"
            "无卡片分组设置页、实时圆角裁切缩放展开与切页动效、极简下划线导航、"
            "等宽稳定顶栏图标与柔和悬停指示。\n\n"
            "## 较上一版本",
            1,
        )
    return body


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
    for attempt in range(4):
        try:
            releases = api("GET", f"/repos/{OWNER}/{REPO}/releases?per_page=30", token)
            break
        except (OSError, RuntimeError):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    versions = []
    for rel in releases if isinstance(releases, list) else []:
        m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", rel.get("tag_name", ""))
        if m and not rel.get("draft") and not rel.get("prerelease"):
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
    ver = ROOT / "lumaisle" / "core" / "version.py"
    if ver.exists():
        text = ver.read_text(encoding="utf-8")
        new, n = re.subn(r'APP_VERSION\s*=\s*"[^"]+"', f'APP_VERSION = "{version}"', text, count=1)
        if n == 1 and new != text:
            ver.write_text(new, encoding="utf-8")
            changed = True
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


def build_installers(version: str) -> tuple[Path, Path]:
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
         "--add-data", f"{ROOT / 'assets/brand/sunrise.png'};assets/brand",
         "--add-data", f"{DIST / 'payload-bytes.txt'};payload",
         "--distpath", str(DIST), "--workpath", str(ROOT / "build/pyinstaller-shell"),
         "--specpath", str(ROOT / "build"), str(PACKAGING / "lumaisle_installer_gui.py")],
        env=env, timeout=900)
    built_custom = DIST / "LumaIsle-Setup-Custom.exe"
    custom = DIST / f"LumaIsle-{version}-windows-x64.exe"
    if not built_custom.exists():
        raise FileNotFoundError(built_custom)
    custom.write_bytes(built_custom.read_bytes())
    return standard, custom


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


def write_checksum_file(version: str, custom: Path) -> Path:
    """Write SHA256SUMS for release assets in the standard `<hash>  <file>` format."""
    digest = hashlib.sha256()
    with custom.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    sums = DIST / f"LumaIsle-{version}-SHA256SUMS.txt"
    sums.write_text(f"{digest.hexdigest()}  {custom.name}\n", encoding="utf-8", newline="\n")
    print(f"[checksum] {sums.name} {digest.hexdigest()}", flush=True)
    return sums


def copy_installers_release(version: str, release: dict, token: str, assets_to_upload: list[Path]) -> None:
    assets = release.get("assets") or []
    existing = {a["name"] for a in assets}
    for asset in assets_to_upload:
        if asset.name in existing:
            print(f"[release] asset already exists, skipping: {asset.name}")
            continue
        upload_asset(release["upload_url"], token, asset)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and publish a LumaIsle GitHub Release")
    parser.add_argument("--version", help="Explicit semantic version, e.g. 1.3.0")
    parser.add_argument("--skip-build", action="store_true", help="Use existing dist assets")
    parser.add_argument("--skip-push", action="store_true", help="Do not git commit/push/tag")
    scope=parser.add_mutually_exclusive_group()
    scope.add_argument('--minimum-supported', default='0.0.0', help='仅低于该版本的安装版需要强制升级')
    scope.add_argument('--force-update',action='store_true',help='所有低于本次目标版本的安装版均强制更新')
    parser.add_argument('--require-reason', default='', help='向受影响的用户说明升级原因')
    args = parser.parse_args()
    from publisher_key import signer
    from lumaisle.core.update_policy import policy_fields, encode, checksum as file_checksum
    if git(['status','--porcelain']).stdout.strip():
        raise SystemExit('请先审查并提交产品改动，发布脚本只提交版本文件。')
    if git(['branch','--show-current']).stdout.strip()!='main':raise SystemExit('仅允许从 main 发布')
    if git(['ls-files','--','lumaisle/core/publisher.py']).stdout.strip()!='lumaisle/core/publisher.py':
        raise SystemExit('发布公钥未提交。')
    if args.force_update and not args.version:raise SystemExit('强制更新需明确指定 --version')
    sign = signer()
    token = get_token()
    latest = latest_version(token)
    previous_version = latest[0] if latest else None
    if args.version:
        version = args.version
    elif latest:
        version = bump_patch(latest[0])
    else:
        # First release: take current APP_VERSION from the GUI installer source
        text = (PACKAGING / "lumaisle_installer_gui.py").read_text(encoding="utf-8")
        m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', text)
        version = m.group(1) if m else "1.0.0"
    # 允许 1.5.1.fix / 1.5.1-rc1 这类修复/预发布后缀，同时保持标准三段版本可用
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:[.\-+][0-9A-Za-z][0-9A-Za-z.\-+]*)?", version):
        raise SystemExit(f"invalid version: {version}")
    if args.force_update:args.minimum_supported=version
    policy_fields(version,args.minimum_supported,'0'*64,1,args.require_reason)
    if latest and tuple(map(int,version.split('.')))<=tuple(latest[1:]):
        raise SystemExit('拒绝覆盖已发布版本，请递增版本号。')
    body = build_release_body(version, previous_version)
    print(f"[release] latest={latest[0] if latest else None} -> target={version}", flush=True)
    changed = update_version_files(version)
    if args.skip_build:
        standard = None
        custom = DIST / f"LumaIsle-{version}-windows-x64.exe"
    else:
        standard, custom = build_installers(version)
    if not custom.exists():
        raise FileNotFoundError(custom)
    digest = file_checksum(custom)
    policy = policy_fields(version, args.minimum_supported,digest,custom.stat().st_size,args.require_reason)
    if args.minimum_supported!='0.0.0':
        body += f'\n\n最低支持版本：v{args.minimum_supported}。{args.require_reason}'
    checksum = write_checksum_file(version, custom)
    # Keep one executable asset. The tag also contains the plain sha256sum manifest.
    manifest = Path('docs') / 'checksums' / checksum.name
    if not args.skip_push:
        target = ROOT / manifest
        target.parent.mkdir(exist_ok=True)
        if target.exists() and target.read_bytes() != checksum.read_bytes():
            raise SystemExit('同名校验文件与本次安装包不符，拒绝覆盖。')
        target.write_bytes(checksum.read_bytes())
    body += f'\n\n## 安装包完整性校验\n\n`{custom.name}` · {custom.stat().st_size:,} 字节\n\nSHA-256：`{digest}`\n\n'
    if not args.skip_push or git(['cat-file','-e',f'v{version}:{manifest.as_posix()}'],check=False).returncode == 0:
        body += f'[下载 SHA-256 校验文件](https://raw.githubusercontent.com/{OWNER}/{REPO}/v{version}/{manifest.as_posix()}) · '
    body += f'在安装包所在目录用 PowerShell 核对：\n\n```powershell\n(Get-FileHash .\\{custom.name} -Algorithm SHA256).Hash\n```\n\n'
    body += encode(policy,sign)
    (DIST / f'release-v{version}.md').write_text(body,encoding='utf-8',newline='\n')
    print(f"[assets] {custom.name} {custom.stat().st_size} bytes + {checksum.name}", flush=True)
    if not args.skip_push:
        git(["add", "--", "lumaisle/core/version.py", "packaging/build_installer.py", "packaging/lumaisle_installer_gui.py", "README.md", manifest.as_posix()])
        staged = git(["diff", "--cached", "--quiet"], check=False).returncode != 0
        if staged:
            git(["commit", "-m", f"发布 v{version} 正式版并记录安装包 SHA-256 校验值"])
        retry_git(["push", "origin", "main"])
        # 只允许发布当前提交，不移动已经存在的标签。
        tag_commit = git(["rev-parse", "-q", "--verify", f"refs/tags/v{version}^{{commit}}"], check=False)
        head = git(["rev-parse", "HEAD"]).stdout.strip()
        if tag_commit.returncode != 0:
            git(["tag", "-a", f"v{version}", "-m", f"发布光屿 v{version} 正式版"])
            retry_git(["push", "origin", f"v{version}"])
        elif tag_commit.stdout.strip() != head:
            raise SystemExit('同名标签指向其他提交，已停止发布。')
        else:
            retry_git(["push", "origin", f"v{version}"])
    # create release with draft=True first so assets can attach before public visibility
    existing = None
    try:
        existing = api("GET", f"/repos/{OWNER}/{REPO}/releases/tags/v{version}", token)
    except RuntimeError as exc:
        if ' -> 404:' not in str(exc):
            raise
    if existing:
        release = existing
        if not release.get('draft') or release.get('assets'):
            raise SystemExit('已有同名版本或资产，请人工检查后重试。')
        if release.get("body") != body:
            release = api("PATCH", f"/repos/{OWNER}/{REPO}/releases/{release['id']}", token, {"body": body})
    else:
        release = api("POST", f"/repos/{OWNER}/{REPO}/releases", token, {
            "tag_name": f"v{version}",
            "target_commitish": "main",
            "name": ("光屿 2.0.0 正式发布｜岛身编排、歌词与任务共显、全新安装体验" if version == "2.0.0" else f"光屿 LumaIsle v{version} 正式版"),
            "body": body,
            "draft": True,
            "prerelease": False,
        })
    copy_installers_release(version, release, token, [custom])
    draft=api('GET',f"/repos/{OWNER}/{REPO}/releases/{release['id']}",token)
    assets=draft.get('assets') or []
    if (len(assets)!=1 or assets[0].get('name')!=custom.name or assets[0].get('size')!=custom.stat().st_size
            or assets[0].get('digest')!='sha256:'+digest or draft.get('body')!=body):
        raise SystemExit('草稿的资产、摘要或签名正文与本地不一致，未公开。')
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
