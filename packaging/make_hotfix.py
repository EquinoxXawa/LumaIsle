# -*- coding: utf-8 -*-
"""把若干 lumaisle 源文件打成受 SHA-256 保护的热修复 zip。

用法：
    python packaging/make_hotfix.py --version 1.5.2-hotfix.1 \
        --files lumaisle/services/lyrics.py [--files ...]

生成的 zip 包含 hotfix.json 与指定文件；配合 GitHub Release 的
`*.hotfix.zip` 资产与 GitHub 资产 `digest`（sha256:...）即可被
LumaIsle 运行中的 HotfixService 实时发现、校验并安装。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a LumaIsle hotfix zip")
    parser.add_argument("--version", required=True)
    parser.add_argument("--files", action="append", required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    files: dict[str, str] = {}
    payload: list[tuple[Path, str]] = []
    for raw in args.files:
        path = (ROOT / raw).resolve()
        try:
            rel = path.relative_to(ROOT).as_posix()
        except Exception:
            print(f"outside project: {raw}", file=sys.stderr)
            return 2
        if not rel.startswith("lumaisle/") or not rel.endswith(".py") or not path.is_file():
            print(f"invalid hotfix file: {raw}", file=sys.stderr)
            return 2
        data = path.read_bytes()
        files[rel] = hashlib.sha256(data).hexdigest()
        payload.append((path, rel))
    out = Path(args.out) if args.out else ROOT / "dist" / f"LumaIsle-{args.version}-hotfix.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    from publisher_key import signer
    manifest = {"version": args.version, "files": files}
    manifest['signature'] = signer()('hotfix', manifest)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("hotfix.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for path, rel in payload:
            zf.write(path, rel)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    (out.with_suffix(out.suffix + ".sha256")).write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    print(out)
    print(f"sha256:{digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
