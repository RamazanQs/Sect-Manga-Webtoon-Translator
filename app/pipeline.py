from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from export import empty_translations, result_images, write_pdf, write_reader
from pdf_extract import copy_images, extract_pdf, list_images
from fonts import install_bundled_fonts
from i18n import t
from settings import ENGINE_DIR, USER_DIR
from translate_fallback import fill_empty_translations

LANGUAGES = [
    ("İngilizce", "English"),
    ("Korece", "한국어"),
    ("Japonca", "日本語"),
    ("Çince", "简体中文"),
    ("Geleneksel Çince", "繁體中文"),
    ("Türkçe", "Türk dili"),
    ("İspanyolca", "Español"),
    ("Fransızca", "Français"),
    ("Almanca", "Deutsch"),
    ("Rusça", "русский язык"),
]


def engine_python() -> Path:
    return ENGINE_DIR / "ballontrans_pylibs_win" / "python.exe"


_CUDA_OK: bool | None = None


def cuda_available() -> bool:
    global _CUDA_OK
    if _CUDA_OK is not None:
        return _CUDA_OK
    python = engine_python()
    if not python.exists():
        _CUDA_OK = False
        return False
    try:
        result = subprocess.run(
            [str(python), "-c", "import torch; print(int(torch.cuda.is_available()))"],
            capture_output=True,
            text=True,
            timeout=40,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _CUDA_OK = result.stdout.strip().endswith("1")
    except (OSError, subprocess.SubprocessError):
        _CUDA_OK = False
    return _CUDA_OK


def engine_ready() -> bool:
    return (
        engine_python().exists()
        and (ENGINE_DIR / "ballontranslator").is_dir()
        and (ENGINE_DIR / "config" / "config.json").exists()
        and (ENGINE_DIR / "data" / "models" / "comictextdetector.pt").exists()
        and (ENGINE_DIR / "data" / "models" / "ocr_ar_48px.ckpt").exists()
        and (ENGINE_DIR / "data" / "models" / "lama_large_512px.ckpt").exists()
    )


def parse_glossary(path: Path) -> list[dict]:
    if not path or not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    entries = []
    if path.suffix.lower() == ".json":
        raw = json.loads(text)
        if isinstance(raw, list):
            for item in raw:
                src = str(item.get("src") or item.get("source") or "").strip()
                dst = str(item.get("dst") or item.get("translation") or "").strip()
                if src and dst:
                    entries.append({"src": src, "dst": dst})
        return entries
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "->" in line:
            src, dst = line.split("->", 1)
        elif "\t" in line:
            parts = line.split("\t")
            src, dst = parts[0], parts[1]
        else:
            continue
        src, dst = src.strip(), dst.split("#", 1)[0].strip()
        if src and dst:
            entries.append({"src": src, "dst": dst})
    return entries


def write_bt_config(settings: dict, config_path: Path, glossary_json: Path | None, render_only: bool = False) -> None:
    if not engine_ready():
        raise RuntimeError(t("engine_incomplete"))
    install_bundled_fonts(ENGINE_DIR)
    source = json.loads((ENGINE_DIR / "config" / "config.json").read_text(encoding="utf-8"))
    module = source["module"]
    module["translate_source"] = settings["source_lang"]
    module["translate_target"] = settings["target_lang"]
    module["enable_detect"] = not render_only
    module["enable_ocr"] = not render_only
    module["enable_translate"] = not render_only
    module["enable_inpaint"] = not render_only
    device = "cuda" if settings.get("use_gpu", True) and cuda_available() else "cpu"
    for group in ("textdetector_params", "ocr_params", "inpainter_params"):
        for params in module.get(group, {}).values():
            if isinstance(params, dict) and "device" in params:
                params["device"] = device

    translator = settings["translator"]
    if translator == "google":
        module["translator"] = "google"
    elif translator == "yandex":
        module["translator"] = "Yandex-FOSWLY"
        params = module["translator_params"].setdefault("Yandex-FOSWLY", {})
        if settings.get("yandex_api_key"):
            params["service"] = "YandexCloud"
            params["yandex_cloud_api_key"] = settings["yandex_api_key"]
        else:
            params["service"] = "YandexBrowser"
    elif translator in {"chatgpt", "gemini"}:
        module["translator"] = "LLMTranslator"
        profile_id = "openai" if translator == "chatgpt" else "google"
        module["translator_llm_id"] = profile_id
        module["llm_translate_context"] = "history" if settings.get("llm_context", True) else "page"
        key = settings["openai_api_key"] if translator == "chatgpt" else settings["gemini_api_key"]
        model = settings["openai_model"] if translator == "chatgpt" else settings["gemini_model"]
        for profile in module.get("llm_profiles", []):
            if profile.get("id") == profile_id:
                profile["api_key"] = key
                if model:
                    profile["model"] = model
        if glossary_json:
            module["llm_glossary_path"] = str(glossary_json)
            module["llm_glossary_mode"] = "matching"

    source["check_update_on_startup"] = False
    source["open_recent_on_startup"] = False
    font = source.setdefault("global_fontformat", {})
    font["font_family"] = settings.get("font_family") or "Comic Neue"
    font["frgb"] = [0, 0, 0]
    font["srgb"] = [0, 0, 0]
    source["let_family_flag"] = 1
    source["let_fntcolor_flag"] = 1

    glossary = parse_glossary(Path(settings["glossary_path"])) if settings.get("glossary_path") else []
    source["mt_sublist"] = [
        {"keyword": item["src"], "sub": item["dst"], "use_reg": False, "case_sens": False}
        for item in glossary
    ]
    config_path.write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")


def prepare_project(inputs: list[Path], work_dir: Path, log, pages: list[Path] | None = None) -> Path:
    if work_dir.exists():
        shutil.rmtree(work_dir)
    project = work_dir / "proje"
    project.mkdir(parents=True)
    if pages:
        log(t("images_prepare"))
        copied = copy_images(pages, project, keep_order=True)
    elif len(inputs) == 1 and inputs[0].suffix.lower() == ".pdf":
        log(t("pdf_extract"))
        copied = extract_pdf(inputs[0], project)
    elif inputs and all(path.suffix.lower() == ".pdf" for path in inputs):
        log(t("pdf_extract"))
        copied = []
        staging = work_dir / "pdf_sayfalar"
        for pdf in inputs:
            part = staging / pdf.stem
            extracted = extract_pdf(pdf, part)
            copied.extend(extracted)
        copied = copy_images(copied, project, keep_order=True)
    elif len(inputs) == 1 and inputs[0].is_dir():
        log(t("folder_prepare"))
        copied = copy_images(list_images(inputs[0]), project)
    else:
        log(t("images_prepare"))
        copied = copy_images(inputs, project)
    if not copied:
        raise RuntimeError(t("no_translate_pages"))
    log(t("pages_ready", count=len(copied)))
    return project


PROMPT = "finished translating all dirs"


class EngineSession:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.process: subprocess.Popen | None = None
        self.config_text = ""
        self.lines: queue.Queue[str] = queue.Queue()
        self.prompts = 0
        self.reader: threading.Thread | None = None

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, config_path: Path) -> None:
        python = engine_python()
        if not engine_ready():
            raise RuntimeError(t("engine_incomplete"))
        env = os.environ.copy()
        pylibs = str(ENGINE_DIR / "ballontrans_pylibs_win")
        env["PATH"] = pylibs + os.pathsep + str(ENGINE_DIR / "ballontrans_pylibs_win" / "Scripts") + os.pathsep + env.get("PATH", "")
        env["PYTHONUTF8"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["BALLOONTRANS_APP_ROOT"] = str(ENGINE_DIR)
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0
        self.lines = queue.Queue()
        self.prompts = 0
        self.process = subprocess.Popen(
            [
                str(python),
                "-m",
                "ballontranslator",
                "--headless",
                "--config",
                str(config_path),
            ],
            cwd=str(ENGINE_DIR),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.config_text = config_path.read_text(encoding="utf-8")
        self.reader = threading.Thread(target=self._pump, daemon=True)
        self.reader.start()
        self._wait_for_prompt(0, timeout=180)

    def _pump(self) -> None:
        process = self.process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            text = line.strip()
            if not text:
                continue
            self.lines.put(text)
            if PROMPT in text:
                self.prompts += 1

    def _drain(self, log, progress, page_total: int) -> None:
        while True:
            try:
                text = self.lines.get_nowait()
            except queue.Empty:
                return
            match = re.search(r"(Text Detection|OCR|Translation|Inpaint).*?(\d+)/(\d+)", text)
            if match:
                stage, current, total = match.group(1), int(match.group(2)), int(match.group(3))
                progress(stage, current, total or page_total)
            if PROMPT not in text and any(token in text for token in ("ERROR", "Error", "Traceback", "translating")):
                log(text)

    def _wait_for_prompt(self, previous: int, timeout: float | None, log=None, progress=None, page_total: int = 0) -> None:
        started = time.time()
        while self.prompts <= previous:
            if not self.alive():
                raise RuntimeError(t("engine_failed"))
            if log is not None and progress is not None:
                self._drain(log, progress, page_total)
            if timeout is not None and time.time() - started > timeout:
                raise RuntimeError(t("engine_timeout"))
            time.sleep(0.2)
        if log is not None and progress is not None:
            self._drain(log, progress, page_total)

    def ensure(self, config_path: Path) -> None:
        config_text = config_path.read_text(encoding="utf-8")
        if self.alive() and config_text == self.config_text:
            return
        self.stop_unlocked()
        self.start(config_path)

    def run(self, project: Path, config_path: Path, log, progress) -> None:
        with self.lock:
            self.ensure(config_path)
            if self.process is None or self.process.stdin is None:
                raise RuntimeError(t("engine_start_error"))
            previous = self.prompts
            page_total = len(list_images(project))
            self._drain(log, progress, page_total)
            log(t("placing"))
            self.process.stdin.write(str(project) + "\n")
            self.process.stdin.flush()
            self._wait_for_prompt(previous, None, log, progress, page_total)
            if not result_images(project):
                raise RuntimeError(t("no_result"))

    def stop_unlocked(self) -> None:
        process = self.process
        self.process = None
        self.config_text = ""
        if process is None:
            return
        if process.poll() is None and process.stdin:
            try:
                process.stdin.write("exit\n")
                process.stdin.flush()
                process.wait(timeout=8)
            except Exception:
                process.kill()
                try:
                    process.wait(timeout=5)
                except Exception:
                    pass
        elif process.poll() is None:
            process.kill()

    def stop(self) -> None:
        process = self.process
        if process is not None and process.poll() is None:
            process.kill()
            try:
                process.wait(timeout=5)
            except Exception:
                pass
        with self.lock:
            self.process = None
            self.config_text = ""


ENGINE = EngineSession()


def start_engine(settings: dict) -> None:
    if not engine_ready():
        return
    config_path = USER_DIR / "motor_config.json"
    USER_DIR.mkdir(parents=True, exist_ok=True)
    write_bt_config(settings, config_path, None)
    with ENGINE.lock:
        ENGINE.ensure(config_path)


def stop_engine() -> None:
    ENGINE.stop()


def run_ballonstranslator(settings: dict, project: Path, config_path: Path, log, progress) -> None:
    if not engine_ready():
        raise RuntimeError(t("engine_incomplete"))
    ENGINE.run(project, config_path, log, progress)


def export_outputs(settings: dict, chapter_dir: Path, project: Path, title: str, log) -> dict:
    outputs = {}
    if settings.get("make_html", True):
        html_path = chapter_dir / "oku.html"
        write_reader(project, html_path, title)
        outputs["html"] = html_path
        log(t("reader_page", path=html_path))
    if settings.get("make_pdf", True):
        pdf_path = chapter_dir / f"{title}.pdf"
        write_pdf(project, pdf_path)
        outputs["pdf"] = pdf_path
        log(t("pdf_saved", path=pdf_path))
    missing = empty_translations(project)
    if missing:
        log(t("empty_bubbles", count=len(missing)))
        for page, source in missing[:8]:
            log(t("empty_line", page=page, source=source))
    return outputs


def safe_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]', " ", name).strip()
    return cleaned or time.strftime("bolum-%Y%m%d-%H%M")
