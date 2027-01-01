"""光寻、回响与感知的纯数据逻辑。不执行命令，不将文件、正文及账户写入历史。"""
from __future__ import annotations
import ast
from collections import deque
from dataclasses import dataclass, asdict
from datetime import datetime
import json
import math
import operator
import os
from pathlib import Path
import re
import time

SCENES = {'normal':'日常', 'music':'音乐', 'work':'开发', 'game':'游戏', 'office':'办公', 'meeting':'会议',
        'cinema':'观影', 'night':'夜间', 'battery':'节能'}
PERSONAS = {'natural':'自然', 'quiet':'安静', 'lively':'活泼', 'focus':'专注', 'sleepy':'慵懒'}
HOME = {'companion':('hero', 'player', 'actions', 'launcher', 'pulse', 'today'),
      'work':('hero', 'pulse', 'today', 'actions', 'player', 'launcher'),
      'music':('player', 'hero', 'actions', 'launcher', 'today', 'pulse'),
      'tools':('hero', 'launcher', 'today', 'actions', 'pulse', 'player')}
CARDS = {'hero':'海岬与小脸', 'player':'音乐播放台', 'actions':'快捷操作', 'launcher':'启动与任务', 'pulse':'性能图', 'today':'今日概览'}
WIDGETS = {'lyrics':'桌面歌词', 'music':'音乐播放台', 'sys':'性能曲线', 'agents':'任务台', 'weather':'实况天气', 'timer':'倒计时'}
TRIGGERS = {'app':'前台应用', 'playing':'播放音乐', 'sharing':'屏幕捕获', 'battery':'电池供电', 'fullscreen':'全屏', 'night':'时段', 'headphones':'耳机输出'}


def ordered(values, allowed):
    keys = list(allowed)
    return list(dict.fromkeys([x for x in values if isinstance(x, str) and x in keys]+keys)) if isinstance(values, (list, tuple)) else keys


