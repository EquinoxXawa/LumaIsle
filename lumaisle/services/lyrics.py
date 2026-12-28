# -*- coding: utf-8 -*-
"""歌词：优先使用网易云音乐（含翻译），缺少时间轴歌词时回退到 LRCLIB。

- 网易云（读本地日志得到歌曲 id）：直接按 id 取歌词
- 其它播放器（QQ 音乐、Spotify、浏览器等）：按「歌名 + 歌手」搜索，取时长最接近的一首

信号 ready(key)：某首歌的歌词取到了（或确认没有），界面收到后重新查询 line()。
"""
from __future__ import annotations

import bisect
import re
import threading
import time
import unicodedata

import httpx
from PySide6 import QtCore

from lumaisle.core.bg import run_bg, ui
from lumaisle.core.config import cfg

API = "https://music.163.com/api"
HEADERS = {"Referer": "https://music.163.com/", "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
_TS = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_TAG = re.compile(r"<(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?>")
_YRC_LINE = re.compile(r"^\[(\d+),(\d+)\](.*)$")
_YRC_TOK = re.compile(r"\((\d+),(\d+),\d+\)([^()]*)")
# 开头的制作信息（作词 / 作曲 / 编曲 …）不当作歌词显示
_CREDIT = re.compile(r"^\s*[^\s:：]{1,12}\s*[:：]")


def _name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def parse_lrc(text: str) -> list[tuple[float, str]]:
    out = []
    for raw in (text or "").splitlines():
        stamps = list(_TS.finditer(raw))
        if not stamps:
            continue
        body = raw[stamps[-1].end():].strip()
        for m in stamps:
            frac = m.group(3) or "0"
            t = int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac))
            out.append((t, body))
    out.sort(key=lambda x: x[0])
    # 去掉开头连续的制作信息行
    i = 0
    while i < len(out) and (not out[i][1] or (out[i][0] < 40 and _CREDIT.match(out[i][1]))):
        i += 1
    return out[i:]


def _sec(m: re.Match) -> float:
    frac = m.group(3) or "0"
    return int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac))


def parse_lrc_words(text: str):
    """增强 LRC（<mm:ss.xx>逐词标签）。返回 (lines, words)；没有逐词标签时 words=None。"""
    out, words = [], []
    found = False
    for raw in (text or "").splitlines():
        stamps = list(_TS.finditer(raw))
        if not stamps:
            continue
        t = _sec(stamps[0])
        body = raw[stamps[-1].end():]
        if _TAG.search(body):
            found = True
            segs = []
            pos = 0
            cur_t = t
            buf = ""
            for m in _TAG.finditer(body):
                buf += body[pos:m.start()]
                if buf:
                    segs.append([cur_t, m.start(), buf])
                    buf = ""
                cur_t = _sec(m)
                pos = m.end()
            buf += body[pos:]
            if buf:
                segs.append([cur_t, None, buf])
            ltext = "".join(s[2] for s in segs).strip()
            out.append((t, ltext))
            # 转成绝对时间 [start, end, text]
            w = []
            for i, (st, _, tx) in enumerate(segs):
                en = segs[i + 1][0] if i + 1 < len(segs) else None
                w.append((st, en, tx))
            words.append(w)
        else:
            out.append((t, body.strip()))
            words.append([])
    if not found:
        return parse_lrc(text), None
    # 补上每行最后一个词的结束时间（下一行开始或 +6s）
    for i, w in enumerate(words):
        end = out[i + 1][0] if i + 1 < len(out) else None
        words[i] = [(a, (b if b is not None else (end if end is not None else a + 6.0)), s)
                    for a, b, s in w]
    return out, words


def parse_yrc(text: str):
    """网易云逐词 YRC：[行起始ms,行时长ms](词起始ms,词时长ms,0)词..."""
    lines, words = [], []
    for raw in (text or "").splitlines():
        m = _YRC_LINE.match(raw.strip())
        if not m:
            continue
        start = int(m.group(1)) / 1000.0
        body = m.group(3)
        segs = []
        for tm in _YRC_TOK.finditer(body):
            st = int(tm.group(1)) / 1000.0
            dur = max(0.03, int(tm.group(2)) / 1000.0)
            tx = tm.group(3)
            if tx:
                segs.append((st, st + dur, tx))
        if not segs:
            continue
        ltext = "".join(s[2] for s in segs).strip()
        if not ltext:
            continue
        lines.append((start, ltext))
        words.append(segs)
    return lines, words


