from __future__ import annotations

import json
from pathlib import Path

import requests

from i18n import t

LANG_CODES = {
    "Auto": "auto",
    "English": "en",
    "한국어": "ko",
    "日本語": "ja",
    "简体中文": "zh-CN",
    "繁體中文": "zh-TW",
    "Türk dili": "tr",
    "Español": "es",
    "Français": "fr",
    "Deutsch": "de",
    "русский язык": "ru",
}


def _code(name: str) -> str:
    return LANG_CODES.get(name, "auto")


def translate_google(text: str, source: str, target: str) -> str:
    headers = {"User-Agent": "Mozilla/5.0"}
    attempts = [
        (
            "https://translate.googleapis.com/translate_a/single",
            {"client": "gtx", "sl": _code(source), "tl": _code(target), "dt": "t", "q": text},
        ),
        (
            "https://clients5.google.com/translate_a/t",
            {"client": "dict-chrome-ex", "sl": _code(source), "tl": _code(target), "q": text},
        ),
    ]
    for url, params in attempts:
        try:
            response = requests.get(url, params=params, headers=headers, timeout=20)
            if response.status_code != 200:
                continue
            data = response.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                parts = [part[0] for part in data[0] if part and part[0]]
                joined = "".join(parts).strip()
                if joined:
                    return joined
            if isinstance(data, list) and data and isinstance(data[0], str):
                return data[0].strip()
        except (requests.RequestException, json.JSONDecodeError, TypeError, IndexError):
            continue
    return ""


def translate_yandex(text: str, source: str, target: str, api_key: str = "") -> str:
    if api_key:
        try:
            response = requests.post(
                "https://translate.api.cloud.yandex.net/translate/v2/translate",
                headers={"Authorization": f"Api-Key {api_key}"},
                json={
                    "sourceLanguageCode": _code(source).split("-")[0],
                    "targetLanguageCode": _code(target).split("-")[0],
                    "texts": [text],
                },
                timeout=20,
            )
            if response.status_code == 200:
                items = response.json().get("translations") or []
                if items and items[0].get("text"):
                    return items[0]["text"].strip()
        except (requests.RequestException, json.JSONDecodeError, KeyError, IndexError):
            pass
    try:
        response = requests.get(
            "https://browser.translate.yandex.net/api/v1/tr.json/translate",
            params={
                "srv": "browser_video_translation",
                "lang": f"{_code(source).split('-')[0]}-{_code(target).split('-')[0]}",
                "text": text,
                "format": "plain",
            },
            timeout=20,
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200 and data.get("text"):
                return str(data["text"][0]).strip()
    except (requests.RequestException, json.JSONDecodeError, KeyError, IndexError):
        return ""
    return ""


def translate_llm(text: str, source: str, target: str, api_key: str, model: str, base_url: str) -> str:
    if not api_key:
        return ""
    prompt = (
        f"Translate this comic speech-bubble text from {source} to {target}. "
        "Return only the translation, with no quotes or explanation.\n\n"
        f"{text}"
    )
    try:
        response = requests.post(
            base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0.2,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        if response.status_code != 200:
            return ""
        content = response.json()["choices"][0]["message"]["content"]
        return str(content).strip().strip('"')
    except (requests.RequestException, json.JSONDecodeError, KeyError, IndexError, TypeError):
        return ""


def translate_text(text: str, settings: dict) -> tuple[str, str]:
    source = settings["source_lang"]
    target = settings["target_lang"]
    order = [settings.get("translator") or "google"]
    for name in ("yandex", "google", "gemini", "chatgpt"):
        if name not in order:
            order.append(name)
    for name in order:
        if name == "google":
            result = translate_google(text, source, target)
        elif name == "yandex":
            result = translate_yandex(text, source, target, settings.get("yandex_api_key") or "")
        elif name == "gemini":
            result = translate_llm(
                text,
                source,
                target,
                settings.get("gemini_api_key") or "",
                settings.get("gemini_model") or "gemini-flash-latest",
                "https://generativelanguage.googleapis.com/v1beta/openai/",
            )
        elif name == "chatgpt":
            result = translate_llm(
                text,
                source,
                target,
                settings.get("openai_api_key") or "",
                settings.get("openai_model") or "gpt-4.1-mini",
                "https://api.openai.com/v1",
            )
        else:
            result = ""
        if result:
            return result, name
    return "", ""


def fill_empty_translations(project_dir: Path, settings: dict, log) -> int:
    filled = 0
    used = set()
    for json_path in project_dir.glob("imgtrans_*.json"):
        data = json.loads(json_path.read_text(encoding="utf-8"))
        changed = False
        for blocks in data.get("pages", {}).values():
            for block in blocks:
                source = " ".join(block.get("text") or []).strip()
                translation = (block.get("translation") or "").strip()
                if not source or translation:
                    continue
                result, engine = translate_text(source, settings)
                if result:
                    block["translation"] = result
                    filled += 1
                    changed = True
                    used.add(engine)
        if changed:
            json_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    if filled:
        log(t("retranslated", count=filled, engines=", ".join(sorted(used))))
    return filled
