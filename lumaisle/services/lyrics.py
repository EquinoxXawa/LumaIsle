# -*- coding: utf-8 -*-
"""歌词：优先使用网易云音乐（含翻译），缺少时间轴歌词时回退到 LRCLIB。

- 网易云（读本地日志得到歌曲 id）：直接按 id 取歌词
- 其它播放器（QQ 音乐、Spotify、浏览器等）：按「歌名 + 歌手」搜索，取时长最接近的一首

信号 ready(key)：某首歌的歌词取到了（或确认没有），界面收到后重新查询 line()。
"""
from __future__ import annotations

import bisect
import hashlib
import re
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


def calibration_key(media: dict) -> str:
    """本机单曲校准标识，不把歌名、歌手写进配置。"""
    if not media.get('title'):
        return ''
    key = LyricsService.key(media)
    if not media.get('song_id'):
        key += '|' + _name(media.get('album'))
    return hashlib.blake2s(key.encode(), digest_size=16).hexdigest()


def track_offset(media, delta=0, *, reset=False):
    key = calibration_key(media)
    if not key:
        return 0
    values = cfg.get('media.track_offsets', {})
    values = dict(values) if isinstance(values, dict) else {}
    try:
        value = int(values.get(key, 0))
    except (ValueError, TypeError, OverflowError):
        value = 0
    value = 0 if reset else min(15000, max(-15000, value+delta))
    if reset or delta:
        values.pop(key, None)
        if value:
            values[key] = value
        while len(values) > 400:
            values.pop(next(iter(values)))
        cfg.set('media.track_offsets', values)
    return value


def _offset(text):
    tag = re.search(r'\[offset\s*:\s*([+-]?\d{1,7})\s*\]', text or '', re.I)
    return int(tag.group(1))/1000 if tag else 0.


def parse_lrc(text: str) -> list[tuple[float, str]]:
    shift = _offset(text)
    out = []
    for raw in (text or "").splitlines():
        stamps = list(_TS.finditer(raw))
        if not stamps:
            continue
        body = raw[stamps[-1].end():].strip()
        for m in stamps:
            frac = m.group(3) or "0"
            t = int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac))
            out.append((t-shift, body))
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
    shift = _offset(text)
    found = False
    for raw in (text or "").splitlines():
        stamps = list(_TS.finditer(raw))
        if not stamps:
            continue
        t = _sec(stamps[0])-shift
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
                    segs.append((cur_t, _sec(m)-shift, buf))
                    buf = ""
                cur_t = _sec(m)-shift
                pos = m.end()
            buf += body[pos:]
            if buf:
                segs.append((cur_t, None, buf))
            ltext = "".join(s[2] for s in segs).strip()
            out.append((t, ltext))
            # 尾部时间标签是收音点，不能把最后一个音拖到下一句。
            words.append(segs)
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
        duration = int(m.group(2))/1000.0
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
        # 部分 YRC 导出器把词时间写成相对本行的时间；与绝对格式明确区分。
        if start > 0 and segs[0][0] < start-.25 and segs[-1][1] <= duration+.15:
            segs = [(a+start, b+start, word) for a, b, word in segs]
        lines.append((start, ltext))
        words.append(segs)
    return lines, words


def _line_key(text):
    return ''.join(ch for ch in _name(text) if ch.isalnum())


def _translations(lines, trans):
    """最近时间的一对一匹配；稀疏译文不能重复投给两句，空白间奏不占用译文。"""
    result = [''] * len(lines)
    if not trans:
        return result
    anchors = sorted((t, i) for i, (t, text) in enumerate(lines) if text.strip())
    times = [t for t, _ in anchors]
    distances = [float('inf')]*len(lines)
    for timestamp, text in trans:
        if not text.strip() or not times:
            continue
        j = bisect.bisect_left(times, timestamp)
        choices = anchors[max(0, j-1):j+1]
        t, i = min(choices, key=lambda item: abs(item[0]-timestamp))
        distance = abs(t-timestamp)
        if distance <= .9 and distance < distances[i] and _line_key(text) != _line_key(lines[i][1]):
            result[i], distances[i] = text, distance
    return result


def _translation_track(text):
    if not text:
        return []
    timed, _ = parse_lrc_words(text)
    if timed:
        return timed
    # 部分逐词译轨只有 [行起点,持续时间]，没有逐词括号。
    result = []
    for raw in text.splitlines():
        m = _YRC_LINE.match(raw.strip())
        if m:
            result.append((int(m[1])/1000, re.sub(r'\(\d+,\d+,\d+\)', '', m[3]).strip()))
    return result


