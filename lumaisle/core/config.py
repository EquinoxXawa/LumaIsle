# -*- coding: utf-8 -*-
"""配置：项目根目录下的 config.json，缺省值见 DEFAULTS。点号路径读写：cfg.get("weather.city")。"""
from __future__ import annotations

import copy
import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

from PySide6 import QtCore
from .preferences import OPTIONAL, FRESH, clean

def _resolve_root() -> Path:
    """Find the real project/install root.

    A hotfix module lives under ``data/hotfix/versions/<ver>/lumaisle/...`` and
    must still treat the real app directory (where run.pyw / assets / config.json
    live) as ROOT, otherwise icons and user config disappear while a hotfix is
    active.
    """
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent)
    try:
        argv0 = Path(sys.argv[0]).resolve()
        if argv0.parent != Path.cwd() or argv0.exists():
            candidates.append(argv0.parent)
    except Exception:
        pass
    here = Path(__file__).resolve().parents[2]
    candidates.append(here)
    for start in candidates:
        for p in (start, *start.parents):
            if (p / "run.pyw").is_file() and (p / "lumaisle").is_dir():
                return p
    return here


ROOT = _resolve_root()
CONFIG_PATH = ROOT / "config.json"
CONFIG_BACKUP = ROOT / "config.backup.json"
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

EFFECTS = {
    "lyric_scene": "歌词背景 · 流动光幕",
    "glass": "光学玻璃与悬浮阴影", "refraction": "边缘折射与指针追光",
    "breath": "呼吸与边缘流光", "touch": "磁吸、触感与回弹",
    "pet": "小脸光晕与情绪", "clock": "时钟数字滚动", "daylight": "昼夜环境光",
    "weather": "天气微动画", "spectrum": "真实频谱 · 本机输出分析",
    "music": "音乐律动与光照", "art": "封面换场与取色", "rail": "边缘播放进度",
    "instruments": "性能微型仪表", "alerts": "通知与音量动效", "transition": "场景交接",
    "horizon": "海平线与涟漪", "stories": "待机彩蛋与星光",
}

