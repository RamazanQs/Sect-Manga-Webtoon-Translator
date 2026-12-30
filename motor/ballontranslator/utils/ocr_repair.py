import json
import re
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from ballontranslator.utils.config import pcfg
from ballontranslator.utils.textblock import TextBlock


def repair_english_ocr(img: np.ndarray, blocks: list[TextBlock]) -> list[TextBlock]:
    source = str(getattr(pcfg.module, "translate_source", "") or "")
    if source.lower() not in {"english", "en", "ingilizce"}:
        return blocks
    script = Path(__file__).resolve().parents[2] / "ocr_repair.ps1"
    if not script.exists() or img is None or not blocks:
        return blocks

    work = Path(tempfile.mkdtemp(prefix="webtoon-ocr-"))
    manifest = []
    try:
        for index, block in enumerate(blocks):
            crop_path = work / f"{index:03d}.png"
            if _save_crop(img, block, crop_path):
                manifest.append({"id": index, "mit": block.get_text(), "crop": str(crop_path)})
            else:
                manifest.append({"id": index, "mit": block.get_text(), "crop": ""})
        manifest_path = work / "manifest.json"
        result_path = work / "result.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-WindowStyle",
                "Hidden",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                str(manifest_path),
                str(result_path),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if completed.returncode != 0 or not result_path.exists():
            return blocks
        raw = result_path.read_text(encoding="utf-8-sig")
        data = json.loads(raw)
        if isinstance(data, dict):
            data = [data]
        by_id = {int(item["id"]): str(item.get("text") or "").strip() for item in data}
        kept = []
        for index, block in enumerate(blocks):
            text = by_id.get(index, block.get_text()).strip()
            if text:
                block.text = text
            if not re.search(r"[A-Za-z]", block.get_text()):
                continue
            kept.append(block)
        return kept
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return blocks
    finally:
        for path in work.glob("*"):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            work.rmdir()
        except OSError:
            pass


def _save_crop(img: np.ndarray, block: TextBlock, path: Path) -> bool:
    x1, y1, x2, y2 = [int(v) for v in block.xyxy]
    h, w = img.shape[:2]
    pad = 8
    x1 = max(0, x1 - pad)
    y1 = max(0, y1 - pad)
    x2 = min(w, x2 + pad)
    y2 = min(h, y2 + pad)
    if x2 - x1 < 8 or y2 - y1 < 8:
        return False
    crop = img[y1:y2, x1:x2]
    if crop.ndim == 3:
        crop = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
    crop = cv2.copyMakeBorder(crop, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    crop = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    return bool(cv2.imwrite(str(path), crop))