def _bilingual_lines(lines, words):
    """合并同一时间戳的原文和中文行；不改变普通的重叠人声。"""
    primary, trans, timed = [], [], []
    for i, (t, text) in enumerate(lines):
        if (primary and t == primary[-1][0] and re.search(r'[一-鿿]', text)
                and re.search(r'[A-Za-zぁ-ヿ가-힣]', primary[-1][1]) and not re.search(r'[一-鿿]', primary[-1][1])):
            trans.append((t, text))
            continue
        primary.append((t, text))
        if words is not None:
            timed.append(words[i])
    return primary, trans, timed if words is not None else None


class Lyrics:
    def __init__(self, lines: list[tuple[float, str]], trans: list[tuple[float, str]],
                 words: list[list[tuple[float, float, str]]] | None = None):
        self.times = [t for t, _ in lines]
        self.lines = [s for _, s in lines]
        self.words = words if words is not None else None
        self.trans = _translations(lines, trans)
        self.retry_translation = False

    def __bool__(self):
        return bool(self.lines)

    def at(self, pos: float) -> tuple[int, str, str]:
        """-> (行号, 歌词, 翻译)；还没到第一行时行号为 -1。"""
        i = bisect.bisect_right(self.times, pos) - 1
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
    RETRY_MS = (1500, 4000, 12000, 30000, 60000)

    def __init__(self, parent=None):
        super().__init__(parent)
        ui(lambda: None)
        # 优先尊重系统网络配置，不自动切换到直连。
        self._direct = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0), headers=HEADERS,
                                    trust_env=True, follow_redirects=True)
        # 两次尝试均继承用户网络配置，连接池相互独立。
        self._client = self._direct
        self._proxy = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0), headers=HEADERS,
                                   trust_env=True, follow_redirects=True)
        # 只有 _fetch 在线程池执行；媒体切换、完成回调和重试统一在 Qt 主线程串行处理。
        self._cache: dict[str, Lyrics] = {}
        self._versions = {}
        self._pending: dict[str, dict] = {}
        self._active = ""
        self._media: dict = {}
        self._miss = False
        self._failures = 0
        self._translation_attempts = 0
        self._retry_timer = QtCore.QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._retry)

    def _get(self, url: str, **kwargs):
        """使用系统/环境代理。"""
        last_error = None
        for client in (self._client, self._proxy):
            if client is None:
                continue
            try:
                response = client.get(url, **kwargs)
                # 遇到限流时走退避，不立即重复请求。
                if response.status_code == 403 or response.status_code >= 500:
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
        return k in self._cache or (k == self._active and self._miss)

    def reset(self):
        self._retry_timer.stop()
        self._active = ""
        self._media = {}
        self._miss = False
        self._failures = 0
        self._translation_attempts = 0

    @staticmethod
    def _searchable(m: dict) -> bool:
        return 30 <= float(m.get("duration") or 0) <= 15 * 60

    @classmethod
    def _can_fallback(cls, m: dict) -> bool:
        return cls._searchable(m) and bool((m.get("artist") or "").strip())

    @classmethod
    def _different_recording(cls, old, new):
        if not old or new.get('song_id'):
            return False
        return (cls._searchable(old) and cls._searchable(new)
                and abs(float(old['duration'])-float(new['duration'])) > 4) or bool(
                    old.get('album') and new.get('album') and _name(old['album']) != _name(new['album']))

    def get(self, m: dict) -> Lyrics | None:
        """选择当前曲目。命中直接返回，否则后台查询，完成后发 ready(key)。"""
        if not cfg.get("media.lyrics", True) or not m.get("title"):
            self.reset()
            return None
        k = self.key(m)
        if k != self._active:
            self.reset()
            self._active = k
        if self._different_recording(self._versions.get(k), m):
            self._cache.pop(k, None)
            self._versions.pop(k, None)
            self._retry_timer.stop()
            self._translation_attempts = 0
        if k in self._cache:
            cached = self._cache[k]
            if cached.retry_translation and k not in self._pending and not self._retry_timer.isActive():
                self._media = dict(m)
                self._schedule_translation(cached)
            return cached
        if self._different_recording(self._media, m):
            self._miss = False
        # SMTC 经常先给标题，再给时长。缺时长不能作为搜索无结果缓存；
        # 同一首歌后续的零时长抖动也不能覆盖已经可用的重试参数。
        latest = dict(m)
        if self._searchable(self._media) and not self._searchable(m):
            latest["duration"] = self._media["duration"]
        if self._media.get("artist") and not m.get("artist"):
            latest["artist"] = self._media["artist"]
        if self._can_fallback(latest) and not self._can_fallback(self._media):
            self._miss = False
        self._media = latest
        if self.waiting_for_metadata():
            return None  # 未发起查询，不写负缓存
        if not self._miss and not self._retry_timer.isActive():
            self._start()
        return None

    def waiting_for_metadata(self) -> bool:
        return not self._media.get("song_id") and not self._searchable(self._media)

    def _start(self):
        k = self._active
        if not k or k in self._pending or k in self._cache:
            return
        self._pending[k] = self._media
        run_bg(self._fetch, self._media, on_done=lambda res: self._done(k, res),
               on_error=lambda exc: self._done(k, None, exc))

    def _done(self, k: str, res: Lyrics | None, error: Exception | None = None):
        requested = self._pending.pop(k)
        if k == self._active and self._different_recording(requested, self._media):
            self._start()
            return
        if res:
            self._cache[k] = res
            self._versions[k] = {key: requested.get(key) for key in ('album', 'duration')}
            if len(self._cache) > 60:
                oldest = next(iter(self._cache))
                self._cache.pop(oldest)
                self._versions.pop(oldest, None)
        if k != self._active:
            return  # 旧曲目可以预热缓存，但不能抢 UI 或在后台无限重试
        if not res and not self._can_fallback(requested) and self._can_fallback(self._media):
            # 按 ID 的首次请求期间才拿到时长或歌手，现在也可以匹配备用源。
            self._start()
            return
        if error is not None:
            delay = self.RETRY_MS[min(self._failures, len(self.RETRY_MS) - 1)]
            if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 429:
                delay = max(delay, 60000)
            self._failures += 1
            self._retry_timer.start(delay)
            if self._failures <= 2:
                # 不记录 URL、歌名、请求参数或响应内容。
                reason = (f"HTTP {error.response.status_code}" if isinstance(error, httpx.HTTPStatusError)
                          else type(error).__name__)
                print(f"[lyrics] {reason}; retry in {delay}ms")
            # 一次短暂故障先静默恢复，连续失败再给出手动重试入口。
            if self._failures > 1 or delay >= 60000:
                self.failed.emit(k)
            return
        self._failures = 0
        self._miss = not res
        if res and res.retry_translation:
            self._schedule_translation(res)
        self.ready.emit(k)

    def _schedule_translation(self, lyrics):
        delays = (4000, 15000, 60000)
        if self._translation_attempts >= len(delays):
            lyrics.retry_translation = False
        elif cfg.get('media.lyric_translation', True):
            self._retry_timer.start(delays[self._translation_attempts])

    def _enriched(self, key, result):
        requested = self._pending.pop(key)
        cached = self._cache.get(key)
        if not cached or self._different_recording(requested, self._versions.get(key, {})):
            if self._active == key:
                self._start()
            return
        if result and any(result.trans):
            self._cache[key] = result
            if key == self._active:
                self.ready.emit(key)
        elif key == self._active:
            self._schedule_translation(cached)

    def _retry(self):
        if not cfg.get("media.lyrics", True):
            self.reset()
            return
        k = self._active
        cached = self._cache.get(k)
        if cached and cached.retry_translation and k not in self._pending:
            if cfg.get('media.lyric_translation', True):
                self._translation_attempts += 1
                self._pending[k] = self._media
                run_bg(self._netease, self._media, on_done=lambda res: self._enriched(k, res),
                       on_error=lambda exc: self._enriched(k, None))
            return
        self._start()

    def retry_now(self, k: str) -> bool:
        if not k or k != self._active:
            return False
        if k in self._pending:
            return True  # 自动重试已发出，复用同一个请求
        if not self._retry_timer.isActive():
            return False
        self._retry_timer.stop()
        self._retry()
        return k in self._pending

    # ---------------- 网络 ----------------
    def _fetch(self, m: dict) -> Lyrics | None:
        had_error = None
        try:
            lyrics = self._netease(m)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            had_error = exc
            lyrics = None
        if lyrics:
            lyrics.origin='网易云'
            return lyrics
        try:
            lyrics = self._lrclib(m)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            had_error = exc
            lyrics = None
        if lyrics:
            # 主源临时失败时先展示备用原文，不能把单语结果永久当作完整缓存。
            lyrics.origin='LRCLIB'
            limited = isinstance(had_error, httpx.HTTPStatusError) and had_error.response.status_code == 429
            lyrics.retry_translation = bool(had_error and not limited and not any(lyrics.trans))
            return lyrics
        if had_error is not None:
            # 至少一个来源网络失败：按暂时失败处理，不落成“真无歌词”。
            raise had_error
        return None

    @staticmethod
    def _netease_json(response: httpx.Response) -> dict:
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or str(payload.get("code", 200)) != "200":
            raise ValueError("歌词服务返回异常状态")
        return payload

    def _netease(self, m: dict) -> Lyrics | None:
        sid = str(m.get("song_id") or "") or self._search(m)
        if not sid:
            return None
        r = self._get(API + "/song/lyric", params={"id": sid, "lv": 1, "tv": -1, "yv": 1, "ytv": 1})
        j = self._netease_json(r)
        if j.get("nolyric") or j.get("uncollected"):
            return None

        def text_of(field):
            part = j.get(field)
            if isinstance(part, str):
                return part
            return part["lyric"] if isinstance(part, dict) and isinstance(part.get("lyric"), str) else ""

        lrc_text, yrc_text = text_of("lrc"), text_of("yrc")
        if not (lrc_text or yrc_text):
            raise ValueError("歌词响应不完整")
        original, lrc_words = parse_lrc_words(lrc_text)
        original, embedded, lrc_words = _bilingual_lines(original, lrc_words)
        classic = _translation_track(text_of('tlyric')) or embedded
        synced = _translation_track(text_of('ytlrc') or text_of('ytranslation'))
        lines, words = parse_yrc(yrc_text) if yrc_text else ([], None)
        if not lines:
            lyr = Lyrics(original, classic, lrc_words)
            if synced:
                alternate = _translations(original, synced)
                lyr.trans = [a or b for a, b in zip(lyr.trans, alternate)]
        else:
            lyr = Lyrics(lines, synced, words)
            # YRC 和普通 LRC 可能分别以起唱点和预滚点标时。先在普通轨配对，
            # 再借原文定位到逐词轨；重复句按最近位置消歧，不强制整首按序号配对。
            by_text = {}
            for (at, text), translated in zip(original, _translations(original, classic)):
                if translated:
                    by_text.setdefault(_line_key(text), []).append((at, translated))
            direct = _translations(lines, classic)
            for i, (at, text) in enumerate(lines):
                if lyr.trans[i] or not text:
                    continue
                matches = by_text.get(_line_key(text), ())
                nearest = min(matches, key=lambda pair: abs(pair[0]-at), default=None)
                lyr.trans[i] = nearest[1] if nearest and abs(nearest[0]-at) <= 5 else direct[i]
        return lyr if lyr else None

    def _search(self, m: dict) -> str:
        dur = float(m.get("duration") or 0)
        if not self._searchable(m):
            return ""  # 避免把没有时间轴或很长的视频误配为歌曲
        title = re.sub(r"\s*[\(（\[【].*?[\)）\]】]\s*", " ", m.get("title") or "").strip() or m.get("title", "")
        q = f"{title} {m.get('artist') or ''}".strip()
        r = self._get(API + "/search/get/web", params={"s": q, "type": 1, "limit": 8})
        result = self._netease_json(r).get("result")
        if not isinstance(result, dict):
            raise ValueError("歌曲搜索响应不完整")
        songs = result.get("songs") or []
        exact = _name(m.get("title"))
        artist = _name(m.get("artist"))
        artists = set(re.split(r"\s*(?:/|,|;|&|、|·|\bfeat\.? |\bft\.? )\s*", artist)) | {artist}
        names = {exact}
        if not re.search(r"live|remix|cover|伴奏|现场|翻唱|加速|降调|慢速|acoustic|instrumental|remaster|slowed|sped up|unplugged|重制|不插电", exact):
            names.add(_name(title))
        matches = []
        for song in songs:
            delta = abs((song.get("duration") or 0) / 1000 - dur)
            singers = [_name(row.get("name")) for row in song.get("artists") or [] if isinstance(row, dict)]
            if singers and artist and not artists.intersection(singers):
                continue
            name = _name(song.get("name"))
            if song.get("id") and name in names and delta <= 4:
                album = _name((song.get("album") or {}).get("name"))
                matches.append((name != exact, delta, album != _name(m.get("album")), str(song["id"])))
        return min(matches)[-1] if matches else ""

    def _lrclib(self, m: dict) -> Lyrics | None:
        dur = float(m.get("duration") or 0)
        artist = m.get("artist") or ""
        if not self._can_fallback(m):
            return None
        params = {"track_name": m["title"], "artist_name": artist}
        response = self._get("https://lrclib.net/api/search", params=params,
                             headers={"User-Agent": "LumaIsle",
                                      "Referer": "https://lrclib.net/"})
        response.raise_for_status()
        matches = []
        records = response.json()
        if not isinstance(records, list):
            raise ValueError("备用歌词响应不完整")
        for record in records:
            if (_name(record.get("trackName")) != _name(m["title"])
                    or _name(record.get("artistName")) != _name(artist)):
                continue
            delta = abs((record.get("duration") or 0) - dur)
            if delta <= 4:
                same_album = _name(record.get("albumName")) == _name(m.get("album"))
                matches.append((not same_album, delta, record))
        for _, _, record in sorted(matches, key=lambda item: item[:2]):
            lines, words = parse_lrc_words(record.get("syncedLyrics"))
            if lines:
                lines, translations, words = _bilingual_lines(lines, words)
                return Lyrics(lines, translations, words)
        return None