def calculate(text):
    text = text.strip()
    if not 1 <= len(text) <= 72 or not re.fullmatch(r'[\d.()+*/% -]+', text):
        return None
    ops = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Div:operator.truediv, ast.Mult:operator.mul, ast.Mod:operator.mod}

    def ev(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            x = float(node.value)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            x = ev(node.operand)*(-1 if isinstance(node.op, ast.USub) else 1)
        elif isinstance(node, ast.BinOp) and type(node.op) in ops:
            x = ops[type(node.op)](ev(node.left), ev(node.right))
        else:
            raise ValueError
        if not math.isfinite(x) or abs(x) > 1e15:
            raise ValueError
        return x
    try:
        return f'{ev(ast.parse(text, mode="eval").body):.12g}'
    except (SyntaxError, ValueError, ArithmeticError, RecursionError):
        return None


def interpret(text):
    value = text.strip()
    m = re.fullmatch(r'(\d{1,4})\s*(m|min|分钟|s|秒|h|小时)', value, re.I)
    if m:
        seconds = int(m[1])*({'s':1, '秒':1, 'h':3600, '小时':3600}.get(m[2].lower(), 60))
        if 0 < seconds <= 86400:
            return 'timer', seconds, '开始倒计时 · '+value
    m = re.fullmatch(r'(音量|亮度|vol|brightness)\s*(\d{1,3})%?', value, re.I)
    if m and int(m[2]) <= 100:
        label = '音量' if m[1].lower() in ('音量', 'vol') else '亮度'
        return ('volume' if label == '音量' else 'brightness'), int(m[2]), f'设置{label}为 {m[2]}%'
    m = re.fullmatch(r'(翻译|天气|笔记)\s+(.+)', value)
    if m:
        return {'翻译':'translate', '天气':'weather', '笔记':'note'}[m[1]], m[2], m[1]+' · '+m[2][:40]
    m = re.fullmatch(r'(-?\d{1,10}(?:\.\d+)?)\s*(km|mi|kg|lb|cm|in|°?[cf])', value, re.I)
    if m:
        rate, offset, unit = {'km':(.621371, 0, 'mi'), 'mi':(1.609344, 0, 'km'), 'kg':(2.20462, 0, 'lb'), 'lb':(.45359237, 0, 'kg'),
            'cm':(1/2.54, 0, 'in'), 'in':(2.54, 0, 'cm'), 'c':(1.8, 32, '°F'), 'f':(5/9, -160/9, '°C')}[m[2].lower().strip('°')]
        result = f'{float(m[1])*rate+offset:.7g} {unit}'
    else:
        result = calculate(value)
    if result is not None:
        return 'copy', result, '=  '+result+'   ·   复制结果'


def match(rule, context):
    if not isinstance(rule, dict) or rule.get('scene') not in SCENES or not rule.get('enabled', True):
        return False
    kind = rule.get('when')
    arg = str(rule.get('value', '')).strip().lower()
    if kind == 'app':
        return bool(arg and arg == str(context.get('app', '')).lower())
    if kind == 'night':
        if not re.fullmatch(r'(?:[01]?\d|2[0-3])-(?:[01]?\d|2[0-3])', arg):
            return False
        a, b = map(int, arg.split('-'))
        h = context.get('hour', time.localtime().tm_hour)
        return a <= h < b if a < b else a != b and (h >= a or h < b)
    return kind in TRIGGERS and bool(context.get(kind))


class SceneEngine:

    def __init__(self):
        self.current = 'normal'
        self.candidate = None
        self.since = 0.

    def resolve(self, rules, context, manual='', now=None):
        now = time.monotonic() if now is None else now
        target = manual if manual in SCENES else next((r['scene'] for r in rules if match(r, context)), 'normal')
        if self.candidate != target:
            self.candidate, self.since = target, now
        if manual in SCENES or target == 'meeting' or now-self.since >= 2.:
            self.current = target
        return self.current


@dataclass
class Event:
    stamp: float
    source: str
    page: str
    pinned: bool = False
    done: bool = False
    remind: float = 0.


class Timeline:

    def __init__(self, path, days=3):
        self.path = Path(path)
        self.days = days
        self.events = []
        self.dirty = False
        if not days:
            return
        try:
            entries = json.loads(self.path.read_text(encoding='utf8'))
            for e in entries[:300]:
                if isinstance(e, dict) and re.fullmatch('[a-z_]{1,24}', str(e.get('source'))) and re.fullmatch('[a-z_]{1,24}', str(e.get('page'))):
                    self.events.append(Event(float(e['stamp']), e['source'], e['page'], bool(e['pinned']), bool(e['done']), float(e['remind'])))
        except (OSError, TypeError, KeyError, ValueError):
            pass
        self.prune()

    def prune(self):
        cutoff = time.time()-self.days*86400 if self.days else 0
        kept = [e for e in self.events if cutoff <= e.stamp <= time.time()+86400][:300]
        if len(kept) != len(self.events):
            self.dirty = True
        self.events = kept

    def add(self, source, page):
        if not re.fullmatch('[a-z_]{1,24}', source) or not re.fullmatch('[a-z_]{1,24}', page):
            return
        now = time.time()
        if self.events and self.events[0].source == source and now-self.events[0].stamp < 2:
            return
        self.events.insert(0, Event(now, source, page))
        self.dirty = True
        self.prune()

    def flush(self):
        if not self.dirty:
            return
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps([asdict(e) for e in self.events] if self.days else []), encoding='utf8')
        os.replace(tmp, self.path)
        self.dirty = False

    def today(self):
        return sum(datetime.fromtimestamp(e.stamp).date() == datetime.now().date() for e in self.events)


class Metrics:

    def __init__(self):
        self.frames = deque(maxlen=360)
        self.cost = deque(maxlen=360)
        self.memory = deque(maxlen=180)
        self.start = time.monotonic()
        self.boot = None
        self.last = None
        self.cpu = None

    def rendered(self, started, active):
        now = time.perf_counter()
        if self.boot is None:
            from .start_guard import started as origin
            self.boot = round(max(0, now-origin)*1000, 1)
        if active:
            if self.last and 0 < now-self.last < .5:
                self.frames.append((now-self.last)*1000)
            self.cost.append((now-started)*1000)
        self.last = now if active else None

    def report(self, budget, services):

        def stats(items):
            values = sorted(items)
            if not values:
                return None
            return dict(n=len(values), median_ms=round(values[len(values)//2], 2), p95_ms=round(values[int(.95*(len(values)-1))], 2))
        return dict(uptime_s=int(time.monotonic()-self.start), first_paint_ms=self.boot, frame_intervals=stats(self.frames),
                    draw=stats(self.cost), over_budget=sum(x > budget*1.5 for x in self.frames), budget_ms=budget,
                    process_cpu=self.cpu, memory_mb=list(self.memory), services=[{k:r.get(k) for k in ('name', 'status', 'init_ms', 'paused')} for r in services])