_CUE_KEYS = ('mail', 'done', 'need', 'download', 'device', 'message', 'translate')
DEFAULTS: dict = {
    'public': {'performance':'balanced','language':'zh','pause':False,'sdk':False,'sensitive':True,'remote':False,'intro':True},
    'access': {k:False for k in OPTIONAL},
    "hub": {"layout":"companion","columns":2,"order":[],"hidden":[],"large":[],"nav":[],
            "favorites":[],"labels":True,"scene":"","automatic":False,"rules":[],"persona":"natural",
            "environment":True,"player":"flow","overview":False,"days":3,"capture_prompt":True,
            "image_prompt":False,"clip_search":False,"local_lrc":{},"player_offsets":{},"pinned_player":"",
            "translation_px":0,"swap":False,"font":"","custom_theme":{}},
    "signals": {"enabled": True, "hold": True, "merge": True, "summary": True, "fullscreen_quiet": False,
                "hide": False, "mask_screen": True, "thumbnail": False, "motion": 1,
                "track": False, "keyboard": False, "vip": "",
                **dict.fromkeys(('agents','mail','message','download','network','device','controls',
                                 'timer','tools','update','error','weather','stock','power','storage',
                                 'display','resource','reminder'),True)},
    "downloads": {"auto": True, "folders": []},
    "reading": {"mode": "smart", "fixed_ms": 5000, "progress": True},
    "orbit": {"mode": "auto", "motion": True, "hover": True, "glow": True,
              "rail": True, "depth": True, "pet": True,
              "agents": True, "download": True, "translate": True, "privacy": True,
              "mail": True, "device": True, "message": True, "timer": True},
    "cues": {
        "enabled": True, "bank": "mist", "level": "normal",
        **dict.fromkeys(_CUE_KEYS, True),
        **{'tone_'+k: 'auto' for k in (*_CUE_KEYS, 'privacy', 'proxy')},
    },
    "effects": {"enabled": True, "level": 2, "cover_style": "mist", **dict.fromkeys(EFFECTS, True)},
    "island": {
        "edge": "top",              # top / bottom / left / right
        "pos": 0.5,                 # 沿边位置 0..1
        "screen": 0,
        "screen_name": "",          # 拖动后记住显示器名称；兼容旧配置的序号
        "hidden_pages": [],         # 隐藏的导航页；关闭股票页也会停止行情和提醒
        "theme": "auto",            # auto 或内置岛屿色谱 ID
        "glass_opacity": 1.0,       # 毛玻璃背景不透明度 0.25–1.0；越小越透出桌面
        "hide_fullscreen": False,      # True = 前台全屏（游戏/视频）时隐藏灵动岛
        "hover_expand_ms": 120,
        "collapse_delay_ms": 320,
        "exclude_from_capture": False,  # False = 灵动岛出现在截图 / 录屏里（使用无桌面回读的合成玻璃）
        "blur_fps": 8,
        "scale": 1.0,
        "reduce_motion": None,      # 未指定时使用 Windows 系统动画偏好
        "default_tab": "home",
        "expand_mode": "hover",     # hover = 悬停展开 / always = 常驻展开 / never = 保持收起
        "pinned": False,            # 旧版"保持展开"（兼容）
        "idle_modules": ["pet", "clock", "date", "weather", "jobs"],
        "music_modules": ["cover", "lyrics", "bars", "play", "jobs"],
        "compact_view": "clock",    # 收起态视图：clock / pet / music（滚轮切换）
        "auto_scene": True,         # 自动场景：隐私警示优先，音乐→歌词，空闲在时间/小脸间轮换
        "idle_scene": "both",       # 空闲场景：both（时间/小脸轮换）/ clock / pet
        "manual_hold_s": 30,        # 滚轮手动覆盖自动场景的时长（秒）
        "music_pause_hold_s": 8,    # 音乐暂停/切歌后保留歌词场景的时长（秒）
        "shape": "notch",           # 收起态形态：notch 顶部刘海 / capsule 悬浮胶囊 / indicator 极简指示条
        "edge_strip": False,        # 收起时仅显示沿吸附边的 4 像素细条
        "auto_cycle_s": 30,         # 时间天气与小形象自动轮换的间隔（秒），0 = 不轮换
        "passthrough": False,       # 可穿透：鼠标穿过灵动岛，只响应右键（不影响展开 / 收起）
        "draggable": True,          # 是否允许按住拖动；False = 锁定位置不可拖动
    },
    "hotkeys": {
        "toggle": "Ctrl+Alt+I",
        "translate": "Ctrl+Alt+J",
        "clipboard": "Ctrl+Alt+V",
        "find": "Ctrl+Alt+Space",
    },
    "update": {
        "auto_check": True,          # 仅自动检查新版本，不自动下载/安装
        "skipped_version": "",       # 用户选择忽略的版本
        "hotfix_interval_s": 180,    # 热修复检查间隔（秒）；条件请求，低内存低流量
    },
    "privacy": {
        "style": "halo",
        "sound": True,
        "popup": True,        # 设备开始被占用时展开醒目隐私警示
        "indicator": True,    # 收起态显示麦克风/摄像头指示点
        "flash": True,        # 设备被占用期间灵动岛/刘海边缘呼吸警示
        "duration_ms": 5200,  # 警示展示时长
    },
    "proxy": {
        "notice": True,       # 代理启用/关闭时在灵动岛展开状态提醒
        "sound": True,        # 状态提醒提示音
        "duration_ms": 4600,  # 提醒展示时长
    },
    "media": {
        "auto_show": True,           # 开始播放时收起态自动切到音乐（暂停 8 秒后切回）
        "lyrics": True,              # 收起态显示歌词（网易云优先，LRCLIB 回退）
        "lyric_size": 13,            # 收起态歌词字号（px，10–28）；灵动岛宽高随歌词自适应
        "lyric_offset_ms": 0,        # 读取位置补偿（毫秒，正数提前）
        "lyric_translation": True,   # 显示翻译行（网易云 tlyric）
        "lyric_karaoke": True,       # 当前歌词行卡拉 OK 进度着色
        "netease_log": True,         # 读取网易云本地日志获得播放状态与进度（网易云默认不接入系统媒体控件）
        "priority": [], "ignored":[], "kinds":{}, "library":"", "online":True,
    },
    "notify": {
        # wpndatabase 中的 NotificationHandler.PrimaryId 前缀 -> 显示名 / 类型
        "toast_apps": {
            "QQ": {"name": "QQ", "kind": "qq"},
            "QQToast": {"name": "QQ", "kind": "qq"},
            "QQExtension": {"name": "QQ", "kind": "qq"},
            "QQNT": {"name": "QQ", "kind": "qq"},
            "ThunderbirdToast": {"name": "邮件", "kind": "mail"},
            "Weixin": {"name": "微信", "kind": "wechat"},
            "WeixinToast": {"name": "微信", "kind": "wechat"},
            "WeixinShare": {"name": "微信", "kind": "wechat"},
            "WeChat": {"name": "微信", "kind": "wechat"},
            "WeChatToast": {"name": "微信", "kind": "wechat"},
        },
        # 任务栏闪烁（FlashWindow）的进程 -> 显示名 / 类型
        "flash_processes": {
            "weixin.exe": {"name": "微信", "kind": "wechat"},
            "wechat.exe": {"name": "微信", "kind": "wechat"},
            "qq.exe": {"name": "QQ", "kind": "qq"},
            "thunderbird.exe": {"name": "邮件", "kind": "mail"},
        },
        "open": {
            "qq": "",          # 例：C:/Program Files/Tencent/QQNT/QQ.exe
            "wechat": "",      # 例：C:/Program Files/Tencent/Weixin/Weixin.exe
            "mail": "",        # 例：C:/Program Files/Mozilla Thunderbird/thunderbird.exe
        },
    },
    "stocks": {
        # 自选（腾讯财经代码：sh/sz/bj + 6 位，hk + 5 位，us + 代码）；也可在股票页点 + 搜索添加、右键删除
        "watchlist": ["sh000001", "sz399001", "sz399006", "hk00700", "usAAPL", "usNVDA", "usQQQ"],
        "interval": 5,
        "pct_alert": 3.0,            # 涨跌幅绝对值超过它时提醒（每只每天每个方向一次）
        "alerts": {},                # {"sh688256": {"above": 1500, "below": 1200}}
    },
    "weather": {
        "api_key": "",         # 留空 = 使用 Open-Meteo（免费、无需 Key）；填 OpenWeather Key 则改用 OpenWeather
        "city": "上海",
        "lat": None,
        "lon": None,
        "units": "metric",
        "lang": "zh_cn",
        "interval_min": 15,
        "cities": [],          # [{"name": "上海", "lat": 31.23, "lon": 121.47}]，第一个显示在收起态
    },
    "brightness": {"twinkle": ""},   # 留空 = 直接用 DDC/CI / WMI（便携版 Twinkle 每次调用都会弹"安装中"）
    "clash": {
        "config_dir": "%APPDATA%/io.github.clash-verge-rev.clash-verge-rev",
        "proxy_port": 7897,
        "app": "",                   # clash-verge.exe 路径（「打开 Clash Verge」按钮用）
    },
    "translate": {
        "api_key": "",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-flash",
        "import_from": "",           # 可选：从另一个 JSON 配置的 translate.api_key 读取 Key
    },
    "apps": {
        # 托盘里的应用（窗口被隐藏）：发送应用自己的"显示窗口"热键让它恢复（微信默认 Ctrl+Alt+W）
        "restore_hotkey": {
            "weixin.exe": "Ctrl+Alt+W",
            "wechat.exe": "Ctrl+Alt+W",
        },
    },
    "mail": {
        "interval_s": 5,           # 无 IDLE 时的只读检查间隔（秒）
        # IMAP 账户（首次运行自动从 Thunderbird 读取服务器和用户名）；填入授权码 / 应用专用密码后才会检查
        "imap": [],
        "notice_enabled": True,        # 新邮件在灵动岛弹出类似隐私提醒的卡片
        "notice_duration_ms": 3000,    # 邮件提醒展示时长
    },
    "agents": {
        "enabled": True,               # 只读监视本地 DSH / Codex / Claude Code 会话
        "interval_s": 4,               # 扫描间隔（秒）
        "preview": True,               # 弹窗显示本地最终答复摘要
        "notice": True,                # 需要处理 / 任务完成时在灵动岛提示
        "notice_duration_ms": 3000,    # Agent 提醒默认展示 3 秒，可在设置中调整
    },
    "live": {
        "models_dir": "models",     # parakeet-ja-0.6b-int8/ 与 silero_vad.onnx 所在目录
        "audio": {"source": "loopback", "device": "", "block_ms": 80},
        "vad": {"threshold": 0.4, "min_silence_ms": 350, "min_speech_ms": 200, "max_segment_s": 10},
        "asr": {"partial": True, "draft_mode": "rolling", "draft_interval_ms": 500, "draft_threads": 4,
                "final_engine": "parakeet", "final_threads": 6, "max_segment_s": 10, "context_prompt": False},
        "translate": {"enabled": True, "live": True, "live_min_interval_ms": 900, "live_min_new_chars": 4,
                      "context_lines": 3},
    },
    "learn": {
        "deck": "日语::生词",          # Anki 牌组
        "ankiconnect_url": "",        # 留空 = 本机 127.0.0.1:8765；AnkiConnect Android 填 手机IP:8765
        "auto_sync": False,           # 加词后 / 每 20 秒自动推送到 Anki（Anki 开着时）
        "screenshot": False,          # 加词时截取播放器画面作为卡片配图
        "player_title": "",           # 播放器窗口标题关键字（截图用），如 "Kazumi"
        "source": "",
    },
    "clipboard": {"max": 10},      # 只保留最近 10 条（置顶的不计）
    "launcher": [
        {"name": "文件资源管理器", "path": "%WINDIR%/explorer.exe"},
    ],
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("alerts",):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


# 便携偏好按允许列表导出。新接入的账户、端点、文件路径与扩展字段默认不导出。
_PORTABLE = {
    "orbit": set(DEFAULTS["orbit"]),
    "reading": set(DEFAULTS["reading"]),
    "hub": {"layout","columns","order","hidden","large","nav","favorites","labels","persona",
            "environment","player","overview","translation_px","swap","font"},
    "signals": set(DEFAULTS["signals"]) - {"vip"},
    "island": set(DEFAULTS["island"]) - {"screen_name", "screen"},
    "media": set(DEFAULTS["media"]) - {"library","online","netease_log","ignored","priority","kinds"},
    "effects": set(DEFAULTS["effects"]),
    "cues": set(DEFAULTS["cues"]),
    "hotkeys": set(DEFAULTS["hotkeys"]),
    "privacy": set(DEFAULTS["privacy"]),
    "proxy": set(DEFAULTS["proxy"]),
    "agents": {"interval_s","notice_duration_ms"},
    "clipboard": {"max"},
    "public": {"performance","language"},
    "mail": {"interval_s", "notice_enabled", "notice_duration_ms"},
    "weather": {"units", "lang", "interval_min"},
    "stocks": {"interval", "pct_alert"},
    "update": {"auto_check"},
}


def _validate_hub(data):
    from .voyage import TRIGGERS, SCENES
    hub = data.get('hub')
    defaults = DEFAULTS['hub']
    if not isinstance(hub, dict):
        data['hub'] = copy.deepcopy(defaults)
        return
    for key, default in defaults.items():
        if type(hub.get(key)) is not type(default):
            hub[key] = copy.deepcopy(default)
        if isinstance(default, list) and key != 'rules':
            hub[key] = list(dict.fromkeys(v for v in hub[key] if isinstance(v, str)))[:64]
    hub['rules'] = [rule for rule in hub['rules'] if isinstance(rule, dict)
                    and str(rule.get('scene')) in SCENES and str(rule.get('when')) in TRIGGERS][:64]
    hub['player_offsets'] = {k:v for k,v in hub['player_offsets'].items() if type(v) is int and -10000<=v<=10000}
    hub['local_lrc'] = {k:{t:p for t,p in v.items() if isinstance(p,str) and t in ('main','trans','roman')}
                        for k,v in hub['local_lrc'].items() if isinstance(v,dict)}
    if hub['days'] not in (0,1,3,7):hub['days']=3
    if not 9<=hub['translation_px']<=24:hub['translation_px']=0


def _preferences(data: dict) -> dict:
    result = {}
    for group, allowed in _PORTABLE.items():
        values = data.get(group, {})
        if not isinstance(values, dict):
            raise ValueError(f"无效配置分组：{group}")
        result[group] = {k: v for k, v in values.items() if k in allowed and (
            isinstance(v, (str, int, float)) or
            (isinstance(v, list) and all(isinstance(x, str) for x in v)))}
    return result


def expand(path: str) -> str:
    return os.path.expandvars(os.path.expanduser(str(path or "")))


class Config(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self._lock = threading.RLock()
        self.first_install = not CONFIG_PATH.exists() and not CONFIG_BACKUP.exists()
        self.data: dict = copy.deepcopy(DEFAULTS)
        self.recovery_note = ""
        self.load()

    def load(self):
        user = {}
        self.recovery_note = ""
        if CONFIG_PATH.exists():
            try:
                raw = CONFIG_PATH.read_text(encoding="utf-8")
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise ValueError("config.json 根节点必须是对象")
                user = parsed
                # 保留一份可用配置作为异常恢复点（不覆盖已有的无效备份判断）
                try:
                    if CONFIG_BACKUP.exists():
                        old_ok = False
                        try:
                            old_ok = isinstance(json.loads(CONFIG_BACKUP.read_text(encoding="utf-8")), dict)
                        except Exception:
                            old_ok = False
                        if not old_ok:
                            CONFIG_BACKUP.write_text(raw, encoding="utf-8")
                    else:
                        CONFIG_BACKUP.write_text(raw, encoding="utf-8")
                except Exception:
                    pass
            except Exception as e:  # noqa: BLE001
                # 损坏配置先隔离保存，再尝试从上次备份恢复
                try:
                    DATA_DIR.mkdir(exist_ok=True)
                    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                    broken = DATA_DIR / f"config-corrupt-{stamp}.json"
                    broken.write_bytes(CONFIG_PATH.read_bytes())
                    self.recovery_note = f"配置文件损坏，已隔离到 {broken.name}"
                except Exception:
                    self.recovery_note = "配置文件损坏"
                backup_ok = False
                if CONFIG_BACKUP.exists():
                    try:
                        b = json.loads(CONFIG_BACKUP.read_text(encoding="utf-8"))
                        if isinstance(b, dict):
                            user = b
                            backup_ok = True
                            self.recovery_note += "，已从 config.backup.json 恢复"
                    except Exception:
                        backup_ok = False
                if not backup_ok:
                    user = {}
                    self.recovery_note += "，已使用默认配置"
                print("config.json 解析失败：", e, self.recovery_note)
        with self._lock:
            if not user:
                user=copy.deepcopy(FRESH)
            elif 'access' not in user:
                # 旧安装只补齐访问状态，保留其城市、偏好和媒体来源，不重新运行首次引导。
                user['access']={key:True for key in OPTIONAL}
            self.data = clean(_merge(DEFAULTS, user))
            _validate_hub(self.data)
        if self.recovery_note:
            try:
                self.save()
            except Exception:
                pass
        if not CONFIG_PATH.exists():
            self.save()

    def save(self):
        with self._lock:
            text = json.dumps(self.data, ensure_ascii=False, indent=2)
        tmp = CONFIG_PATH.with_suffix(".tmp")
        # 写入前把上一份有效配置保留为备份；无效的备份不覆盖
        try:
            if CONFIG_PATH.exists():
                old_raw = CONFIG_PATH.read_text(encoding="utf-8")
                old_ok = False
                try:
                    old_ok = isinstance(json.loads(old_raw), dict)
                except Exception:
                    old_ok = False
                if old_ok:
                    CONFIG_BACKUP.write_text(old_raw, encoding="utf-8")
        except Exception:
            pass
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, CONFIG_PATH)

    def get(self, key: str, default=None):
        with self._lock:
            cur = self.data
            for part in key.split("."):
                if not isinstance(cur, dict) or part not in cur:
                    return default
                cur = cur[part]
            return cur

    def set(self, key: str, value, save: bool = True):
        with self._lock:
            parts = key.split(".")
            cur = self.data
            for part in parts[:-1]:
                cur = cur.setdefault(part, {})
            cur[parts[-1]] = value
        if save:
            self.save()

    def restore_backup(self):
        # 只恢复本机上一次有效配置，不从网络载入配置或执行命令。
        prior=json.loads(CONFIG_BACKUP.read_text(encoding='utf8'))
        if not isinstance(prior,dict) or not prior:raise ValueError('没有可用的备份')
        restored=clean(_merge(DEFAULTS,prior))
        _validate_hub(restored)
        with self._lock:
            old=self.data
            self.data=restored
            try:self.save()
            except Exception:
                self.data=old
                raise

    def reset_group(self,group):
        groups={'theme':('island.theme','island.glass_opacity','hub.custom_theme','effects'),
                'home':('hub.layout','hub.columns','hub.order','hub.hidden','hub.large','hub.nav','hub.favorites'),
                'hotkeys':('hotkeys',),'notices':('signals','reading','orbit','cues')}
        if group not in groups:raise ValueError('未知分组')
        for key in groups[group]:
            value=DEFAULTS
            for part in key.split('.'):value=value[part]
            self.set(key,copy.deepcopy(value),False)
        self.save()

    def reset_to_defaults(self, save: bool = True):
        """恢复所有设置为默认值（保留备份文件供回滚）。"""
        with self._lock:
            self.data = clean(_merge(DEFAULTS,FRESH))
        if save:
            self.save()

    def export_to(self, path: str):
        """仅导出可迁移偏好，不包含凭据、账号、城市、自选股或本地路径。"""
        p = Path(path)
        if p.resolve() in (CONFIG_PATH.resolve(), CONFIG_BACKUP.resolve()):
            raise ValueError("不能覆盖运行配置或其备份，请另选文件")
        with self._lock:
            text = json.dumps({"_format": "lumaisle.preferences.v1", **_preferences(self.data)},
                              ensure_ascii=False, indent=2)
        p.write_text(text, encoding="utf-8")
        return p

    def import_from(self, path: str):
        """导入配置 JSON；无效文件抛异常，不破坏当前配置。"""
        p = Path(path)
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("配置文件必须是 JSON 对象")
        with self._lock:
            if raw.get("_format") == "lumaisle.preferences.v1":
                self.data = _merge(self.data, _preferences(raw))
            else:
                self.data = _merge(DEFAULTS, raw)
            clean(self.data)
            _validate_hub(self.data)
        self.save()


cfg = Config()
