from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAGE = ROOT / "yayin" / "Webtoon-Translator"
ZIP_PATH = Path.home() / "Desktop" / "Webtoon Translator.zip"

COPY_FILES = [
    "Launch Webtoon Translator.bat",
    "LICENSE",
    "README.md",
    "README.txt",
    "OKUBENI.txt",
    "NASIL.txt",
]
COPY_DIRS = [
    "app",
    "assets",
    "fonts",
    "docs",
    "Webtoon PDF Downloader",
]
README_GLOB = "README_*.md"
KEEP_SITE = ("pip", "setuptools", "pkg_resources", "packaging", "wheel", "_distutils_hack")


def ignore_runtime(directory: str, names: list[str]) -> set[str]:
    skipped = set()
    current = Path(directory)
    if current.name == "site-packages":
        for name in names:
            stem = name.split("-")[0].replace(".dist-info", "").replace(".egg-info", "")
            if name in KEEP_SITE or stem in KEEP_SITE:
                continue
            if name == "distutils-precedence.pth":
                continue
            skipped.add(name)
    for name in names:
        if name in {"__pycache__", ".btrans_cache"}:
            skipped.add(name)
    return skipped


def copy_minimal_python(src: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest, ignore=ignore_runtime)


def main() -> None:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)

    for name in COPY_FILES:
        source = ROOT / name
        if source.exists():
            shutil.copy2(source, STAGE / name)
    for path in ROOT.glob(README_GLOB):
        shutil.copy2(path, STAGE / path.name)
    for name in COPY_DIRS:
        source = ROOT / name
        if source.exists():
            shutil.copytree(source, STAGE / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    motor_src = ROOT / "motor"
    motor_dest = STAGE / "motor"
    motor_dest.mkdir()
    shutil.copytree(motor_src / "ballontranslator", motor_dest / "ballontranslator", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("LICENSE", "ocr_repair.ps1"):
        source = motor_src / name
        if source.exists():
            shutil.copy2(source, motor_dest / name)
    copy_minimal_python(motor_src / "ballontrans_pylibs_win", motor_dest / "ballontrans_pylibs_win")
    (motor_dest / "data" / "models").mkdir(parents=True)
    (motor_dest / "config").mkdir(parents=True)

    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in STAGE.rglob("*"):
            if path.is_file():
                archive.write(path, path.relative_to(STAGE.parent))
    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"{ZIP_PATH} {size_mb:.1f} MB")


if __name__ == "__main__":
    main()