class Lyrics:
    def __init__(self, lines: list[tuple[float, str]], trans: list[tuple[float, str]],
                 words: list[list[tuple[float, float, str]]] | None = None):
        self.times = [t for t, _ in lines]
        self.lines = [s for _, s in lines]
        self.words = words if words is not None else None
        trans_sorted = sorted((t, s) for t, s in trans if s)
        self.trans = []
        for t in self.times:
            best = ""
            best_d = 0.35
            for tt, ss in trans_sorted:
                d = abs(tt - t)
                if d <= best_d:
                    best_d, best = d, ss
            self.trans.append(best)

    def __bool__(self):
        return bool(self.lines)

    def at(self, pos: float) -> tuple[int, str, str]:
        """-> (行号, 歌词, 翻译)；还没到第一行时行号为 -1。"""
        i = bisect.bisect_right(self.times, pos + 0.15) - 1
        if i < 0:
            return -1, "", ""
        return i, self.lines[i], self.trans[i]

    def char_progress(self, idx: int, pos: float) -> list[float] | None:
        """返回当前行每个字符的高亮进度 0..1；没有逐词数据时返回 None。"""
        if self.words is None or idx < 0 or idx >= len(self.lines):
            return None
        segs = self.words[idx] if idx < len(self.words) else None
        if not segs:
            return None
        line = self.lines[idx]
        if "".join(s[2] for s in segs).strip() != line.strip():
            return None
        out = [0.0] * len(line)
        ci = 0
        for st, en, tx in segs:
            dur = max(0.02, en - st)
            n = max(1, len(tx))
            for k, ch in enumerate(tx):
                if ci >= len(line):
                    break
                cs = st + dur * k / n
                ce = st + dur * (k + 1) / n
                out[ci] = max(0.0, min(1.0, (pos - cs) / max(0.01, ce - cs)))
                ci += 1
        return out


