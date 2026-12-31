import re

import cv2
import numpy as np

from ballontranslator.utils.ocr_repair import ocr_crop
from ballontranslator.utils.translation_polish import polish_translation


def repair_chapter_seams(proj, translator) -> list[str]:
    names = [proj.idx2pagename(index) for index in range(proj.num_pages)]
    if len(names) < 2:
        return []
    changed: list[str] = []
    for index in range(len(names) - 1):
        left_name, right_name = names[index], names[index + 1]
        left_img = proj.read_img(left_name)
        right_img = proj.read_img(right_name)
        if left_img is None or right_img is None:
            continue
        seam = _seam_text(left_img, right_img)
        if not seam:
            continue
        left_blocks = proj.pages.get(left_name) or []
        right_blocks = proj.pages.get(right_name) or []
        if _apply_seam(seam, left_blocks, right_blocks, left_img.shape[0], right_img.shape[0]):
            changed.extend([left_name, right_name])
    changed = list(dict.fromkeys(changed))
    if not changed or translator is None:
        return changed
    source = getattr(translator, "lang_source", "English")
    target = getattr(translator, "lang_target", "Türk dili")
    for name in changed:
        blocks = proj.pages.get(name) or []
        translator.translate_textblk_lst(blocks, project=proj, page_key=name, full_page=True)
        for block in blocks:
            block.translation = polish_translation(block.get_text(), block.translation, source, target)
    proj.save()
    return changed


def _seam_text(left: np.ndarray, right: np.ndarray) -> str:
    best = ""
    for band in (80, 120, 160):
        top = left[-band:] if left.shape[0] > band else left
        bot = right[:band] if right.shape[0] > band else right
        seam = np.vstack([top, bot])
        text = _normalize_ocr(ocr_crop(_ink_crop(seam)))
        if _good_seam(text) and len(_norm(text)) > len(_norm(best)):
            best = text
            if len(re.findall(r"[A-Za-z]+", text)) >= 4:
                break
    return best


