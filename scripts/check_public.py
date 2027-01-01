"""Read-only preflight. Does not execute release.py, sign, tag, upload or install anything."""

import ast
import json
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf8").split("\0")
    private = {"config.json", "config.backup.json", ".credentials.yaml", "config.tmp"}
    for file in tracked:
        check(
            not (
                file in private
                or file.startswith(("data/", "build/", "dist/", ".local-notes/", ".venv/"))
                or file.endswith((".pem", ".key", ".pfx"))
            ),
            "禁止跟踪本地数据或签名密钥：" + file,
        )
    for folder in ("lumaisle", "scripts", "packaging", "tests"):
        for path in (ROOT / folder).rglob("*.py"):
            ast.parse(path.read_text(encoding="utf-8-sig"), str(path), feature_version=(3, 12))
    ast.parse((ROOT / "run.pyw").read_text(encoding="utf-8-sig"))
    versions = []
    for file in (
        "lumaisle/core/version.py",
        "packaging/lumaisle_installer_gui.py",
        "packaging/build_installer.py",
    ):
        text = (ROOT / file).read_text(encoding="utf-8-sig")
        pattern = (
            r'APP_VERSION\s*=\s*"([^"]+)"'
            if "build_installer" not in file
            else r'"--version", default="([^"]+)"'
        )
        versions.append(re.search(pattern, text).group(1))
    check(len(set(versions)) == 1, "版本基线不一致")
    readme = (ROOT / "README.md").read_text(encoding="utf-8-sig")
    links = re.findall(r'(?:href|src|srcset)="([^"]+)"|\]\(([^\)]+)\)', readme)
    for a, b in links:
        dest = a or b
        if dest.startswith("#"):
            check(
                f'name="{dest[1:]}"' in readme
                or any(l.strip("# ").lower() == dest[1:] for l in readme.splitlines() if l.startswith("#")),
                "章节不存在：" + dest,
            )
        elif not dest.startswith("https://"):
            check((ROOT / dest).exists(), "文件不存在：" + dest)
    for path in (ROOT / "docs/showcase").rglob("*.svg"):
        ET.parse(path)
    example = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
    check(not any(example["access"].values()) and not example["mail"]["imap"], "示例不能预授权或包含账户")
    check(
        not any(
            example[group].get("api_key") or example[group].get("key_enc")
            for group in ("translate", "weather")
        ),
        "示例包含凭据",
    )
    build = runpy.run_path(str(ROOT / "packaging/build_installer.py"))
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "payload"
        build["copy_application"](target)
        build["check_payload"](target)
        check(
            all(not (target / name).exists() for name in [*private, "data", "models", "dist", "build"]),
            "安装负载包含私人数据",
        )
        print(
            f"检查通过：v{versions[0]}，{len(links)} 个文档引用，{sum(p.is_file() for p in target.rglob('*'))} 个应用文件。未构建安装器。"
        )


if __name__ == "__main__":
    main()
