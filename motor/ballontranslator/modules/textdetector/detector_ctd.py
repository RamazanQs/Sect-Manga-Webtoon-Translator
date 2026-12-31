import cv2
import numpy as np
from typing import Tuple, List

from .base import (
    DEFAULT_DEVICE, DEVICE_SELECTOR, ProjImgTrans, TextBlock, TextDetectorBase,
    dilate_mask, register_textdetectors,
)
from .ctd import CTDModel
from ballontranslator.utils.textblock import examine_textblk

CTD_ONNX_PATH = 'data/models/comictextdetector.pt.onnx'
CTD_TORCH_PATH = 'data/models/comictextdetector.pt'

def load_ctd_model(model_path, device, detect_size=1024) -> CTDModel:
    model = CTDModel(model_path, detect_size=detect_size, device=device)
    
    return model

@register_textdetectors('ctd')
class ComicTextDetector(TextDetectorBase):

    dependencies = ['torch', 'torchvision', 'einops']

    params = {
        'detect_size': {
            'type': 'selector',
            'options': [896, 1024, 1152, 1280], 
            'value': 1280,
            'display_name': 'Detect Size'
        }, 
        'det_rearrange_max_batches': {
            'type': 'selector',
            'options': [1, 2, 4, 6, 8, 12, 16, 24, 32], 
            'value': 4,
            'display_name': 'Max split batch size'
        },
        'device': DEVICE_SELECTOR(),
        'description': 'ComicTextDetector',
        'font size multiplier': 1.,
        'font size max': -1,
        'font size min': -1,
        'mask dilate size': 3
    }
    _load_model_keys = {'model'}
    download_file_list = [
        {
            'url': 'https://huggingface.co/dreMaz/mit_models/resolve/main/comictextdetector.pt',
            'files': 'data/models/comictextdetector.pt',
            'sha256_pre_calculated': '1f90fa60aeeb1eb82e2ac1167a66bf139a8a61b8780acd351ead55268540cccb'
        },
        {
            'url': 'https://huggingface.co/dreMaz/mit_models/resolve/main/comictextdetector.pt.onnx',
            'files': 'data/models/comictextdetector.pt.onnx',
            'sha256_pre_calculated': '1a86ace74961413cbd650002e7bb4dcec4980ffa21b2f19b86933372071d718f'
        }
    ]

    device = DEFAULT_DEVICE
    detect_size = 1024
    def __init__(self, **params) -> None:
        super().__init__(**params)
        self.model: CTDModel = None

    @property
    def device(self):
        return self.params['device']['value']
    
    @property
    def detect_size(self):
        return int(self.params['detect_size']['value'])

    def _load_model(self):
        if self.device != 'cpu':
            self.model = load_ctd_model(CTD_TORCH_PATH, self.device, self.detect_size)
        else:
            self.model = load_ctd_model(CTD_ONNX_PATH, self.device, self.detect_size)

    def _detect(self, img: np.ndarray, proj: ProjImgTrans) -> Tuple[np.ndarray, List[TextBlock]]:
        _, mask, blk_list = self.model(img)
        blk_list = recover_missed_text_lines(mask, blk_list, img.shape[1], img.shape[0])
        blk_list = recover_edge_text_lines(img, mask, blk_list)
        blk_list = _merge_stacked_blocks(blk_list)
        _expand_edge_blocks(blk_list, img.shape[1], img.shape[0])
        
        fnt_rsz = self.get_param_value('font size multiplier')
        fnt_max = self.get_param_value('font size max')
        fnt_min = self.get_param_value('font size min')
        for blk in blk_list:
            sz = blk._detected_font_size * fnt_rsz
            if fnt_max > 0:
                sz = min(fnt_max, sz)
            if fnt_min > 0:
                sz = max(fnt_min, sz)
            blk.font_size = sz
            blk._detected_font_size = sz

        return dilate_mask(mask, self.get_param_value('mask dilate size')), blk_list

    def updateParam(self, param_key: str, param_content):
        super().updateParam(param_key, param_content)
        device = self.device
        if param_key == 'device' and self.all_model_loaded():
            if self.model.device != device:
                self.unload_model()
                self.load_model()


