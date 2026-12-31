from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
ENGINE_DIR = APP_DIR / "motor"
PYTHON = ENGINE_DIR / "ballontrans_pylibs_win" / "python.exe"
PYTHONW = ENGINE_DIR / "ballontrans_pylibs_win" / "pythonw.exe"
REQUIREMENTS = Path(__file__).resolve().parent / "requirements-runtime.txt"

DOWNLOADS = [
    (
        "https://huggingface.co/dreMaz/mit_models/resolve/main/comictextdetector.pt",
        ENGINE_DIR / "data" / "models" / "comictextdetector.pt",
        "1f90fa60aeeb1eb82e2ac1167a66bf139a8a61b8780acd351ead55268540cccb",
    ),
    (
        "https://huggingface.co/dreMaz/mit_models/resolve/main/comictextdetector.pt.onnx",
        ENGINE_DIR / "data" / "models" / "comictextdetector.pt.onnx",
        "1a86ace74961413cbd650002e7bb4dcec4980ffa21b2f19b86933372071d718f",
    ),
    (
        "https://huggingface.co/zyddnys/manga-image-translator/resolve/main/ocr_ar_48px.ckpt",
        ENGINE_DIR / "data" / "models" / "ocr_ar_48px.ckpt",
        "29daa46d080818bb4ab239a518a88338cbccff8f901bef8c9db191a7cb97671d",
    ),
    (
        "https://huggingface.co/dreMaz/AnimeMangaInpainting/resolve/main/lama_large_512px.ckpt",
        ENGINE_DIR / "data" / "models" / "lama_large_512px.ckpt",
        "11d30fbb3000fb2eceae318b75d9ced9229d99ae990a7f8b3ac35c8d31f2c935",
    ),
    (
        "https://huggingface.co/zyddnys/manga-image-translator/resolve/main/alphabet-all-v7.txt",
        ENGINE_DIR / "data" / "alphabet-all-v7.txt",
        "f5722368146aa0fbcc9f4726866e4efc3203318ebb66c811d8cbbe915576538a",
    ),
]


def say(text: str) -> None:
    print(text, flush=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_ready(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 1000


def packages_ready() -> bool:
    site = ENGINE_DIR / "ballontrans_pylibs_win" / "Lib" / "site-packages"
    return all((site / name).exists() for name in ("PyQt6", "cv2", "numpy", "PIL", "torch", "openai", "tiktoken"))


def models_ready() -> bool:
    return all(file_ready(path) for _url, path, _expected in DOWNLOADS)


def config_ready() -> bool:
    return (ENGINE_DIR / "config" / "config.json").is_file()


def engine_ready() -> bool:
    return (
        PYTHON.exists()
        and (ENGINE_DIR / "ballontranslator").is_dir()
        and packages_ready()
        and models_ready()
        and config_ready()
    )


def nvidia_available() -> bool:
    try:
        result = subprocess.run(
            ["nvidia-smi", "-L"],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and "GPU" in result.stdout


def run_pip(args: list[str]) -> None:
    command = [str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check", *args]
    say(" ".join(command[3:]))
    result = subprocess.run(command, cwd=str(APP_DIR))
    if result.returncode != 0:
        raise RuntimeError("Package install failed.")


def install_packages() -> None:
    say("Installing translation engine packages. The first start needs the internet.")
    run_pip(["-r", str(REQUIREMENTS)])
    if nvidia_available():
        say("NVIDIA GPU found. Installing the CUDA package.")
        index = "https://download.pytorch.org/whl/cu128"
    else:
        say("No NVIDIA GPU found. Installing the CPU package.")
        index = "https://download.pytorch.org/whl/cpu"
    run_pip(["torch==2.10.0", "torchvision==0.25.0", "--index-url", index])


def download_file(url: str, dest: Path, expected: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if file_ready(dest) and sha256_file(dest) == expected:
        say(f"Ready: {dest.name}")
        return
    temp = dest.with_suffix(dest.suffix + ".part")
    say(f"Downloading: {dest.name}")

    def report(block: int, block_size: int, total: int) -> None:
        if total <= 0:
            return
        done = min(total, block * block_size)
        percent = int(done * 100 / total)
        print(f"\r  {percent:3d}%  {done // (1024 * 1024)} / {total // (1024 * 1024)} MB", end="", flush=True)

    urllib.request.urlretrieve(url, temp, reporthook=report)
    print()
    if sha256_file(temp) != expected:
        temp.unlink(missing_ok=True)
        raise RuntimeError(f"File check failed: {dest.name}")
    temp.replace(dest)


def download_models() -> None:
    say("Downloading translation models.")
    for url, dest, expected in DOWNLOADS:
        download_file(url, dest, expected)


def write_default_config() -> None:
    if config_ready():
        return
    say("Preparing engine settings.")
    code = (
        "import os, sys\n"
        f"os.chdir(r'{ENGINE_DIR}')\n"
        f"sys.path.insert(0, r'{ENGINE_DIR}')\n"
        "from ballontranslator.utils import config as program_config\n"
        f"program_config.load_config(r'{ENGINE_DIR / 'config' / 'config.json'}')\n"
        "program_config.save_config()\n"
    )
    result = subprocess.run([str(PYTHON), "-c", code], cwd=str(ENGINE_DIR))
    if result.returncode != 0 or not config_ready():
        raise RuntimeError("Engine settings could not be created.")


def ensure_engine() -> None:
    if not PYTHON.exists():
        raise RuntimeError("Python was not found. The motor folder is incomplete.")
    if not packages_ready():
        install_packages()
    if not models_ready():
        download_models()
    if not config_ready():
        write_default_config()
    if not engine_ready():
        raise RuntimeError("The translation engine is not ready.")


def launch_app() -> None:
    starter = PYTHONW if PYTHONW.exists() else PYTHON
    subprocess.Popen([str(starter), str(APP_DIR / "app" / "main.py")], cwd=str(APP_DIR))


def main() -> int:
    check_only = "--check" in sys.argv
    try:
        if check_only:
            say("ready" if engine_ready() else "missing")
            return 0 if engine_ready() else 2
        if not engine_ready():
            ensure_engine()
            say("Setup finished. Opening the app.")
        launch_app()
        return 0
    except Exception as exc:
        say(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
