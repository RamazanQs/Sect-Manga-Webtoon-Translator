from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import cv2
import numpy as np
from PyQt6.QtCore import QPoint, QPointF, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from fonts import FONTS
from i18n import t
from settings import DEFAULTS

BRUSH_TOOLS = {"pen", "eraser", "highlighter"}


def qimage_to_bgr(image: QImage) -> np.ndarray:
    converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = converted.width(), converted.height()
    ptr = converted.bits()
    ptr.setsize(height * width * 4)
    arr = np.frombuffer(ptr, np.uint8).reshape((height, width, 4)).copy()
    return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)


def tool_icon(kind: str, color: QColor | None = None) -> QIcon:
    pix = QPixmap(28, 28)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#e8ecff"), 2)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "select":
        path = QPainterPath()
        path.moveTo(7, 5)
        path.lineTo(7, 22)
        path.lineTo(12, 17)
        path.lineTo(16, 24)
        path.lineTo(19, 22)
        path.lineTo(15, 16)
        path.lineTo(22, 16)
        path.closeSubpath()
        painter.setBrush(QColor("#e8ecff"))
        painter.drawPath(path)
    elif kind == "text":
        painter.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        painter.drawText(pix.rect(), int(Qt.AlignmentFlag.AlignCenter), "T")
    elif kind == "pen":
        painter.drawLine(8, 20, 20, 8)
        painter.drawLine(18, 6, 22, 10)
        painter.drawLine(7, 21, 11, 21)
    elif kind == "eraser":
        painter.setBrush(QColor("#f4d7de"))
        painter.drawRoundedRect(7, 10, 14, 10, 2, 2)
        painter.drawLine(7, 20, 21, 20)
    elif kind == "highlighter":
        painter.setPen(QPen(QColor("#f6e27a"), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawLine(7, 20, 21, 8)
    elif kind == "heal":
        painter.drawEllipse(6, 6, 16, 16)
        painter.drawLine(14, 9, 14, 19)
        painter.drawLine(9, 14, 19, 14)
    elif kind == "rect":
        painter.drawRect(6, 8, 16, 12)
    elif kind == "ellipse":
        painter.drawEllipse(6, 8, 16, 12)
    elif kind == "fill":
        painter.drawLine(8, 8, 16, 16)
        painter.drawLine(16, 16, 20, 12)
        painter.setBrush(QColor("#6d5efc"))
        path = QPainterPath()
        path.moveTo(7, 18)
        path.lineTo(12, 13)
        path.lineTo(17, 18)
        path.lineTo(14, 22)
        path.lineTo(8, 22)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "delete":
        painter.drawRect(9, 10, 10, 12)
        painter.drawLine(8, 10, 20, 10)
        painter.drawLine(12, 7, 16, 7)
    elif kind == "undo":
        painter.drawArc(7, 8, 14, 14, 40 * 16, 240 * 16)
        painter.drawLine(7, 10, 7, 16)
        painter.drawLine(7, 10, 13, 10)
    elif kind == "redo":
        painter.drawArc(7, 8, 14, 14, -100 * 16, 240 * 16)
        painter.drawLine(21, 10, 21, 16)
        painter.drawLine(15, 10, 21, 10)
    elif kind == "color":
        swatch = QColor(color) if color is not None else QColor("#000000")
        painter.setPen(QPen(QColor("#e8ecff"), 1))
        painter.setBrush(swatch)
        painter.drawEllipse(6, 6, 16, 16)
    elif kind == "save":
        painter.drawRect(7, 6, 14, 16)
        painter.drawRect(10, 6, 8, 6)
        painter.drawRect(10, 15, 8, 7)
    painter.end()
    return QIcon(pix)


def bgr_to_qimage(arr: np.ndarray) -> QImage:
    rgba = cv2.cvtColor(arr, cv2.COLOR_BGR2RGBA)
    height, width, _ = rgba.shape
    image = QImage(rgba.data, width, height, 4 * width, QImage.Format.Format_RGBA8888)
    return image.copy()


class PageCanvas(QWidget):
    changed = pyqtSignal()
    brush_changed = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.tool = "select"
        self.color = QColor("#000000")
        self.brush = 8
        self.font_family = "Comic Neue"
        self.font_size = 28
        self.texts: list[dict] = []
        self.shapes: list[dict] = []
        self.selected: tuple[str, int] | None = None
        self.undo_stack: list[dict] = []
        self.redo_stack: list[dict] = []
        self.drag_start: QPoint | None = None
        self.drag_now: QPoint | None = None
        self.drawing = False
        self.cursor_pos: QPoint | None = None
        self.stroke_base: QImage | None = None
        self.stroke_points: list[QPoint] = []
        self.moving = False
        self.move_origin: QPoint | None = None
        self.move_rect: QRect | None = None
        self.move_pushed = False
        self.resizing = False
        self.resize_corner = ""
        self.resize_rect: QRect | None = None
        self.resize_pushed = False
        self.setMinimumSize(400, 500)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def snapshot(self) -> dict:
        return {
            "image": self.image.copy(),
            "texts": deepcopy(self.texts),
            "shapes": deepcopy(self.shapes),
        }

    def restore(self, state: dict) -> None:
        self.image = state["image"].copy()
        self.texts = deepcopy(state["texts"])
        self.shapes = deepcopy(state["shapes"])
        self.selected = None
        self._sync_size()
        self.update()

    def push_undo(self) -> None:
        self.undo_stack.append(self.snapshot())
        self.redo_stack.clear()
        if len(self.undo_stack) > 40:
            self.undo_stack.pop(0)

    def undo(self) -> None:
        if not self.undo_stack:
            return
        self.redo_stack.append(self.snapshot())
        self.restore(self.undo_stack.pop())
        self.changed.emit()

    def redo(self) -> None:
        if not self.redo_stack:
            return
        self.undo_stack.append(self.snapshot())
        self.restore(self.redo_stack.pop())
        self.changed.emit()

    def load_image(self, path: Path, blocks: list[dict] | None = None) -> None:
        image = QImage(str(path))
        self.image = image.convertToFormat(QImage.Format.Format_ARGB32)
        self.texts = []
        self.shapes = []
        self.selected = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        for block in blocks or []:
            text = (block.get("translation") or "").strip()
            box = block.get("xyxy") or block.get("bbox")
            if not text or not box or len(box) < 4:
                continue
            x1, y1, x2, y2 = [int(v) for v in box[:4]]
            self.texts.append(
                {
                    "text": text,
                    "rect": QRect(x1, y1, max(8, x2 - x1), max(8, y2 - y1)),
                    "size": max(16, int(block.get("font_size") or 28)),
                    "color": QColor("#000000"),
                    "baked": True,
                }
            )
        self._sync_size()
        self._refresh_cursor()
        self.update()

    def _sync_size(self) -> None:
        if self.image.isNull():
            self.setMinimumSize(400, 500)
            return
        self.setFixedSize(self.image.size())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#151b31"))
        if self.image.isNull():
            return
        painter.drawImage(0, 0, self.image)
        for shape in self.shapes:
            pen = QPen(shape["color"], shape["width"])
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if shape["kind"] == "rect":
                painter.drawRect(shape["rect"])
            else:
                painter.drawEllipse(shape["rect"])
        for item in self.texts:
            if item.get("baked"):
                painter.setPen(QPen(QColor("#6d5efc"), 2, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(item["rect"])
                continue
            painter.setPen(item["color"])
            painter.setFont(QFont(item.get("font") or self.font_family, item["size"]))
            painter.drawText(item["rect"], int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), item["text"])
        if self.selected:
            kind, index = self.selected
            rect = self.texts[index]["rect"] if kind == "text" else self.shapes[index]["rect"]
            painter.setPen(QPen(QColor("#7d70ff"), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(-3, -3, 3, 3))
            if self.tool == "select" and (kind == "shape" or not self.texts[index].get("baked")):
                painter.setBrush(QColor("#ffffff"))
                painter.setPen(QPen(QColor("#6d5efc"), 1))
                for handle in self._handle_rects(rect).values():
                    painter.drawRect(handle)
        if self.drag_start and self.drag_now and self.tool in {"heal", "rect", "ellipse"}:
            painter.setPen(QPen(QColor("#6d5efc"), 2, Qt.PenStyle.DashLine))
            painter.drawRect(QRect(self.drag_start, self.drag_now).normalized())
        if self.cursor_pos and self.tool in BRUSH_TOOLS:
            radius = max(1, self._brush_width() / 2)
            painter.setPen(QPen(QColor("#111111"), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(self.cursor_pos, int(radius + 1), int(radius + 1))
            painter.setPen(QPen(QColor("#ffffff"), 1))
            painter.drawEllipse(self.cursor_pos, int(radius), int(radius))

    def _brush_width(self) -> int:
        if self.tool == "highlighter":
            return max(self.brush * 2, 14)
        return max(1, self.brush)

    def set_brush(self, value: int) -> None:
        value = max(1, min(80, int(value)))
        if value == self.brush:
            return
        self.brush = value
        self.brush_changed.emit(value)
        self.update()

    def _refresh_cursor(self) -> None:
        if self.tool in BRUSH_TOOLS:
            self.setCursor(Qt.CursorShape.BlankCursor)
        elif self.tool == "text":
            self.setCursor(Qt.CursorShape.IBeamCursor)
        elif self.tool == "select":
            self.setCursor(Qt.CursorShape.ArrowCursor)
        elif self.tool == "fill":
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def _hit(self, pos: QPoint) -> tuple[str, int] | None:
        for index in range(len(self.texts) - 1, -1, -1):
            if self.texts[index]["rect"].contains(pos):
                return ("text", index)
        for index in range(len(self.shapes) - 1, -1, -1):
            if self.shapes[index]["rect"].contains(pos):
                return ("shape", index)
        return None

    def _handle_rects(self, rect: QRect) -> dict[str, QRect]:
        size = 8
        half = size // 2
        points = {
            "tl": rect.topLeft(),
            "tr": rect.topRight(),
            "bl": rect.bottomLeft(),
            "br": rect.bottomRight(),
        }
        return {name: QRect(point.x() - half, point.y() - half, size, size) for name, point in points.items()}

    def _corner_at(self, pos: QPoint) -> str:
        if not self.selected or self.tool != "select":
            return ""
        kind, index = self.selected
        item = self.texts[index] if kind == "text" else self.shapes[index]
        if kind == "text" and item.get("baked"):
            return ""
        for name, handle in self._handle_rects(item["rect"]).items():
            if handle.adjusted(-3, -3, 3, 3).contains(pos):
                return name
        return ""

    def _resize_rect(self, start: QRect, corner: str, pos: QPoint) -> QRect:
        rect = QRect(start)
        min_w, min_h = 24, 18
        if "l" in corner:
            rect.setLeft(min(pos.x(), rect.right() - min_w))
        if "r" in corner:
            rect.setRight(max(pos.x(), rect.left() + min_w))
        if "t" in corner:
            rect.setTop(min(pos.y(), rect.bottom() - min_h))
        if "b" in corner:
            rect.setBottom(max(pos.y(), rect.top() + min_h))
        return rect.normalized()

    def _fit_text_rect(self, item: dict) -> None:
        font = QFont(item.get("font") or self.font_family, item["size"])
        metrics = QFontMetrics(font)
        max_width = max(80, self.image.width() - item["rect"].x() - 8)
        target_width = min(max_width, max(item["rect"].width(), min(320, metrics.horizontalAdvance(item["text"]) + 20)))
        item["rect"].setWidth(target_width)
        bounds = metrics.boundingRect(
            QRect(0, 0, target_width, 1000),
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
            item["text"],
        )
        item["rect"].setHeight(max(item["rect"].height(), bounds.height() + 12))

    def mousePressEvent(self, event) -> None:
        if self.image.isNull():
            return
        pos = event.position().toPoint()
        self.cursor_pos = pos
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.tool == "select":
            corner = self._corner_at(pos)
            if corner and self.selected:
                kind, index = self.selected
                item = self.texts[index] if kind == "text" else self.shapes[index]
                self.resizing = True
                self.resize_corner = corner
                self.resize_rect = QRect(item["rect"])
                self.resize_pushed = False
                self.moving = False
                self.update()
                return
            hit = self._hit(pos)
            self.selected = hit
            self.moving = False
            self.move_pushed = False
            if hit:
                kind, index = hit
                item = self.texts[index] if kind == "text" else self.shapes[index]
                if kind == "shape" or not item.get("baked"):
                    self.moving = True
                    self.move_origin = pos
                    self.move_rect = QRect(item["rect"])
            self.update()
            return
        if self.tool == "text":
            hit = self._hit(pos)
            if hit and hit[0] == "text":
                self.selected = hit
                self.edit_text(hit[1])
                return
            page_rect = self._page_text_at(pos)
            if page_rect is not None:
                self.push_undo()
                self.texts.append(
                    {
                        "text": "",
                        "rect": page_rect,
                        "size": self.font_size,
                        "color": QColor(self.color),
                        "font": self.font_family,
                        "baked": True,
                    }
                )
                index = len(self.texts) - 1
                self.selected = ("text", index)
                if not self.edit_text(index, record_undo=False):
                    self.texts.pop()
                    self.selected = None
                    if self.undo_stack:
                        self.undo_stack.pop()
                self.update()
                return
            text, ok = QInputDialog.getMultiLineText(self, t("add_text"), t("add_text"), "")
            if ok and text.strip():
                self.push_undo()
                self.texts.append(
                    {
                        "text": text.strip(),
                        "rect": QRect(pos.x(), pos.y(), 220, 90),
                        "size": self.font_size,
                        "color": QColor(self.color),
                        "font": self.font_family,
                        "baked": False,
                        "owned": True,
                    }
                )
                self._fit_text_rect(self.texts[-1])
                self.selected = ("text", len(self.texts) - 1)
                self.changed.emit()
                self.update()
            return
        if self.tool == "fill":
            self.push_undo()
            self._fill(pos)
            self.changed.emit()
            self.update()
            return
        self.push_undo()
        self.drawing = True
        self.drag_start = pos
        self.drag_now = pos
        if self.tool in BRUSH_TOOLS:
            self.stroke_base = self.image.copy()
            self.stroke_points = [pos]
            self._paint_stroke()

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()
        self.cursor_pos = pos
        if self.resizing and self.selected and self.resize_rect:
            kind, index = self.selected
            item = self.texts[index] if kind == "text" else self.shapes[index]
            if not self.resize_pushed:
                self.push_undo()
                self.resize_pushed = True
            item["rect"] = self._resize_rect(self.resize_rect, self.resize_corner, pos)
            self.update()
            return
        if self.tool == "select":
            corner = self._corner_at(pos)
            if corner in {"tl", "br"}:
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif corner in {"tr", "bl"}:
                self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            else:
                self._refresh_cursor()
        if self.moving and self.selected and self.move_origin and self.move_rect:
            kind, index = self.selected
            item = self.texts[index] if kind == "text" else self.shapes[index]
            delta = pos - self.move_origin
            if not self.move_pushed and (abs(delta.x()) > 2 or abs(delta.y()) > 2):
                self.push_undo()
                self.move_pushed = True
            if self.move_pushed:
                item["rect"] = QRect(self.move_rect)
                item["rect"].translate(delta)
            self.update()
            return
        if not self.drawing:
            self.update()
            return
        self.drag_now = pos
        if self.tool in BRUSH_TOOLS:
            self.stroke_points.append(pos)
            self._paint_stroke()
            if self.tool == "eraser":
                self._erase_owned_texts()
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self.resizing:
            resized = self.resize_pushed
            self.resizing = False
            self.resize_corner = ""
            self.resize_rect = None
            self.resize_pushed = False
            if resized:
                self.changed.emit()
            self.update()
            return
        if self.moving:
            moved = self.move_pushed
            self.moving = False
            self.move_origin = None
            self.move_rect = None
            self.move_pushed = False
            if moved:
                self.changed.emit()
            self.update()
            return
        if not self.drawing:
            return
        pos = event.position().toPoint()
        rect = QRect(self.drag_start, pos).normalized() if self.drag_start else QRect()
        if self.tool == "heal" and rect.width() > 4 and rect.height() > 4:
            self._clean(rect)
        elif self.tool in {"rect", "ellipse"} and rect.width() > 4 and rect.height() > 4:
            self.shapes.append({"kind": self.tool, "rect": rect, "color": QColor(self.color), "width": self.brush})
            self.selected = ("shape", len(self.shapes) - 1)
        self.drawing = False
        self.drag_start = None
        self.drag_now = None
        self.stroke_base = None
        self.stroke_points = []
        self.changed.emit()
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if self.image.isNull() or event.button() != Qt.MouseButton.LeftButton:
            return
        if self.tool != "select":
            return
        hit = self._hit(event.position().toPoint())
        if hit and hit[0] == "text":
            self.selected = hit
            self.edit_text(hit[1])

    def leaveEvent(self, event) -> None:
        self.cursor_pos = None
        self.update()
        super().leaveEvent(event)

    def _paint_stroke(self) -> None:
        if self.stroke_base is None:
            return
        self.image = self.stroke_base.copy()
        painter = QPainter(self.image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self._brush_width()
        if self.tool == "eraser":
            color = QColor("white")
        elif self.tool == "highlighter":
            color = QColor(self.color)
            color.setAlpha(88)
        else:
            color = QColor(self.color)
        pen = QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(color)
        if len(self.stroke_points) == 1:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(self.stroke_points[0], max(1, width // 2), max(1, width // 2))
        else:
            path = QPainterPath(QPointF(self.stroke_points[0]))
            for point in self.stroke_points[1:]:
                path.lineTo(QPointF(point))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        painter.end()
        if self.tool == "eraser":
            self._erase_owned_texts()

    def _erase_owned_texts(self) -> None:
        if not self.stroke_points:
            return
        radius = max(2, self._brush_width() // 2 + 2)
        kept: list[dict] = []
        removed = False
        for item in self.texts:
            if not item.get("owned"):
                kept.append(item)
                continue
            hit = False
            grown = item["rect"].adjusted(-radius, -radius, radius, radius)
            for point in self.stroke_points:
                if grown.contains(point):
                    hit = True
                    break
            if hit:
                removed = True
            else:
                kept.append(item)
        if removed:
            self.texts = kept
            self.selected = None

    def _composed_image(self) -> QImage:
        composed = self.image.copy()
        painter = QPainter(composed)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for shape in self.shapes:
            painter.setPen(QPen(shape["color"], shape["width"]))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if shape["kind"] == "rect":
                painter.drawRect(shape["rect"])
            else:
                painter.drawEllipse(shape["rect"])
        painter.end()
        return composed

    def _fill(self, pos: QPoint) -> None:
        composed = self._composed_image()
        before = qimage_to_bgr(composed)
        bgr = before.copy()
        height, width = bgr.shape[:2]
        x, y = pos.x(), pos.y()
        if x < 0 or y < 0 or x >= width or y >= height:
            return
        mask = np.zeros((height + 2, width + 2), np.uint8)
        fill = (int(self.color.blue()), int(self.color.green()), int(self.color.red()))
        cv2.floodFill(
            bgr,
            mask,
            (x, y),
            fill,
            loDiff=(32, 32, 32),
            upDiff=(32, 32, 32),
            flags=4 | (255 << 8) | cv2.FLOODFILL_FIXED_RANGE,
        )
        image_bgr = qimage_to_bgr(self.image)
        changed = np.any(before != bgr, axis=2)
        image_bgr[changed] = bgr[changed]
        self.image = bgr_to_qimage(image_bgr).convertToFormat(QImage.Format.Format_ARGB32)

    def _page_text_at(self, pos: QPoint) -> QRect | None:
        if self.image.isNull():
            return None
        bgr = qimage_to_bgr(self.image)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape
        x, y = pos.x(), pos.y()
        if x < 0 or y < 0 or x >= width or y >= height:
            return None
        left = max(0, x - 150)
        top = max(0, y - 55)
        right = min(width, x + 150)
        bottom = min(height, y + 55)
        crop = gray[top:bottom, left:right]
        ink = np.where(crop < 150, 255, 0).astype(np.uint8)
        if int(ink[y - top, x - left]) == 0:
            found = False
            for dy in range(-10, 11):
                for dx in range(-10, 11):
                    yy, xx = y - top + dy, x - left + dx
                    if 0 <= yy < ink.shape[0] and 0 <= xx < ink.shape[1] and ink[yy, xx]:
                        y, x = top + yy, left + xx
                        found = True
                        break
                if found:
                    break
            if not found:
                return None
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3))
        merged = cv2.dilate(ink, kernel, iterations=1)
        _count, labels, stats, _centroids = cv2.connectedComponentsWithStats(merged, 8)
        label = int(labels[y - top, x - left])
        if label <= 0:
            return None
        x1, y1, box_w, box_h, area = [int(v) for v in stats[label]]
        if area < 18 or box_w < 6 or box_h < 6:
            return None
        if box_w > 280 or box_h > 90:
            return None
        return QRect(left + x1, top + y1, box_w, box_h).adjusted(-3, -3, 3, 3)

    def _clean(self, rect: QRect) -> None:
        bgr = qimage_to_bgr(self.image)
        mask = np.zeros(bgr.shape[:2], np.uint8)
        x1, y1, x2, y2 = rect.left(), rect.top(), rect.right(), rect.bottom()
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(bgr.shape[1] - 1, x2), min(bgr.shape[0] - 1, y2)
        mask[y1:y2, x1:x2] = 255
        cleaned = cv2.inpaint(bgr, mask, 3, cv2.INPAINT_TELEA)
        self.image = bgr_to_qimage(cleaned).convertToFormat(QImage.Format.Format_ARGB32)

    def edit_text(self, index: int, record_undo: bool = True) -> bool:
        item = self.texts[index]
        text, ok = QInputDialog.getMultiLineText(self, t("edit_text"), t("edit_text"), item["text"])
        if not ok:
            return False
        if record_undo:
            self.push_undo()
        if item.get("baked"):
            self._clean(item["rect"].adjusted(-4, -4, 4, 4))
            item["baked"] = False
        item["text"] = text.strip()
        item["size"] = self.font_size
        item["color"] = QColor(self.color)
        item["font"] = item.get("font") or self.font_family
        item["owned"] = True
        self._fit_text_rect(item)
        self.changed.emit()
        self.update()
        return True

    def delete_selected(self) -> None:
        if not self.selected:
            return
        self.push_undo()
        kind, index = self.selected
        if kind == "text":
            item = self.texts.pop(index)
            if item.get("baked"):
                self._clean(item["rect"].adjusted(-4, -4, 4, 4))
        else:
            self.shapes.pop(index)
        self.selected = None
        self.changed.emit()
        self.update()

    def render_result(self) -> QImage:
        result = QImage(self.image.size(), QImage.Format.Format_ARGB32)
        result.fill(QColor("white"))
        painter = QPainter(result)
        painter.drawImage(0, 0, self.image)
        for shape in self.shapes:
            painter.setPen(QPen(shape["color"], shape["width"]))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if shape["kind"] == "rect":
                painter.drawRect(shape["rect"])
            else:
                painter.drawEllipse(shape["rect"])
        for item in self.texts:
            if item.get("baked") or not item["text"]:
                continue
            painter.setPen(item["color"])
            painter.setFont(QFont(item.get("font") or self.font_family, item["size"]))
            painter.drawText(item["rect"], int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), item["text"])
        painter.end()
        return result


class EditPages(QWidget):
    saved = pyqtSignal(str)

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.pages: list[Path] = []
        self.blocks_by_page: dict[str, list[dict]] = {}
        self.dirty = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        self.heading = QLabel()
        self.heading.setObjectName("pageTitle")
        layout.addWidget(self.heading)
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        body = QHBoxLayout()
        self.page_list = QListWidget()
        self.page_list.setFixedWidth(120)
        body.addWidget(self.page_list)
        self.canvas = PageCanvas()
        scroll = QScrollArea()
        scroll.setWidgetResizable(False)
        scroll.setWidget(self.canvas)
        scroll.setObjectName("pageScroll")
        body.addWidget(scroll, 1)

        panel = QFrame()
        panel.setObjectName("toolPanel")
        panel.setFixedWidth(210)
        tools = QVBoxLayout(panel)
        tools.setContentsMargins(12, 12, 12, 12)
        tools.setSpacing(6)
        self.tools_title = QLabel()
        self.tools_title.setObjectName("toolPanelTitle")
        tools.addWidget(self.tools_title)
        self.tool_buttons: dict[str, QToolButton] = {}
        for key in ("select", "text", "pen", "eraser", "highlighter", "fill", "heal", "rect", "ellipse"):
            button = self._tool_button(key, checkable=True)
            button.clicked.connect(lambda _checked=False, name=key: self.set_tool(name))
            self.tool_buttons[key] = button
            tools.addWidget(button)
        self.delete_btn = self._tool_button("delete")
        self.undo_btn = self._tool_button("undo")
        self.redo_btn = self._tool_button("redo")
        self.color_btn = self._tool_button("color")
        self._refresh_color_button()
        for button in (self.delete_btn, self.undo_btn, self.redo_btn, self.color_btn):
            tools.addWidget(button)

        self.brush_label = QLabel()
        self.brush = QSpinBox()
        self.brush.setRange(1, 80)
        self.brush.setValue(8)
        self.brush.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.brush_slider = QSlider(Qt.Orientation.Horizontal)
        self.brush_slider.setRange(1, 80)
        self.brush_slider.setValue(8)
        self.font_label = QLabel()
        self.font_size = QSpinBox()
        self.font_size.setRange(10, 96)
        self.font_size.setValue(28)
        self.font_size.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.font_slider = QSlider(Qt.Orientation.Horizontal)
        self.font_slider.setRange(10, 96)
        self.font_slider.setValue(28)
        tools.addSpacing(8)
        tools.addWidget(self.brush_label)
        tools.addWidget(self.brush)
        tools.addWidget(self.brush_slider)
        tools.addWidget(self.font_label)
        tools.addWidget(self.font_size)
        tools.addWidget(self.font_slider)
        self.font_family_label = QLabel()
        self.font_combo = QComboBox()
        for item in FONTS:
            self.font_combo.addItem(item["label"], item["family"])
            self.font_combo.setItemData(self.font_combo.count() - 1, QFont(item["family"], 12), Qt.ItemDataRole.FontRole)
        tools.addWidget(self.font_family_label)
        tools.addWidget(self.font_combo)
        tools.addStretch(1)
        self.save_btn = QPushButton()
        self.save_btn.setObjectName("toolSave")
        self.save_btn.setIcon(tool_icon("save"))
        tools.addWidget(self.save_btn)
        body.addWidget(panel)
        layout.addLayout(body, 1)

        self.page_list.currentRowChanged.connect(self.show_page)
        self.brush.valueChanged.connect(self._brush_spin_changed)
        self.brush_slider.valueChanged.connect(self._brush_slider_changed)
        self.font_size.valueChanged.connect(self._font_spin_changed)
        self.font_slider.valueChanged.connect(self._font_slider_changed)
        self.font_combo.currentIndexChanged.connect(self._font_family_changed)
        self.delete_btn.clicked.connect(self.canvas.delete_selected)
        self.undo_btn.clicked.connect(self.canvas.undo)
        self.redo_btn.clicked.connect(self.canvas.redo)
        self.color_btn.clicked.connect(self.pick_color)
        self.save_btn.clicked.connect(self.save_page)
        self.canvas.changed.connect(self._mark_dirty)
        self.canvas.brush_changed.connect(self._brush_from_canvas)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.shortcut_objects: list[QShortcut] = []
        self.apply_shortcuts(self.window.settings.get("edit_shortcuts") or DEFAULTS["edit_shortcuts"])
        self.set_tool("select")
        self.retranslate()

    def _tool_button(self, kind: str, checkable: bool = False) -> QToolButton:
        button = QToolButton()
        button.setObjectName("editTool")
        button.setCheckable(checkable)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setIcon(tool_icon(kind))
        button.setIconSize(QSize(22, 22))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setMinimumHeight(36)
        return button

    def set_tool(self, name: str) -> None:
        self.canvas.tool = name
        if name == "highlighter" and self.canvas.color.name() == "#000000":
            self.canvas.color = QColor("#f6e27a")
            self._refresh_color_button()
        for key, button in self.tool_buttons.items():
            button.setChecked(key == name)
        self.canvas._refresh_cursor()
        self.canvas.update()

    def _sync_options(self) -> None:
        self.canvas.brush = self.brush.value()
        self.canvas.font_size = self.font_size.value()
        family = self.font_combo.currentData() if hasattr(self, "font_combo") else None
        self.canvas.font_family = family or self.window.settings.get("font_family") or FONTS[0]["family"]
        self.canvas._refresh_cursor()
        self.canvas.update()

    def _font_family_changed(self) -> None:
        family = self.font_combo.currentData() or FONTS[0]["family"]
        self.canvas.font_family = family
        if self.canvas.selected and self.canvas.selected[0] == "text":
            index = self.canvas.selected[1]
            item = self.canvas.texts[index]
            if not item.get("baked"):
                self.canvas.push_undo()
                item["font"] = family
                self.canvas.changed.emit()
        self.canvas.update()

    def _brush_spin_changed(self, value: int) -> None:
        self.brush_slider.blockSignals(True)
        self.brush_slider.setValue(value)
        self.brush_slider.blockSignals(False)
        self._sync_options()

    def _brush_slider_changed(self, value: int) -> None:
        self.brush.blockSignals(True)
        self.brush.setValue(value)
        self.brush.blockSignals(False)
        self._sync_options()

    def _font_spin_changed(self, value: int) -> None:
        self.font_slider.blockSignals(True)
        self.font_slider.setValue(value)
        self.font_slider.blockSignals(False)
        self._sync_options()

    def _font_slider_changed(self, value: int) -> None:
        self.font_size.blockSignals(True)
        self.font_size.setValue(value)
        self.font_size.blockSignals(False)
        self._sync_options()

    def _brush_from_canvas(self, value: int) -> None:
        self.brush.blockSignals(True)
        self.brush_slider.blockSignals(True)
        self.brush.setValue(value)
        self.brush_slider.setValue(value)
        self.brush.blockSignals(False)
        self.brush_slider.blockSignals(False)

    def change_brush(self, delta: int) -> None:
        self.brush.setValue(self.brush.value() + delta)

    def apply_shortcuts(self, mapping: dict) -> None:
        for shortcut in self.shortcut_objects:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self.shortcut_objects = []
        actions = {
            "select": lambda: self.set_tool("select"),
            "text": lambda: self.set_tool("text"),
            "pen": lambda: self.set_tool("pen"),
            "eraser": lambda: self.set_tool("eraser"),
            "highlighter": lambda: self.set_tool("highlighter"),
            "fill": lambda: self.set_tool("fill"),
            "heal": lambda: self.set_tool("heal"),
            "rect": lambda: self.set_tool("rect"),
            "ellipse": lambda: self.set_tool("ellipse"),
            "delete": self.canvas.delete_selected,
            "undo": self.canvas.undo,
            "redo": self.canvas.redo,
            "color": self.pick_color,
            "save": self.save_page,
            "brush_up": lambda: self.change_brush(1),
            "brush_down": lambda: self.change_brush(-1),
        }
        defaults = DEFAULTS["edit_shortcuts"]
        for key, callback in actions.items():
            sequence = str(mapping.get(key) or defaults.get(key) or "")
            if not sequence:
                continue
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)
            self.shortcut_objects.append(shortcut)

    def _refresh_color_button(self) -> None:
        self.color_btn.setIcon(tool_icon("color", self.canvas.color))

    def _mark_dirty(self) -> None:
        self.dirty = True

    def pick_color(self) -> None:
        color = QColorDialog.getColor(self.canvas.color, self, t("pick_color"))
        if color.isValid():
            self.canvas.color = color
            self._refresh_color_button()

    def set_pages(self, pages: list[Path], blocks_by_page: dict[str, list[dict]] | None = None) -> None:
        self.pages = list(pages)
        self.blocks_by_page = blocks_by_page or {}
        self.page_list.clear()
        for index, path in enumerate(self.pages, start=1):
            item = QListWidgetItem(f"{index:03d}")
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                item.setIcon(QIcon(pixmap.scaled(72, 100, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
            self.page_list.addItem(item)
        if self.pages:
            self.page_list.setCurrentRow(0)
        else:
            self.canvas.load_image(Path())

    def show_page(self, row: int) -> None:
        if row < 0 or row >= len(self.pages):
            return
        if self.dirty:
            self.save_page(silent=True)
        path = self.pages[row]
        self._sync_options()
        self.canvas.load_image(path, self.blocks_by_page.get(path.name) or self.blocks_by_page.get(path.stem))
        self.dirty = False

    def save_page(self, silent: bool = False) -> None:
        row = self.page_list.currentRow()
        if row < 0 or row >= len(self.pages) or self.canvas.image.isNull():
            return
        path = self.pages[row]
        result = self.canvas.render_result()
        result.save(str(path))
        self.dirty = False
        self.saved.emit(str(path))
        if not silent:
            self.window.status_message(t("page_saved"))

    def retranslate(self) -> None:
        self.heading.setText(t("nav_edit"))
        self.hint.setText(t("edit_hint"))
        self.tools_title.setText(t("tools_title"))
        labels = {
            "select": "tool_select",
            "text": "tool_text",
            "pen": "tool_draw",
            "eraser": "tool_erase",
            "highlighter": "tool_highlight",
            "fill": "tool_fill",
            "heal": "tool_clean",
            "rect": "tool_rect",
            "ellipse": "tool_ellipse",
        }
        for key, text_key in labels.items():
            self.tool_buttons[key].setText(t(text_key))
            self.tool_buttons[key].setToolTip(t(text_key))
        self.delete_btn.setText(t("tool_delete"))
        self.undo_btn.setText(t("undo"))
        self.redo_btn.setText(t("redo"))
        self.color_btn.setText(t("pick_color"))
        self._refresh_color_button()
        self.save_btn.setText(t("save_page"))
        self.brush_label.setText(t("brush_size"))
        self.brush.setToolTip(t("brush_drag_hint"))
        self.brush_label.setToolTip(t("brush_drag_hint"))
        self.brush_slider.setToolTip(t("brush_drag_hint"))
        self.font_label.setText(t("font_size"))
        self.font_slider.setToolTip(t("font_size"))
        self.font_family_label.setText(t("font"))
        current = self.font_combo.currentData() or self.window.settings.get("font_family") or FONTS[0]["family"]
        index = self.font_combo.findData(current)
        self.font_combo.blockSignals(True)
        self.font_combo.setCurrentIndex(max(0, index))
        self.font_combo.blockSignals(False)
        self.apply_shortcuts(self.window.settings.get("edit_shortcuts") or DEFAULTS["edit_shortcuts"])
