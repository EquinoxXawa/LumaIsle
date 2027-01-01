"""本机会话 JSONL：仅提取状态、待确认问题和最终答复摘要，不展示推理内容或将摘要写入磁盘。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re


_UUID = re.compile(r'([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})$', re.I)
_BLOCK = 64 * 1024
_MAX_ROW = 1024 * 1024


def recent_files(root: Path, pattern: str, limit=24):
    files = []
    for path in root.glob(pattern):
        try:
            st = path.stat()
        except OSError:
            continue
        files.append((st.st_mtime_ns, path, st))
    files.sort(reverse=True)
    return [(path, st) for _, path, st in files[:limit]]


def timestamp(value, default=0.):
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (ValueError, OverflowError, OSError):
        return default


def _tail(fp, end, start=0):
    """从末尾倒序，跨块拼接。超大工具结果只跳过该行，不把整个会话读进内存。"""
    carry = b''
    while end > start:
        size = min(_BLOCK, end-start)
        end -= size
        fp.seek(end)
        pieces = fp.read(size).split(b'\n')
        pieces[-1] += carry
        for raw in reversed(pieces[1:]):
            if raw and len(raw) <= _MAX_ROW:
                yield raw
        carry = pieces[0][:_MAX_ROW+1]
    if carry and len(carry) <= _MAX_ROW:
        yield carry


def _json(raw):
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (ValueError, RecursionError):
        return {}


def codex_titles(root):
    titles = {}
    try:
        with (root/'session_index.jsonl').open('rb') as fp:
            for raw in _tail(fp, fp.seek(0, 2)):
                obj = _json(raw)
                sid = str(obj.get('id') or '').strip()
                if sid and sid not in titles:
                    titles[sid] = (str(obj.get('thread_name') or 'Codex 会话').strip()[:80],
                                   timestamp(obj.get('updated_at')))
                if len(titles) >= 128:
                    break
    except OSError:
        pass
    return titles


def session_id(path):
    match = _UUID.search(path.stem)
    if match:
        return match.group(1)
    with path.open('rb') as fp:
        meta = _json(fp.readline(_BLOCK))
    payload = meta.get('payload')
    if meta.get('type') == 'session_meta' and isinstance(payload, dict):
        return str(payload.get('id') or payload.get('session_id') or path.stem)
    return path.stem


def result_excerpt(text):
    """最终答复转纯文本；跳过代码、链接目标和常见敏感字段。绝不解析工具输出。"""
    if not isinstance(text, str):
        return ''
    text = re.sub(r'(?s)```.*?(?:```|$)', '', text[:16000])
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'(?i)https?://\S+|[A-Z]:[\\/]\S+|[\w.+-]+@[\w.-]+\.\w+', '…', text)
    lines = []
    for line in text.splitlines():
        line = re.sub(r'^[#>•*-]+\s*', '', line.strip()).replace('**', '').replace('`', '')
        if not line or line.startswith(('::', '|---', '| ---')):
            continue
        if re.search(r'(?i)password|authorization|bearer\s|api[ _-]?key|token\s*[:=]|密码|口令|密钥|授权码|验证码|sk-[a-z0-9_-]{8,}|[a-z0-9_-]{36,}', line):
            continue
        line = ' '.join(line.split())
        if line not in lines:
            lines.append(line)
        if len(lines) == 8:
            break
    return '\n'.join(lines)[:900]


def _elapsed(body):
    value = body.get('duration_ms')
    if isinstance(value, (int, float)) and 0 <= value <= 604800000:
        return round(value)
    return None


@dataclass(frozen=True)
class Signal:
    status: str
    token: str
    when: float
    label: str
    cwd: str = ""
    result: str = ""
    duration_ms: int | None = None


_CODEX = {
    'task_started': ('working', '正在执行任务'), 'turn_started': ('working', '正在执行任务'),
    'task_complete': ('done', '本轮任务已完成'), 'turn_completed': ('done', '本轮任务已完成'),
    'turn_aborted': ('stopped', '本轮任务已中止'), 'task_failed': ('stopped', '本轮任务执行失败'),
    'turn_failed': ('stopped', '本轮任务执行失败'), 'task_cancelled': ('stopped', '本轮任务已取消'),
    'request_user_input': ('need', '等待你的回答'), 'approval_request': ('need', '等待你的确认'),
    'user_input_received': ('working', '已收到回答，继续执行'),
    'approval_response': ('working', '已收到确认，继续执行'),
}


def codex_signal(raw):
    # 不搜索会话正文里的关键词。仅处理外层事件、明确的询问调用和对应回执。
    if b'"event_msg"' not in raw[:256] and b'"response_item"' not in raw[:256]:
        return None
    if b'"response_item"' in raw[:256] and b'"function_call' not in raw[:320]:
        return None
    if b'"event_msg"' in raw[:256] and (b'"item_completed"' in raw[:256] or b'"token_count"' in raw[:256]):
        return None
    obj = _json(raw)
    body = obj.get('payload')
    if not isinstance(body, dict):
        return None
    kind = body.get('type')
    if obj.get('type') == 'response_item':
        if kind == 'function_call' and body.get('name') == 'request_user_input':
            kind = 'request_user_input'
        elif kind == 'function_call_output':
            return ('reply', str(body.get('call_id') or ''))
        else:
            return None
    elif obj.get('type') != 'event_msg':
        return None
    if not isinstance(kind, str) or kind not in _CODEX:
        return None
    status, label = _CODEX[kind]
    token = (body.get('call_id') if status == 'need' else None) or body.get('turn_id') or obj.get('timestamp')
    result = result_excerpt(body.get('last_agent_message')) if status == 'done' else ''
    if status == 'need':
        args = body.get('arguments')
        details = _json(args) if isinstance(args, str) else body
        questions = details.get('questions') or []
        if isinstance(questions, list) and questions and isinstance(questions[0], dict):
            result = result_excerpt(questions[0].get('question'))
    return Signal(status, str(token or ''), timestamp(obj.get('timestamp')), label,
                  result=result, duration_ms=_elapsed(body))


def claude_signal(raw):
    obj = _json(raw)
    msg = obj.get('message')
    if obj.get('isSidechain') or not isinstance(msg, dict):
        return None
    role = obj.get('type') or msg.get('role')
    token = str(obj.get('uuid') or msg.get('id') or obj.get('timestamp') or '')
    ts = timestamp(obj.get('timestamp'))
    cwd = str(obj.get('cwd') or '')
    if role == 'user':
        return Signal('working', token, ts, '正在执行任务', cwd)
    if role != 'assistant':
        return None
    stop = msg.get('stop_reason')
    if stop in ('end_turn', 'stop_sequence'):
        parts = msg.get('content') or []
        text = parts if isinstance(parts, str) else '\n'.join(
            x['text'] for x in parts if isinstance(x, dict) and x.get('type') == 'text' and isinstance(x.get('text'), str))
        return Signal('done', token, ts, '本轮任务已完成', cwd, result_excerpt(text), _elapsed(obj))
    if stop in ('max_tokens', 'refusal'):
        return Signal('stopped', token, ts, '本轮任务已停止', cwd)
    content = msg.get('content')
    if isinstance(content, list) and any(isinstance(x, dict) and x.get('type') == 'tool_use'
            and x.get('name') == 'AskUserQuestion' for x in content):
        return Signal('need', token, ts, '等待你的回答', cwd)
    return Signal('working', token, ts, '正在执行任务', cwd)


class EventTail:
    """初次只找最近的有效状态；追加后只读取新写入的区域。"""
    def __init__(self):
        self.stamp = None
        self.end = 0
        self.current = None

    def update(self, path, st, parse):
        stamp = (st.st_size, st.st_mtime_ns, st.st_ino)
        if self.stamp == stamp:
            return []
        append = (self.stamp is not None and st.st_ino == self.stamp[2] and st.st_size > self.stamp[0])
        start = self.end if append else 0
        with path.open('rb') as fp:
            # 写到半行时把游标留在该行开头；下轮补齐后再解析。
            end = st.st_size
            if end:
                fp.seek(end-1)
                if fp.read(1) != b'\n':
                    fp.seek(max(start, end-_MAX_ROW))
                    fragment = fp.read(end-fp.tell())
                    last = fragment[fragment.rfind(b'\n')+1:]
                    if not _json(last):
                        if len(last) == _MAX_ROW:
                            return []
                        end -= len(last)
            events, replies = [], set()
            for raw in _tail(fp, end, start):
                event = parse(raw)
                if not event:
                    continue
                if isinstance(event, tuple):
                    replies.add(event[1])
                    continue
                if event.status == 'need' and event.token and event.token in replies:
                    event = Signal('working', event.token, event.when, '已收到回答，继续执行')
                events.append(event)
                if not append:
                    break
        self.stamp, self.end = stamp, end
        if not events and self.current and self.current.status == 'need' and self.current.token in replies:
            events.append(Signal('working', self.current.token, st.st_mtime, '已收到回答，继续执行'))
        if events or not append:
            self.current = events[0] if events else None
        return events[::-1]
