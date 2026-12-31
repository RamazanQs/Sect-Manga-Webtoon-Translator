import atexit
import json
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import cv2
import numpy as np

from ballontranslator.utils.config import pcfg
from ballontranslator.utils.textblock import TextBlock


class _RepairServer:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.process: subprocess.Popen | None = None

    def _start(self) -> None:
        script = Path(__file__).resolve().parents[2] / "ocr_repair.ps1"
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0
        self.process = subprocess.Popen(
            [
                "powershell",
                "-NoProfile",
                "-WindowStyle",
                "Hidden",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        ready = self.process.stdout.readline().strip() if self.process.stdout else ""
        if ready != "ready" or self.process.poll() is not None:
            self.close()
            raise OSError("OCR repair server did not start")

    def close(self) -> None:
        process = self.process
        self.process = None
        if process is None:
            return
        try:
            if process.poll() is None and process.stdin:
                process.stdin.write("exit\n")
                process.stdin.flush()
                process.wait(timeout=3)
        except Exception:
            process.kill()

    def repair(self, manifest: list[dict]) -> list[dict]:
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                self._start()
            assert self.process and self.process.stdin and self.process.stdout
            self.process.stdin.write(json.dumps(manifest, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
            if not line:
                self.close()
                raise OSError("OCR repair server closed")
            line = "".join(ch if ord(ch) >= 32 else " " for ch in line)
            data = json.loads(line)
            if isinstance(data, dict):
                return [data]
            return data


_SERVER = _RepairServer()
atexit.register(_SERVER.close)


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
        try:
            data = _SERVER.repair(manifest)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            data = []
        if isinstance(data, dict):
            data = [data]
        by_id = {int(item["id"]): str(item.get("text") or "").strip() for item in data if isinstance(item, dict) and "id" in item}
        kept = []
        for index, block in enumerate(blocks):
            text = by_id.get(index, block.get_text()).strip()
            if text:
                block.text = text
            kept.append(block)
        kept = _reread_neighbors(img, kept, work)
        kept = merge_stacked_blocks(kept)
        for block in kept:
            block.text = _normalize_ocr(_strip_ocr_junk(block.get_text()))
            if (
                _unreadable(block.get_text())
                or _garbled(block.get_text())
                or _edge_noise(block, img.shape[0])
                or "THESWOF" in (block.get_text() or "").upper()
                or "ORIGINAL STORY" in (block.get_text() or "").upper()
                or "ILLUSTRATION" in (block.get_text() or "").upper()
            ):
                block.text = ""
                block.translation = ""
            else:
                _fix_light_text_color(img, block)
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


def ocr_crop(crop: np.ndarray) -> str:
    if crop is None or crop.size == 0:
        return ""
    work = Path(tempfile.mkdtemp(prefix="webtoon-ocr-"))
    path = work / "crop.png"
    try:
        if not _write_crop(crop, path):
            return ""
        data = _SERVER.repair([{"id": 0, "mit": "", "crop": str(path)}])
        if isinstance(data, dict):
            data = [data]
        return str(data[0].get("text") or "").strip() if data else ""
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError, IndexError):
        return ""
    finally:
        for item in work.glob("*"):
            try:
                item.unlink()
            except OSError:
                pass
        try:
            work.rmdir()
        except OSError:
            pass


def merge_stacked_blocks(blocks: list[TextBlock]) -> list[TextBlock]:
    merged_any = True
    while merged_any and len(blocks) > 1:
        merged_any = False
        blocks.sort(key=lambda blk: (int(blk.xyxy[1]), int(blk.xyxy[0])))
        for index, current in enumerate(blocks):
            for other in blocks[index + 1:]:
                if not _stacked_match(current, other):
                    continue
                current.lines.extend(other.lines)
                current.text = _join_text(current.get_text(), other.get_text())
                current.xyxy = [
                    min(int(current.xyxy[0]), int(other.xyxy[0])),
                    min(int(current.xyxy[1]), int(other.xyxy[1])),
                    max(int(current.xyxy[2]), int(other.xyxy[2])),
                    max(int(current.xyxy[3]), int(other.xyxy[3])),
                ]
                blocks = [blk for blk in blocks if blk is not other]
                merged_any = True
                break
            if merged_any:
                break
    return blocks


def _reread_neighbors(img: np.ndarray, blocks: list[TextBlock], work: Path) -> list[TextBlock]:
    h, w = img.shape[:2]
    manifest = []
    crops = {}
    for index, block in enumerate(blocks):
        x1, y1, x2, y2 = [int(v) for v in block.xyxy]
        if y2 >= h - 8:
            continue
        line_h = max(16, (y2 - y1) // max(1, len(block.lines) or 1))
        ny1 = max(0, y1 - line_h - 8)
        ny2 = min(h, y2 + line_h + 8)
        if y1 <= 36:
            ny1 = 0
            ny2 = y2
        if y2 >= h - 36:
            ny2 = h
            ny1 = y1
        if ny1 == y1 and ny2 == y2:
            continue
        crop = img[ny1:ny2, max(0, x1 - 12):min(w, x2 + 12)]
        path = work / f"near-{index:03d}.png"
        if _write_crop(crop, path):
            manifest.append({"id": index, "mit": "", "crop": str(path)})
            crops[index] = (ny1, ny2, max(0, x1 - 12), min(w, x2 + 12))
    if not manifest:
        return blocks
    try:
        data = _SERVER.repair(manifest)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return blocks
    if isinstance(data, dict):
        data = [data]
    by_id = {int(item["id"]): str(item.get("text") or "").strip() for item in data}
    for index, block in enumerate(blocks):
        text = by_id.get(index, "")
        if not text or not _extends_text(block.get_text(), text):
            continue
        block.text = text
        ny1, ny2, nx1, nx2 = crops[index]
        block.xyxy = [
            min(int(block.xyxy[0]), nx1),
            min(int(block.xyxy[1]), ny1),
            max(int(block.xyxy[2]), nx2),
            max(int(block.xyxy[3]), ny2),
        ]
    return blocks


def _extends_text(old: str, new: str) -> bool:
    old_words = re.findall(r"[A-Z0-9]+", old.upper().replace("'", ""))
    new_words = re.findall(r"[A-Z0-9]+", new.upper().replace("'", ""))
    if "\ufffd" in (new or "") or len(new_words) < len(old_words) + 1 or _unreadable(new):
        return False
    if not old_words:
        return True
    if not all(word in new_words for word in old_words):
        return False
    added = [word for word in new_words if word not in old_words]
    return bool(added) and all(len(word) <= 2 or re.search(r"[AEIOUY]", word) for word in added)


def _strip_ocr_junk(text: str) -> str:
    words = (text or "").split()
    while words:
        token = re.sub(r"[^A-Za-z]", "", words[-1])
        if token and len(token) <= 3 and not re.search(r"[AEIOUYaeiouy]", token) and token.upper() not in {"HMM", "SHH", "PSST"}:
            words.pop()
            continue
        if token.upper() == "I" and len(words) >= 2 and words[0][:1].isupper():
            previous = re.sub(r"[^A-Za-z]", "", words[-2]).upper()
            if previous not in {"EPISODE", "CHAPTER", "PART", "VOLUME", "BOOK"}:
                words.pop()
                continue
            break
        break
    return " ".join(words).strip()


def _normalize_ocr(text: str) -> str:
    value = (text or "").replace("\ufffd", " ")
    value = re.sub(r"(?i)\b10\b", "TO", value)
    value = re.sub(r"\b1\b(?=\s+[A-Z])", "I", value)
    value = re.sub(r"(?i)\bMT\b(?=\s+BODY)", "MY", value)
    value = re.sub(r"(?i)(?<=\S)\s+UPSET\s*$", "", value)
    value = re.sub(r"\buS\b", "US", value)
    value = re.sub(r"(?i)\bFA2RE12A\b", "FARREIRA", value)
    value = re.sub(r"(?i)\bFA\dRE\d+A\b", "FARREIRA", value)
    value = re.sub(r"\s+J$", "", value)
    compact = re.sub(r"[^A-Za-z]", "", value).upper()
    replacements = {
        "TOMODDOW": "TOMORROW",
        "TDDAYAADKS": "TODAY MARKS",
        "THESWOF": "THE SWORD",
        "TIREMBLE": "TREMBLE",
    }
    if compact in replacements:
        return replacements[compact]
    return re.sub(r"\s+", " ", value).strip()


def ensure_readable_colors(img: np.ndarray, blocks: list[TextBlock], apply_stroke: bool = False) -> None:
    if img is None:
        return
    for block in blocks:
        if (block.translation or block.get_text() or "").strip():
            _fix_light_text_color(img, block, apply_stroke=apply_stroke)


def _fix_light_text_color(img: np.ndarray, block: TextBlock, apply_stroke: bool = False) -> None:
    x1, y1, x2, y2 = [int(v) for v in block.xyxy]
    crop = img[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
    if crop.size == 0:
        return
    gray = crop.mean(axis=2) if crop.ndim == 3 else crop
    background = float(np.median(gray))
    fg = np.array(block.get_font_colors()[0] if hasattr(block, "get_font_colors") else [0, 0, 0], dtype=np.float32)
    fg_mean = float(np.mean(fg))
    letters = "".join(ch for ch in (block.get_text() or "") if ch.isalpha()).upper()
    sfx_like = letters in {"YELL", "UPSET", "EAGER", "TREMBLE", "TIREMBLE", "SHAKE", "ANXIOUS"}
    if background >= 150 and (sfx_like or fg_mean >= 165):
        block.set_font_colors([28, 28, 28])
        if apply_stroke:
            _add_dark_stroke(block)
        return
    if background >= 220 and fg_mean >= 165:
        dark = [max(0, min(70, int(channel * 0.28))) for channel in fg[:3]]
        if sum(dark) < 40:
            dark = [32, 32, 32]
        block.set_font_colors(dark)
        return
    if background >= 200:
        return
    bright = crop[gray > max(175.0, background + 35.0)]
    if bright.shape[0] < 12 and fg_mean < 185:
        return
    color = np.median(bright, axis=0) if bright.shape[0] >= 12 else fg
    if float(np.mean(color)) < 185 or float(np.mean(color)) - background < 28:
        if fg_mean < 185:
            return
    block.set_font_colors([255, 255, 255])
    if apply_stroke and background >= 70:
        _add_dark_stroke(block)


def _add_dark_stroke(block: TextBlock) -> None:
    try:
        from ballontranslator.utils.text_effects import SolidPaint, with_primary_stroke
        block.fontformat.text_effects = with_primary_stroke(
            block.fontformat.text_effects,
            width=0.18,
            paint=SolidPaint((24, 24, 24)),
            enabled=True,
        )
    except Exception:
        block.fontformat.stroke_width = 0.18


def _edge_noise(block: TextBlock, height: int) -> bool:
    text = re.sub(r"[^A-Za-z]", "", block.get_text() or "")
    y1, y2 = int(block.xyxy[1]), int(block.xyxy[3])
    near_edge = y1 <= 24 or y2 >= height - 24
    return near_edge and (len(text) <= 2 or text.upper() in {"RD", "THESWOF"})


def _garbled(text: str) -> bool:
    words = re.findall(r"[A-Za-z]+", text or "")
    if len(words) < 2:
        return False
    odd = 0
    for word in words:
        if len(word) >= 3 and not (word.isupper() or word.islower() or word.istitle()):
            odd += 1
        elif len(word) >= 4 and not re.search(r"[AEIOUYaeiouy]", word):
            odd += 1
    return odd >= 2


def _unreadable(text: str) -> bool:
    words = re.findall(r"[A-Za-z]+", text or "")
    if not words:
        return bool((text or "").strip()) and not re.search(r"\d", text or "")
    compact = "".join(words).upper()
    if compact in {"FFFOPTP", "TOMODDOW", "THESWOF", "TDDAYAADKS", "AADKS"}:
        return True
    if len(compact) >= 5 and not re.search(r"[AEIOUY]", compact):
        return True
    bad = 0
    for word in words:
        if len(word) >= 5 and not re.search(r"[AEIOUYaeiouy]", word):
            bad += 1
    return bad == len(words) and len(compact) >= 6


def _stacked_match(first: TextBlock, second: TextBlock) -> bool:
    ax1, ay1, ax2, ay2 = [int(v) for v in first.xyxy]
    bx1, by1, bx2, by2 = [int(v) for v in second.xyxy]
    overlap = min(ax2, bx2) - max(ax1, bx1)
    shorter = max(1, min(ax2 - ax1, bx2 - bx1))
    if overlap / shorter < 0.55:
        return False
    gap = 0
    if ay2 < by1:
        gap = by1 - ay2
    elif by2 < ay1:
        gap = ay1 - by2
    line_h = max(12, min(ay2 - ay1, by2 - by1))
    if gap > max(22, int(line_h * 0.9)):
        return False
    short_center = (ax1 + ax2) / 2 if (ax2 - ax1) <= (bx2 - bx1) else (bx1 + bx2) / 2
    wide_center = (bx1 + bx2) / 2 if (ax2 - ax1) <= (bx2 - bx1) else (ax1 + ax2) / 2
    wide = max(ax2 - ax1, bx2 - bx1)
    return abs(short_center - wide_center) <= max(24, wide * 0.28)


def _join_text(first: str, second: str) -> str:
    first = (first or "").strip()
    second = (second or "").strip()
    if not first:
        return second
    if not second:
        return first
    if second.upper() in first.upper():
        return first
    if first.upper() in second.upper():
        return second
    return f"{first} {second}"


def _save_crop(img: np.ndarray, block: TextBlock, path: Path) -> bool:
    x1, y1, x2, y2 = [int(v) for v in block.xyxy]
    h, w = img.shape[:2]
    pad = 10
    x1 = max(0, x1 - pad)
    y1 = max(0, y1 - pad)
    x2 = min(w, x2 + pad)
    y2 = min(h, y2 + pad)
    if y1 <= 20:
        y1 = 0
    if y2 >= h - 20:
        y2 = h
    if x2 - x1 < 8 or y2 - y1 < 8:
        return False
    return _write_crop(img[y1:y2, x1:x2], path)


def _write_crop(crop: np.ndarray, path: Path) -> bool:
    if crop is None or crop.size == 0:
        return False
    if crop.ndim == 3:
        crop = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
    crop = cv2.copyMakeBorder(crop, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    scale = 3 if min(crop.shape[:2]) < 80 else 2
    crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return bool(cv2.imwrite(str(path), crop))