def _line_box(line) -> tuple[int, int, int, int]:
    pts = np.asarray(line)
    return int(pts[:, 0].min()), int(pts[:, 1].min()), int(pts[:, 0].max()), int(pts[:, 1].max())


def _overlap_ratio(a1: int, a2: int, b1: int, b2: int) -> float:
    overlap = min(a2, b2) - max(a1, b1)
    span = max(1, min(a2 - a1, b2 - b1))
    return overlap / span


def _vertical_gap(a1: int, a2: int, b1: int, b2: int) -> int:
    if a2 < b1:
        return b1 - a2
    if b2 < a1:
        return a1 - b2
    return 0


def recover_missed_text_lines(mask: np.ndarray, blocks: List[TextBlock], im_w: int, im_h: int) -> List[TextBlock]:
    """Add mask text that the line detector skipped, especially stacked bubble lines."""
    if mask is None or mask.size == 0:
        return blocks
    covered = np.zeros(mask.shape[:2], dtype=np.uint8)
    for blk in blocks:
        for line in blk.lines:
            cv2.fillPoly(covered, [np.asarray(line, dtype=np.int32)], 255)
    covered = cv2.dilate(covered, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 3)))
    missed = cv2.bitwise_and((mask > 80).astype(np.uint8) * 255, cv2.bitwise_not(covered))
    missed = cv2.morphologyEx(missed, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (11, 2)))
    count, _, stats, _ = cv2.connectedComponentsWithStats((missed > 0).astype(np.uint8), 8)
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 36 or w < 8 or h < 8:
            continue
        if w > im_w * 0.72 or h > im_h * 0.28:
            continue
        pad_x = max(2, int(w * 0.04))
        pad_y = max(2, int(h * 0.08))
        x1 = max(0, x - pad_x)
        y1 = max(0, y - pad_y)
        x2 = min(im_w - 1, x + w + pad_x)
        y2 = min(im_h - 1, y + h + pad_y)
        line = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        target = _nearest_stacked_block(blocks, x1, y1, x2, y2)
        if target is None or _overlaps_existing_line(target, x1, y1, x2, y2):
            continue
        if not _missed_line_fits(target, x1, y1, x2, y2):
            continue
        target.lines.append(line)
    for blk in blocks:
        if not blk.lines:
            continue
        examine_textblk(blk, im_w, im_h, sort=True)
        blk.adjust_bbox(with_bbox=True)
    return _merge_stacked_blocks(blocks)


def recover_edge_text_lines(img: np.ndarray, mask: np.ndarray, blocks: List[TextBlock]) -> List[TextBlock]:
    """Catch caption lines cut by the page edge that the detector skipped."""
    im_h, im_w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) if img.ndim == 3 else img
    text = _edge_text_mask(gray)
    for x1, y1, x2, y2 in _find_edge_text_boxes(gray, text):
        height = y2 - y1
        touches_edge = y1 <= 2 or y2 >= im_h - 3
        _paint_edge_ink(mask, text, max(0, x1 - 4), max(0, y1 - 3), min(im_w - 1, x2 + 4), min(im_h - 1, y2 + 3))
        if height < 16 and touches_edge:
            owner = _overlapping_block(blocks, x1, y1, x2, y2) or _nearest_stacked_block(blocks, x1, y1, x2, y2)
            line = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
            if owner is not None:
                if not _overlaps_existing_line(owner, x1, y1, x2, y2):
                    owner.lines.append(line)
                    examine_textblk(owner, im_w, im_h, sort=True)
                    owner.adjust_bbox(with_bbox=True)
            else:
                block = TextBlock([x1, y1, x2, y2], [line], src_is_vertical=False)
                block.vertical = False
                examine_textblk(block, im_w, im_h, sort=True)
                blocks.append(block)
            continue
        owner = _overlapping_block(blocks, x1, y1, x2, y2)
        if owner is not None:
            if _line_extends_block(owner, x1, y1, x2, y2) or _candidate_wider_than_line(owner, x1, y1, x2, y2):
                _replace_partial_line(owner, x1, y1, x2, y2, im_w, im_h)
            continue
        line = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        block = TextBlock([x1, y1, x2, y2], [line], src_is_vertical=False)
        block.vertical = False
        examine_textblk(block, im_w, im_h, sort=True)
        blocks.append(block)
    return blocks


