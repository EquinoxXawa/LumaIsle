"""本地时间轴、媒体分类与会话策略。只读用户明确指定的本地目录。"""

from __future__ import annotations
import html
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET

TYPES = {
    "auto": "自动判断",
    "music": "音乐",
    "instrumental": "纯音乐",
    "video": "视频",
    "podcast": "播客",
    "book": "有声书",
    "live": "直播",
    "meeting": "会议",
    "other": "通用媒体",
}
FORMATS = (".lrc", ".yrc", ".ttml", ".srt", ".vtt", ".txt")
BROWSERS = ("chrome", "msedge", "firefox", "brave", "opera", "zen.exe", "vivaldi")
PLAYERS = (
    "spotify",
    "cloudmusic",
    "qqmusic",
    "applemusic",
    "kugou",
    "kuwo",
    "soda",
    "musicbee",
    "foobar2000",
    "aimp",
    "yesplaymusic",
)


def classify(m, rules):
    app = (m.get("app_id") or "").lower()
    forced = rules.get(m.get("app_id", "")) if isinstance(rules, dict) else None
    if forced in TYPES and forced != "auto":
        return forced
    title = (m.get("title") or "").casefold()
    if any(key in app for key in ("zoom.exe", "teams.exe", "ms-teams", "wemeet")):
        return "meeting"
    if any(key in title for key in ("播客", "podcast", "有声书", "audiobook")):
        return "book" if "有声书" in title or "audiobook" in title else "podcast"
    if re.search(r"\b(instrumental|karaoke)\b|伴奏|纯音乐", title):
        return "instrumental"
    if "直播" in title or "live stream" in title:
        return "live"
    if m.get("playback_type") == "video":
        return "video"
    if m.get("source") == "netease" or any(k in app for k in PLAYERS):
        return "music"
    if m.get("playback_type") == "music" and m.get("artist"):
        return "music"
    if "youtube music" in title or "music.youtube.com" in title:
        return "music"
    if any(k in app for k in BROWSERS):
        return "other"
    if "bilibili" in app or "potplayer" in app:
        return "video"
    if m.get("artist") and 30 <= (m.get("duration") or 0) <= 900:
        return "music"
    return "other"


def _seconds(raw):
    raw = raw.strip().replace(",", ".")
    if re.fullmatch(r"\d+(?:\.\d+)?(?:ms|s|m|h)", raw):
        return (
            float(raw[:-2]) / 1000
            if raw.endswith("ms")
            else float(raw[:-1]) * {"s": 1, "m": 60, "h": 3600}[raw[-1]]
        )
    if not re.fullmatch(r"(?:\d{1,3}:)?\d{1,2}:\d{2}(?:\.\d+)?", raw):
        raise ValueError("无效时间")
    fields = raw.split(":")
    s = float(fields[-1])
    m = int(fields[-2])
    h = int(fields[0]) if len(fields) == 3 else 0
    if s >= 60 or m >= 60 and len(fields) == 3:
        raise ValueError("无效时间")
    return h * 3600 + m * 60 + s


def parse_timed(text, ext):
    lines = []
    if ext == ".ttml":
        if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):
            raise ValueError("不支持外部文档定义")
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise ValueError("TTML 格式错误") from exc
        for p in root.iter():
            if p.tag.split("}")[-1] != "p" or not p.get("begin"):
                continue
            lines.append((_seconds(p.get("begin")), " ".join("".join(p.itertext()).split())))
    else:
        for chunk in re.split(r"\n[ \t]*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
            rows = chunk.strip().splitlines()
            for j, row in enumerate(rows[:2]):
                if "-->" not in row:
                    continue
                start, end = row.split("-->", 1)
                end = end.strip().split()
                if not end or _seconds(end[0]) <= _seconds(start):
                    raise ValueError("结束时间早于开始")
                body = html.unescape(re.sub(r"<[^>]{1,128}>", "", " ".join(rows[j + 1 :]))).strip()
                lines.append((_seconds(start), body))
                break
    return lines, None


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def nearby(folder, media):
    """不递归、不按模糊相似度猜歌；有多个同名版本时交给用户手动选。"""
    root = Path(folder)
    if not root.is_absolute() or root.drive.startswith("\\\\") or not root.is_dir():
        return {}
    title, artist = normalize(media.get("title")), normalize(media.get("artist"))
    if not title:
        return {}
    stems = [f"{artist} - {title}", f"{title} - {artist}"] if artist else []
    stems.append(title)
    matches = {}
    for n, path in enumerate(root.iterdir()):
        if n >= 4000:
            raise ValueError("目录过大，请选择较小的歌词目录")
        if path.suffix.casefold() not in FORMATS[:-1] or path.is_symlink():
            continue
        key = normalize(path.stem)
        if key in stems and path.is_file():
            matches.setdefault(key, []).append(str(path))
    for name in stems:
        if name in matches:
            if len(matches[name]) > 1:
                raise ValueError("有多个版本，请手动绑定")
            return {"main": matches[name][0]}
    return {}