def _ink_crop(seam: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(seam, cv2.COLOR_RGB2GRAY) if seam.ndim == 3 else seam
    ink = np.where(gray < 160)
    if ink[0].size < 12:
        return seam
    x1 = max(0, int(ink[1].min()) - 16)
    x2 = min(seam.shape[1], int(ink[1].max()) + 16)
    return seam[:, x1:x2]


def _apply_seam(seam: str, left_blocks, right_blocks, left_h: int, right_h: int) -> bool:
    if not _good_seam(seam):
        return False
    bottom = _edge_block(left_blocks, left_h, bottom=True)
    top = _edge_block(right_blocks, right_h, bottom=False)
    if bottom is None and top is None:
        return False
    left_now = bottom.get_text() if bottom is not None else ""
    right_now = top.get_text() if top is not None else ""
    if top is not None and right_now and not _related(right_now, seam) and not _dirty(right_now):
        if bottom is not None and _needs_fill(left_now, seam):
            prefix = _left_portion(seam, right_now)
            if prefix and _norm(prefix) != _norm(left_now):
                bottom.text = prefix
                return True
        return False
    left_text, right_text = _split_seam(seam, left_now, right_now)
    changed = False
    if bottom is not None and _should_replace(left_now, left_text, seam):
        bottom.text = left_text
        changed = True
    if top is not None and (_related(right_now, seam) or _dirty(right_now) or not right_now.strip()):
        if _should_replace(right_now, right_text, seam):
            top.text = right_text
            changed = True
    if (
        bottom is not None
        and top is not None
        and _norm(top.get_text())
        and _norm(top.get_text()) in _norm(bottom.get_text())
        and len(_norm(top.get_text())) >= 4
    ):
        top.text = ""
        top.translation = ""
        changed = True
    return changed


def _split_seam(seam: str, left: str, right: str) -> tuple[str, str]:
    seam = _normalize_ocr(seam)
    right_words = _words(right) if right and not _dirty(right) else []
    left_words = _words(left) if left and not _dirty(left) else []
    seam_words = _words(seam)
    if right_words:
        start = _find_words(seam_words, right_words)
        if start is not None:
            return _slice_words(seam, 0, start), _slice_words(seam, start, len(seam_words)) or right
    if left_words:
        start = _find_words(seam_words, left_words)
        if start is not None:
            end = min(len(seam_words), start + len(left_words))
            return _slice_words(seam, start, end) or left, _slice_words(seam, end, len(seam_words))
    return seam, ""


def _slice_words(seam: str, start: int, end: int) -> str:
    spans = list(re.finditer(r"[A-Za-z0-9']+", seam or ""))
    if start >= end or start >= len(spans):
        return ""
    end = min(end, len(spans))
    left = spans[start].start()
    right = spans[end - 1].end()
    if start == 0:
        left = 0
    if end == len(spans):
        right = len(seam)
    return seam[left:right].strip()


def _left_portion(seam: str, right: str) -> str:
    left_text, _ = _split_seam(seam, "", right)
    return left_text


def _should_replace(old: str, new: str, seam: str) -> bool:
    if not (new or "").strip() or not _clean_words(new):
        return False
    if _dirty(old) or not (old or "").strip():
        return True
    if _norm(new) == _norm(old):
        return False
    if _norm(seam) and _norm(seam) in _norm(old) and _norm(new) != _norm(old):
        return False
    old_words = set(_words(old))
    added = [word for word in _words(new) if word not in old_words and len(re.sub(r"[^A-Z0-9]", "", word)) >= 3]
    return bool(added) and len(_norm(new)) > len(_norm(old)) and _related(new, seam)


def _needs_fill(text: str, seam: str) -> bool:
    if _dirty(text) or not (text or "").strip():
        return True
    text_norm = _norm(text)
    seam_norm = _norm(seam)
    if text_norm and text_norm in seam_norm and text_norm != seam_norm:
        return len(text_norm) + 4 < len(seam_norm) or _fragment_of(text, seam)
    return _fragment_of(text, seam) and text_norm != seam_norm


def _related(text: str, seam: str) -> bool:
    if not (text or "").strip() or _dirty(text):
        return True
    words = [word for word in _words(text) if len(word) >= 3]
    if not words:
        return _norm(text) in _norm(seam)
    return sum(word in _norm(seam) for word in words) >= max(1, len(words) - 1)


def _dirty(text: str) -> bool:
    value = text or ""
    if "\ufffd" in value or _unreadable_fragment(value):
        return True
    words = re.findall(r"[A-Za-z]+", value)
    if not words:
        return bool(value.strip())
    if not _clean_words(value):
        return True
    odd = [word for word in words if len(word) >= 3 and word.lower() not in _SHORT_OK and not _wordish(word)]
    return len(odd) >= 1 and len(odd) >= len(words) / 3


def _good_seam(text: str) -> bool:
    text = _normalize_ocr(text)
    if not _usable(text) or not _clean_words(text) or "\ufffd" in text:
        return False
    words = re.findall(r"[A-Za-z]+", text)
    bad = [word for word in words if len(word) >= 4 and not _wordish(word)]
    return len(bad) <= 1


def _wordish(word: str) -> bool:
    value = re.sub(r"[^A-Za-z]", "", word or "")
    if len(value) <= 2:
        return True
    if not re.search(r"[AEIOUYaeiouy]", value):
        return False
    if re.search(r"[^AEIOUYaeiouy]{5,}", value, re.I):
        return False
    if value.isupper() or value.islower() or value.istitle():
        return True
    return sum(char.isupper() for char in value) <= 1


def _normalize_ocr(text: str) -> str:
    value = (text or "").replace("\ufffd", " ")
    value = re.sub(r"\s+", " ", value).strip(" .")
    value = re.sub(r"(?i)\b10\b", "TO", value)
    value = re.sub(r"\buS\b", "US", value)
    value = re.sub(r"\s+J$", "", value)
    return value.strip()


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Z0-9']+", _norm_keep(text))


def _norm_keep(text: str) -> str:
    return re.sub(r"[^A-Z0-9' ]", " ", (text or "").upper())


def _find_words(haystack: list[str], needle: list[str]) -> int | None:
    if not needle or not haystack:
        return None
    compact = [re.sub(r"[^A-Z0-9]", "", word) for word in needle if re.sub(r"[^A-Z0-9]", "", word)]
    source = [re.sub(r"[^A-Z0-9]", "", word) for word in haystack]
    if not compact:
        return None
    for index in range(len(source) - len(compact) + 1):
        if source[index:index + len(compact)] == compact:
            return index
    # Allow the visible fragment to miss a leading word such as I'M,
    # or the seam OCR to drop the last word.
    candidates = [compact]
    if len(compact) >= 3:
        candidates.append(compact[1:])
    for words in candidates:
        for length in range(len(words), 2, -1):
            piece = words[:length]
            for index in range(len(source) - length + 1):
                if source[index:index + length] == piece:
                    return index
    return None


def _join_like(seam: str, words: list[str]) -> str:
    if not words:
        return ""
    text = " ".join(words)
    if seam.strip().startswith("...") or seam.strip().startswith("…"):
        if not text.startswith("."):
            text = "..." + text
    if seam.strip().endswith(("...", "…")) and not text.endswith(("...", "…")):
        text = text + "..."
    if seam.strip().endswith((".", "!", "?")) and not text.endswith((".", "!", "?", "...")):
        text = text + seam.strip()[-1]
    return text.strip()


def _edge_block(blocks, height: int, bottom: bool):
    best = None
    for block in blocks:
        y1, y2 = int(block.xyxy[1]), int(block.xyxy[3])
        if bottom and y2 >= height - 48:
            if best is None or y2 > int(best.xyxy[3]):
                best = block
        elif not bottom and y1 <= 48:
            if best is None or y1 < int(best.xyxy[1]):
                best = block
    return best


def _unreadable_fragment(text: str) -> bool:
    compact = re.sub(r"[^A-Za-z]", "", text or "").upper()
    if not compact:
        return True
    if compact in {"FFFOPTP", "TOMODDOW", "THESWOF", "TDDAYAADKS", "RD", "TAAAODDNW", "TARAODDNW"}:
        return True
    return len(compact) >= 5 and not re.search(r"[AEIOUY]", compact)


def _usable(text: str) -> bool:
    words = re.findall(r"[A-Za-z]{2,}", text or "")
    return len(words) >= 2


def _clean_words(text: str) -> bool:
    words = re.findall(r"[A-Za-z]+", text or "")
    if len(words) < 1:
        return False
    good = [word for word in words if len(word) <= 2 or _wordish(word)]
    return len(good) >= max(1, int(len(words) * 0.75))


def _fragment_of(text: str, seam: str) -> bool:
    text_norm = _norm(text)
    seam_norm = _norm(seam)
    if not seam_norm:
        return False
    if not text_norm or _unreadable_fragment(text):
        return True
    if text_norm in seam_norm:
        return True
    words = [word for word in re.findall(r"[A-Z0-9]+", text_norm) if len(word) >= 3]
    return bool(words) and sum(word in seam_norm for word in words) >= max(1, len(words) - 1)


def _norm(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


_SHORT_OK = {"a", "i", "i'm", "ok", "oh", "ah", "no", "yes"}