def _edge_text_mask(gray: np.ndarray) -> np.ndarray:
    dark = (gray < 120).astype(np.uint8) * 255
    light = cv2.boxFilter((gray > 200).astype(np.float32), -1, (9, 9))
    dark[light < 0.42] = 0
    horiz = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (36, 1)))
    vert = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 22)))
    return cv2.bitwise_and(dark, cv2.bitwise_not(cv2.bitwise_or(horiz, vert)))


def _find_edge_text_boxes(gray: np.ndarray, text: np.ndarray) -> list[tuple[int, int, int, int]]:
    im_h, im_w = gray.shape
    band = min(220, max(110, im_h // 6))
    boxes = []
    for y0, y1 in ((0, min(im_h, band)), (max(0, im_h - band), im_h)):
        crop = cv2.morphologyEx(text[y0:y1], cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3)))
        count, _, stats, _ = cv2.connectedComponentsWithStats((crop > 0).astype(np.uint8), 8)
        parts = []
        for index in range(1, count):
            x, y, w, h, area = [int(v) for v in stats[index]]
            if area < 12 or h < 3 or w < 3 or h > 62 or w > im_w * 0.92:
                continue
            parts.append([x, y0 + y, x + w, y0 + y + h])
        parts.sort(key=lambda item: (item[1], item[0]))
        lines: list[list[int]] = []
        for box in parts:
            placed = False
            for line in lines:
                overlap = min(line[3], box[3]) - max(line[1], box[1])
                shorter = max(1, min(line[3] - line[1], box[3] - box[1]))
                if overlap > 0.4 * shorter and box[0] - line[2] < 28:
                    line[0] = min(line[0], box[0])
                    line[1] = min(line[1], box[1])
                    line[2] = max(line[2], box[2])
                    line[3] = max(line[3], box[3])
                    placed = True
                    break
            if not placed:
                lines.append(box)
        for x1, top, x2, bottom in lines:
            width, height = x2 - x1, bottom - top
            touches_edge = top <= 2 or bottom >= im_h - 2
            if width < 40 or height > 64:
                continue
            if height < 8 and not touches_edge:
                continue
            if height < 4:
                continue
            pad_x, pad_y = 4, 3
            box = (
                max(0, x1 - pad_x),
                max(0, top - pad_y),
                min(im_w - 1, x2 + pad_x),
                min(im_h - 1, bottom + pad_y),
            )
            near_edge = box[1] <= 100 or box[3] >= im_h - 100
            if near_edge and (box[3] - box[1]) <= 58 and _looks_like_edge_text(gray, text, box, loose=height < 10):
                boxes.append(box)
    return boxes


def _looks_like_edge_text(gray: np.ndarray, text: np.ndarray, box: tuple[int, int, int, int], loose: bool = False) -> bool:
    x1, y1, x2, y2 = box
    region = gray[y1:y2 + 1, x1:x2 + 1]
    crop = text[y1:y2 + 1, x1:x2 + 1]
    if region.size == 0 or crop.size == 0:
        return False
    if float(region.mean()) < 168 or float((region > 220).mean()) < 0.55:
        return False
    ink = float((crop > 0).mean())
    if ink < 0.025 or ink > 0.48:
        return False
    count, _, stats, _ = cv2.connectedComponentsWithStats((crop > 0).astype(np.uint8), 8)
    letters = 0
    for index in range(1, count):
        _, _, w, h, area = [int(v) for v in stats[index]]
        if area >= 6 and h >= (3 if loose else 6) and 2 <= w <= max(36, int(h * 1.8)):
            letters += 1
    return letters >= (2 if loose else 4)


