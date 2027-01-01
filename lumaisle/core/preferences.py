"""Privacy defaults for a new profile, independent of existing users' choices."""

import re

OPTIONAL = {
    "clipboard": "剪贴板历史",
    "notify": "应用通知",
    "agents": "本地 Agent",
    "downloads": "下载检测",
    "mailcheck": "邮箱检查",
    "stocks": "自选行情",
    "clash": "网络代理状态",
    "devices": "设备电量",
}
FRESH = {
    "access": {k: False for k in OPTIONAL},
    "weather": {"city": ""},
    "stocks": {"watchlist": []},
    "agents": {"preview": False},
    "downloads": {"auto": False},
    "launcher": [],
    "media": {"online": False, "netease_log": False, "priority": []},
    "clipboard": {"session": True},
    "hub": {"capture_prompt": False, "days": 0},
    "signals": {"thumbnail": False},
}
ALIASES = {
    "卡顿": "性能",
    "耗电": "性能",
    "发热": "性能",
    "歌词不准": "偏移",
    "歌词不同步": "偏移",
    "不想被截图": "参与截图",
    "一直展开": "展开方式",
    "开机启动": "开机自启",
    "游戏": "全屏",
    "消息太多": "合并",
    "勿扰": "专注",
    "音效": "提示音",
}


def sensitive(text):
    s = str(text or "")[:8000].strip()
    if re.fullmatch(r"\d{4,8}", s):
        return True
    if re.fullmatch(r"(?:\d[ -]?){13,19}", s):
        return True
    return bool(
        re.search(
            r"(?i)(验证码|校验码|一次性密码|口令|verification code|one.time code|\botp\b|"
            r"-----BEGIN [A-Z ]*PRIVATE KEY|\bbearer\s+\S+|\b(?:sk-|gh[pousr]_|github_pat_)[\w-]{12,}|"
            r'(?:api[_ -]?key|password|passwd|token|secret|密码|授权码)[\s"\x27]*[:=])',
            s,
        )
    )


def permit(cfg, name):
    return not cfg.get("public.pause", False) and cfg.get("access." + name, False) is True


def clean(data):
    for key in (
        "access",
        "public",
        "media",
        "clipboard",
        "notify",
        "hub",
        "agents",
        "downloads",
        "weather",
        "stocks",
        "translate",
    ):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    profile = data["translate"].get("profile", {})
    if not isinstance(profile, dict) or not all(isinstance(v, str) for v in profile.values()):
        data["translate"]["profile"] = {}
    for field in ("priority", "ignored"):
        items = data["media"].get(field, [])
        data["media"][field] = (
            [x for x in items if isinstance(x, str) and x][:128] if isinstance(items, list) else []
        )
    for section, key in [("media", "kinds"), ("notify", "policies")]:
        if not isinstance(data[section].get(key), dict):
            data[section][key] = {}
    if not isinstance(data["media"].get("library", ""), str):
        data["media"]["library"] = ""
    if data["public"].get("performance") not in ("quality", "balanced", "battery", "minimal"):
        data["public"]["performance"] = "balanced"
    if data["public"].get("language") not in ("zh", "en"):
        data["public"]["language"] = "zh"
    for key in ("muted", "no_history", "fullscreen_muted"):
        values = data["notify"].get(key, [])
        data["notify"][key] = [x for x in values if isinstance(x, str)] if isinstance(values, list) else []
    times = data["notify"].get("durations", {})
    data["notify"]["durations"] = (
        {k: v for k, v in times.items() if v in (2, 4, 6, 10)} if isinstance(times, dict) else {}
    )
    data["media"]["kinds"] = {k: v for k, v in data["media"]["kinds"].items() if isinstance(v, str)}
    return data


NAV_EN = {
    "home": "Home",
    "msg": "Inbox",
    "stock": "Markets",
    "weather": "Weather",
    "net": "Network",
    "sys": "System",
    "devices": "Devices",
    "ctl": "Controls",
    "clip": "Clipboard",
    "trans": "Translate",
    "lyrics": "Lyrics",
    "agents": "Agents",
    "mail_accounts": "Mail",
    "music": "Music",
    "find": "Search",
    "today": "Today",
    "studio": "Studio",
    "health": "Health",
    "welcome": "Welcome",
    "modules": "Modules",
    "settings": "Settings",
}


def page_title(page, language):
    return NAV_EN.get(page.key, page.title) if language == "en" else page.title
