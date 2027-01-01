"""Example producer for the opt-in local task inbox; no network or app imports."""

import argparse
import json
import os
from pathlib import Path
import re
import tempfile


def publish(root, task_id, title, status="working", progress=None, summary=""):
    if not re.fullmatch("[a-zA-Z0-9_-]{1,60}", task_id):
        raise ValueError("任务 ID 无效")
    if status not in ("working", "need", "done", "failed", "stopped"):
        raise ValueError("任务状态无效")
    folder = Path(root) / "data" / "tasks"
    folder.mkdir(parents=True, exist_ok=True)
    data = dict(title=title[:120], status=status, progress=progress, summary=summary[:180])
    with tempfile.NamedTemporaryFile("w", encoding="utf8", dir=folder, delete=False) as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, folder / (task_id + ".json"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("task_id")
    ap.add_argument("title")
    ap.add_argument("status")
    ap.add_argument("--root", default=Path(__file__).resolve().parents[1])
    ap.add_argument("--progress", type=int)
    ap.add_argument("--summary", default="")
    options = ap.parse_args()
    publish(**vars(options))