def _paint_edge_ink(mask: np.ndarray, text: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> None:
    if mask is None or text is None or not mask.size or not text.size:
        return
    y2 = min(mask.shape[0] - 1, y2, text.shape[0] - 1)
    x2 = min(mask.shape[1] - 1, x2, text.shape[1] - 1)
    if x2 < x1 or y2 < y1:
        return
    ink = cv2.dilate(text[y1:y2 + 1, x1:x2 + 1], cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    mask[y1:y2 + 1, x1:x2 + 1] = np.maximum(mask[y1:y2 + 1, x1:x2 + 1], ink)


def _paint_mask(mask: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> None:
    if mask is not None and mask.size:
        cv2.rectangle(mask, (x1, y1), (x2, y2), 255, thickness=-1)


def _paint_caption_mask(mask: np.ndarray, gray: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> None:
    if mask is None or not mask.size:
        return
    im_h, im_w = gray.shape[:2]
    band = gray[max(0, y1):min(im_h, y2 + 1), :]
    if band.size:
        dark = np.where(band < 140)[1]
        if dark.size:
            x1 = min(x1, max(0, int(dark.min()) - 4))
            x2 = max(x2, min(im_w - 1, int(dark.max()) + 4))
    y1 = max(0, y1 - 6)
    y2 = min(im_h - 1, y2 + 6)
    if y1 <= 8:
        y1 = 0
    if y2 >= im_h - 9:
        y2 = im_h - 1
    _paint_mask(mask, x1, y1, x2, y2)


def _expand_edge_blocks(blocks: List[TextBlock], im_w: int, im_h: int) -> None:
    for blk in blocks:
        x1, y1, x2, y2 = [int(v) for v in blk.xyxy]
        if y1 > 28 and y2 < im_h - 28:
            continue
        if y1 <= 28:
            y1 = min(12, max(0, im_h - 72))
            y2 = min(im_h - 8, max(y2, y1 + 68))
        if y2 >= im_h - 28:
            y2 = max(8, im_h - 12)
            y1 = max(8, min(y1, y2 - 68))
        x1 = max(0, x1 - 8)
        x2 = min(im_w - 1, x2 + 8)
        blk.xyxy = [x1, y1, x2, y2]


def _overlapping_block(blocks: List[TextBlock], x1: int, y1: int, x2: int, y2: int) -> TextBlock | None:
    area = max(1, (x2 - x1) * (y2 - y1))
    best = None
    best_overlap = 0.0
    for blk in blocks:
        bx1, by1, bx2, by2 = [int(v) for v in blk.xyxy]
        overlap_w = min(x2, bx2) - max(x1, bx1)
        overlap_h = min(y2, by2) - max(y1, by1)
        if overlap_w <= 0 or overlap_h <= 0:
            continue
        ratio = (overlap_w * overlap_h) / area
        if ratio > best_overlap:
            best_overlap = ratio
            best = blk
    if best is not None and best_overlap > 0.12:
        return best
    return None


def _candidate_wider_than_line(block: TextBlock, x1: int, y1: int, x2: int, y2: int) -> bool:
    for line in block.lines:
        lx1, ly1, lx2, ly2 = _line_box(line)
        overlap_h = min(y2, ly2) - max(y1, ly1)
        shorter = max(1, min(y2 - y1, ly2 - ly1))
        if overlap_h > 0.4 * shorter and (x2 - x1) > (lx2 - lx1) + 12:
            return True
    return False


def _line_extends_block(block: TextBlock, x1: int, y1: int, x2: int, y2: int) -> bool:
    bx1, by1, bx2, by2 = [int(v) for v in block.xyxy]
    wider = (x2 - x1) > (bx2 - bx1) * 1.2
    sticks_out = x1 < bx1 - 8 or x2 > bx2 + 8 or y1 < by1 - 4 or y2 > by2 + 4
    vertical_hit = min(y2, by2) - max(y1, by1) > 0
    return vertical_hit and (wider or sticks_out)


def _replace_partial_line(block: TextBlock, x1: int, y1: int, x2: int, y2: int, im_w: int, im_h: int) -> None:
    line = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
    kept = []
    replaced = False
    for existing in block.lines:
        lx1, ly1, lx2, ly2 = _line_box(existing)
        overlap_h = min(y2, ly2) - max(y1, ly1)
        shorter = max(1, min(y2 - y1, ly2 - ly1))
        if overlap_h > 0.4 * shorter:
            if not replaced:
                kept.append(line)
                replaced = True
            continue
        kept.append(existing)
    if not replaced:
        kept.append(line)
    block.lines = kept
    examine_textblk(block, im_w, im_h, sort=True)
    block.adjust_bbox(with_bbox=True)


def _overlaps_existing_line(block: TextBlock, x1: int, y1: int, x2: int, y2: int) -> bool:
    area = max(1, (x2 - x1) * (y2 - y1))
    for line in block.lines:
        lx1, ly1, lx2, ly2 = _line_box(line)
        overlap_w = min(x2, lx2) - max(x1, lx1)
        overlap_h = min(y2, ly2) - max(y1, ly1)
        if overlap_w > 0 and overlap_h > 0 and (overlap_w * overlap_h) / area > 0.35:
            return True
    return False


def _missed_line_fits(block: TextBlock, x1: int, y1: int, x2: int, y2: int) -> bool:
    bx1, by1, bx2, by2 = [int(v) for v in block.xyxy]
    line_h = max(10.0, (by2 - by1) / max(1, len(block.lines)))
    height = y2 - y1
    width = x2 - x1
    if height < line_h * 0.32 or height > line_h * 1.9:
        return False
    if width < max(18, (bx2 - bx1) * 0.4):
        return False
    if width > (bx2 - bx1) * 1.35:
        return False
    block_center = (bx1 + bx2) / 2
    line_center = (x1 + x2) / 2
    if abs(line_center - block_center) > (bx2 - bx1) * 0.3:
        return False
    return True


def _nearest_stacked_block(blocks: List[TextBlock], x1: int, y1: int, x2: int, y2: int) -> TextBlock | None:
    best = None
    best_gap = None
    for blk in blocks:
        bx1, by1, bx2, by2 = [int(v) for v in blk.xyxy]
        if _overlap_ratio(x1, x2, bx1, bx2) < 0.35:
            continue
        gap = _vertical_gap(y1, y2, by1, by2)
        line_h = max(10, (by2 - by1) / max(1, len(blk.lines)))
        if gap > max(34, line_h * 1.25):
            continue
        if best_gap is None or gap < best_gap:
            best = blk
            best_gap = gap
    return best


def _merge_stacked_blocks(blocks: List[TextBlock]) -> List[TextBlock]:
    merged_any = True
    while merged_any:
        merged_any = False
        blocks.sort(key=lambda blk: (int(blk.xyxy[1]), int(blk.xyxy[0])))
        for index, current in enumerate(blocks):
            if current.src_is_vertical:
                continue
            for other in blocks[index + 1:]:
                if other.src_is_vertical or not _stacked_blocks_match(current, other):
                    continue
                current.lines.extend(other.lines)
                current.adjust_bbox(with_bbox=True)
                blocks = [blk for blk in blocks if blk is not other]
                merged_any = True
                break
            if merged_any:
                break
    return blocks


def _stacked_blocks_match(first: TextBlock, second: TextBlock) -> bool:
    ax1, ay1, ax2, ay2 = [int(v) for v in first.xyxy]
    bx1, by1, bx2, by2 = [int(v) for v in second.xyxy]
    overlap = _overlap_ratio(ax1, ax2, bx1, bx2)
    short_w = min(ax2 - ax1, bx2 - bx1)
    wide_w = max(ax2 - ax1, bx2 - bx1)
    short_center = (ax1 + ax2) / 2 if (ax2 - ax1) <= (bx2 - bx1) else (bx1 + bx2) / 2
    wide_center = (bx1 + bx2) / 2 if (ax2 - ax1) <= (bx2 - bx1) else (ax1 + ax2) / 2
    centered = short_w >= 18 and abs(short_center - wide_center) <= max(18, wide_w * 0.22)
    if overlap < 0.5 and not (centered and overlap >= 0.85):
        return False
    gap = _vertical_gap(ay1, ay2, by1, by2)
    line_h = max(
        12,
        min(
            (ay2 - ay1) / max(1, len(first.lines)),
            (by2 - by1) / max(1, len(second.lines)),
        ),
    )
    if gap > max(22, int(line_h * 0.95)):
        return False
    width_ratio = wide_w / max(1, short_w)
    return width_ratio <= (6.0 if centered else 2.4)
