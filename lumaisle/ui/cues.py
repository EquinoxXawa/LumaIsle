"""本地短音效。音色和音量仅作用于光屿，不修改 Windows 混音器。"""
from functools import lru_cache
import hashlib
import io
from pathlib import Path
import time
import wave
import winsound

from ..core.config import cfg, DATA_DIR

CUES = {'mail': '新邮件', 'done': 'Agent 完成', 'need': '等待确认', 'download': '下载完成',
        'device': '发现设备', 'privacy': '隐私占用', 'proxy': '网络变化',
        'message': '普通消息', 'translate': '翻译完成'}
# 沿用已有配置键，兼容用户的默认选择和逐项覆盖。
BANKS = {'mist': '澄滴', 'wood': '磁扣'}
LEVELS = {'soft': ('轻声', .50), 'normal': ('标准', 1.), 'clear': ('清晰', 1.41)}


def bank_for(key=None):
    default = cfg.get('cues.bank', 'mist')
    if default not in ('mist', 'wood'):
        default = 'mist'
    override = cfg.get('cues.tone_'+key) if key in CUES else None
    return override if override in ('mist', 'wood') else default


def level():
    key = cfg.get('cues.level', 'normal')
    return key if isinstance(key, str) and key in LEVELS else 'normal'


def cue_path(key, bank=None):
    if key not in CUES:
        raise ValueError('未知提示音')
    if bank is None:
        bank = bank_for(key)
    if bank not in BANKS:
        raise ValueError('未知音色')
    name = key if bank == 'mist' else f'{bank}-{key}'
    return Path(__file__).resolve().parents[2]/'assets'/'cues'/(name+'.wav')


@lru_cache(maxsize=36)
def _gain_copy(source, volume):
    # PlaySound 不支持对单个异步提示音设置音量。只缓存用户选过的变体，原件不变。
    raw = source.read_bytes()
    digest = hashlib.blake2s(raw, digest_size=8).hexdigest()
    dest = DATA_DIR/'cue-cache'/f'{volume}-{digest}.wav'
    if dest.is_file() and dest.stat().st_size == len(raw):
        return dest
    gain = LEVELS[volume][1]
    with wave.open(io.BytesIO(raw), 'rb') as wav:
        settings = wav.getparams()
        frames = bytearray(wav.readframes(wav.getnframes()))
    samples = memoryview(frames).cast('h')
    for i, sample in enumerate(samples):
        samples[i] = max(-32768, min(32767, round(sample*gain)))
    dest.parent.mkdir(exist_ok=True, parents=True)
    tmp = dest.with_suffix('.tmp')
    with wave.open(str(tmp), 'wb') as wav:
        wav.setparams(settings)
        wav.writeframes(frames)
    tmp.replace(dest)
    return dest


def enabled(key):
    if key in ('privacy', 'proxy'):
        return bool(cfg.get(key+'.sound', True))
    return bool(cfg.get('cues.'+key, True))


class CuePlayer:
    def __init__(self):
        self.last = {}
        self.block_until = 0.

    def play(self, key, *, quiet=False, preview=False, bank=None):
        if key not in CUES:
            return False
        now = time.monotonic()
        if not preview:
            if not cfg.get('cues.enabled', True) or not enabled(key) or (quiet and key != 'privacy'):
                return False
            if now-self.last.get(key, -10.) < .95 or now < self.block_until and key != 'privacy':
                return False
        try:
            path = cue_path(key, bank)
            volume = 'soft' if getattr(self,'soft',False) and key!='privacy' and not preview else level()
            if volume != 'normal':
                path = _gain_copy(path, volume)
            flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
            winsound.PlaySound(str(path), flags)
        except (OSError, RuntimeError, ValueError, wave.Error, EOFError):
            return False
        if not preview:
            self.last[key] = now
            self.block_until = now+(.55 if key == 'privacy' else .15)
        return True
