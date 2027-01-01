"""Text translation profiles. A credential is never reused across services or endpoints."""

from __future__ import annotations
import re
from urllib.parse import urlsplit
from ..core.secret import protect, unprotect

LANGUAGES = {
    "zh-Hans": "简体中文",
    "zh-Hant": "繁體中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "fr": "Français",
    "de": "Deutsch",
    "es": "Español",
}
PROVIDERS = {
    "legacy": "原有配置 · DeepSeek",
    "compat": "兼容接口",
    "ollama": "Ollama · 本机",
    "deepl": "DeepL API Free",
    "gemini": "Gemini",
}


def validate(provider, base, model):
    base = base.strip().rstrip("/")
    if provider not in PROVIDERS:
        raise ValueError("未知服务")
    if provider == "ollama":
        base = "http://127.0.0.1:11434/v1"
    if provider in ("compat", "ollama"):
        url = urlsplit(base)
        if not url.hostname or url.username or url.password or url.query or url.fragment or "\\" in base:
            raise ValueError("服务地址无效")
        if url.scheme != "https" and not (
            url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
        ):
            raise ValueError("外部服务必须使用 HTTPS")
    if provider in ("compat", "ollama", "gemini") and not re.fullmatch(r"[a-zA-Z0-9._:/-]{1,128}", model):
        raise ValueError("请填写服务商提供的模型名")
    return base if provider in ("compat", "ollama") else ""


def profile(previous, provider, base, model, secret, language):
    base = validate(provider, base, model)
    if language not in LANGUAGES:
        raise ValueError("目标语言无效")
    result = dict(provider=provider, base=base, model=model, target=language)
    if provider not in ("legacy", "ollama"):
        if secret:
            result["key_enc"] = protect(secret)
        elif previous.get("provider") == provider and previous.get("base") == base:
            result["key_enc"] = previous.get("key_enc", "")
        if not result.get("key_enc"):
            raise ValueError("首次使用或更换服务时需填写新密钥")
    return result


def prompt(lang):
    return (
        "Translate the user text into "
        + LANGUAGES[lang]
        + ". Detect the source language. Preserve line breaks. Output only the translation."
    )


def translate(client, settings, text):
    provider = settings["provider"]
    model = settings["model"]
    target = settings["target"]
    base = validate(provider, settings["base"], model)
    key = "" if provider == "ollama" else unprotect(settings["key_enc"])
    if not key and provider != "ollama":
        raise ValueError("请先配置翻译服务")
    if provider == "deepl":
        res = client.post(
            "https://api-free.deepl.com/v2/translate",
            headers={"Authorization": "DeepL-Auth-Key " + key},
            json={"text": [text], "target_lang": target.upper()},
            follow_redirects=False,
        )
        res.raise_for_status()
        return res.json()["translations"][0]["text"]
    if provider == "gemini":
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", model):
            raise ValueError("模型名无效")
        res = client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key},
            follow_redirects=False,
            json={
                "system_instruction": {"parts": [{"text": prompt(target)}]},
                "contents": [{"parts": [{"text": text}]}],
            },
        )
        res.raise_for_status()
        return res.json()["candidates"][0]["content"]["parts"][0]["text"]
    if provider not in ("ollama", "compat"):
        raise ValueError("未知服务")
    res = client.post(
        base + "/chat/completions",
        headers={"Authorization": "Bearer " + key} if key else {},
        json=dict(
            model=model,
            stream=False,
            messages=[dict(role="system", content=prompt(target)), dict(role="user", content=text)],
        ),
        follow_redirects=False,
    )
    res.raise_for_status()
    return res.json()["choices"][0]["message"]["content"]