class LyricsService(QtCore.QObject):
    ready = QtCore.Signal(str)
    failed = QtCore.Signal(str)
    RETRY_SECONDS = 12.0

    def __init__(self, parent=None):
        super().__init__(parent)
        ui(lambda: None)
        # 歌词服务不能盲目跟随残留的系统代理：优先直连，直连失败再回退系统代理/VPN。
        self._direct = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0), headers=HEADERS,
                                    trust_env=False, follow_redirects=True)
        # 兼容既有测试与旧代码：_client 指向直连客户端，可被替换为 MockTransport 客户端。
        self._client = self._direct
        self._proxy = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0), headers=HEADERS,
                                   trust_env=True, follow_redirects=True)
        self._cache: dict[str, Lyrics | None] = {}
        self._pending: set[str] = set()
        self._meta: dict[str, dict] = {}
        self._retry_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def _get(self, url: str, **kwargs):
        """优先直连，失败再走系统代理；避免残留代理地址导致歌词请求永久失败。"""
        last_error = None
        for client in (self._client, self._proxy):
            if client is None:
                continue
            try:
                response = client.get(url, **kwargs)
                # 直连被劫持时可能返回 403/429/5xx 而不是抛异常，同样回退到系统代理。
                if response.status_code in (403, 429) or response.status_code >= 500:
                    last_error = httpx.HTTPStatusError(
                        f"HTTP {response.status_code}", request=response.request, response=response
                    )
                    continue
                return response
            except (httpx.HTTPError, OSError, ValueError) as exc:
                last_error = exc
        raise last_error or httpx.ConnectError("lyrics request failed")

    @staticmethod
    def key(m: dict) -> str:
        if m.get("song_id"):
            return "id:" + str(m["song_id"])
        # 没有歌曲 id 时只按歌名+歌手做稳定键，避免 duration/album 的短暂抖动
        # 导致同一首歌反复清空歌词、重新请求。
        return "q:" + repr((_name(m.get("title") or ""), _name(m.get("artist") or "")))

    def cached(self, k: str) -> bool:
        with self._lock:
            return k in self._cache

    def get(self, m: dict) -> Lyrics | None:
        """返回已缓存的歌词；没有时在后台获取，取到后发 ready(key)。"""
        if not cfg.get("media.lyrics", True) or not m.get("title"):
            return None
        k = self.key(m)
        with self._lock:
            if k in self._cache:
                return self._cache[k]
            if k in self._pending:
                return None
            if self._retry_until.get(k, 0.0) > time.monotonic():
                return None
            self._pending.add(k)
            self._meta[k] = dict(m)
        self._start(k)
        return None

    def _start(self, k: str):
        with self._lock:
            m = self._meta.get(k)
        if not m:
            return
        run_bg(self._fetch, dict(m), on_done=lambda res, k=k: self._done(k, res),
               on_error=lambda e, k=k: self._done(k, None, failed=True))

    def _done(self, k: str, res, failed: bool = False):
        with self._lock:
            self._pending.discard(k)
            if failed:
                # 网络失败不是“没有歌词”：不要缓存 None，稍后自动重试。
                self._retry_until[k] = time.monotonic() + self.RETRY_SECONDS
            else:
                self._retry_until.pop(k, None)
                self._cache[k] = res
                self._meta.pop(k, None)
                if len(self._cache) > 60:
                    self._cache.pop(next(iter(self._cache)))
                if len(self._meta) > 120:
                    self._meta.pop(next(iter(self._meta)))
        if failed:
            QtCore.QTimer.singleShot(int(self.RETRY_SECONDS * 1000), lambda k=k: self._retry(k))
            self.failed.emit(k)
        else:
            self.ready.emit(k)

    def _retry(self, k: str):
        with self._lock:
            if k in self._cache or k in self._pending:
                return
            m = self._meta.get(k)
            if not m:
                return
            self._retry_until.pop(k, None)
            self._pending.add(k)
        self._start(k)

    # ---------------- 网络 ----------------
    def _fetch(self, m: dict) -> Lyrics | None:
        had_error = None
        try:
            lyrics = self._netease(m)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            had_error = exc
            lyrics = None
        if lyrics:
            return lyrics
        try:
            lyrics = self._lrclib(m)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            had_error = exc
            lyrics = None
        if lyrics:
            return lyrics
        if had_error is not None:
            # 至少一个来源网络失败：按暂时失败处理，不落成“真无歌词”。
            raise had_error
        return None

    def _netease(self, m: dict) -> Lyrics | None:
        sid = str(m.get("song_id") or "") or self._search(m)
        if not sid:
            return None
        r = self._get(API + "/song/lyric", params={"id": sid, "lv": 1, "tv": -1, "yv": 1, "ytv": 1})
        r.raise_for_status()
        j = r.json()
        if j.get("nolyric") or j.get("uncollected"):
            return None
        lrc_text = (j.get("lrc") or {}).get("lyric", "")
        trans = parse_lrc((j.get("tlyric") or {}).get("lyric", ""))
        yrc_text = (j.get("yrc") or {}).get("lyric", "") if isinstance(j.get("yrc"), dict) else ""
        lines, words = parse_yrc(yrc_text) if yrc_text else ([], None)
        if not lines:
            lines, words = parse_lrc_words(lrc_text)
            if words is None:
                lines = parse_lrc(lrc_text)
        lyr = Lyrics(lines, trans, words)
        return lyr if lyr else None

    def _search(self, m: dict) -> str:
        dur = float(m.get("duration") or 0)
        if not (30 <= dur <= 15 * 60):
            return ""  # 避免把没有时间轴或很长的视频误配为歌曲
        title = re.sub(r"\s*[\(（\[【].*?[\)）\]】]\s*", " ", m.get("title") or "").strip() or m.get("title", "")
        q = f"{title} {m.get('artist') or ''}".strip()
        r = self._get(API + "/search/get/web", params={"s": q, "type": 1, "limit": 8})
        r.raise_for_status()
        songs = ((r.json().get("result") or {}).get("songs")) or []
        names = {_name(title), _name(m.get("title"))}
        matches = []
        for song in songs:
            delta = abs((song.get("duration") or 0) / 1000 - dur)
            if song.get("id") and _name(song.get("name")) in names and delta <= 8:
                matches.append((delta, str(song["id"])))
        return min(matches)[1] if matches else ""

    def _lrclib(self, m: dict) -> Lyrics | None:
        dur = float(m.get("duration") or 0)
        artist = m.get("artist") or ""
        if not artist.strip() or not (30 <= dur <= 15 * 60):
            return None
        params = {"track_name": m["title"], "artist_name": artist}
        response = self._get("https://lrclib.net/api/search", params=params,
                             headers={"User-Agent": "LumaIsle",
                                      "Referer": "https://lrclib.net/"})
        response.raise_for_status()
        matches = []
        for record in response.json():
            if (_name(record.get("trackName")) != _name(m["title"])
                    or _name(record.get("artistName")) != _name(artist)):
                continue
            delta = abs((record.get("duration") or 0) - dur)
            if delta <= 8:
                same_album = _name(record.get("albumName")) == _name(m.get("album"))
                matches.append((not same_album, delta, record))
        for _, _, record in sorted(matches, key=lambda item: item[:2]):
            lines = parse_lrc(record.get("syncedLyrics"))
            if lines:
                return Lyrics(lines, [])
        return None
