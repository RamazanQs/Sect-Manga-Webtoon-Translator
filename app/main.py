from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt6.QtCore import QSize, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QDragEnterEvent, QDropEvent, QFont, QFontDatabase, QIcon, QKeySequence, QMouseEvent, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from editor import EditPages
from export import result_images
from fonts import FONTS
from i18n import UI_LANGS, language_label, set_language, stage_label, t
from pdf_extract import copy_images, extract_pdf, list_images
from pipeline import (
    LANGUAGES,
    export_outputs,
    parse_glossary,
    engine_ready,
    prepare_project,
    run_ballonstranslator,
    safe_name,
    start_engine,
    stop_engine,
    write_bt_config,
)
from settings import APP_DIR, DEFAULTS, USER_DIR, load_settings, save_settings
from translate_fallback import fill_empty_translations

CACHE_DIR = USER_DIR / "onbellek"
SAMPLE_TEXT = "Gözleri sanki zor zamanlar geçirmiş gibi.\nÇĞİÖŞÜ çğıöşü  Webtoon"


def register_fonts() -> None:
    for item in FONTS:
        path = Path(item["file"])
        if path.exists():
            QFontDatabase.addApplicationFont(str(path))


def checkbox_tick_url() -> str:
    USER_DIR.mkdir(parents=True, exist_ok=True)
    path = USER_DIR / "check-tick.png"
    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#6d5efc"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawLine(3, 8, 7, 12)
    painter.drawLine(7, 12, 13, 4)
    painter.end()
    pix.save(str(path))
    return path.resolve().as_posix()


def collect_pages(inputs: list[Path], out_dir: Path) -> list[Path]:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    sources: list[Path] = []
    staging = out_dir / "_kaynak"
    for item in inputs:
        if item.suffix.lower() == ".pdf":
            part = staging / safe_folder(item.stem)
            sources.extend(extract_pdf(item, part))
        elif item.is_dir():
            sources.extend(list_images(item))
        elif item.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
            sources.append(item)
    if not sources:
        return []
    return copy_images(sources, out_dir, keep_order=True)


def safe_folder(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in name).strip()
    return cleaned or "pdf"


def trash_icon() -> QIcon:
    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#ff4d4d"), 1.6))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(4, 5, 8, 8)
    painter.drawLine(3, 5, 13, 5)
    painter.drawLine(6, 3, 10, 3)
    painter.drawLine(7, 7, 7, 11)
    painter.drawLine(9, 7, 9, 11)
    painter.end()
    return QIcon(pix)


class PageThumb(QWidget):
    page_clicked = pyqtSignal(int)
    number_clicked = pyqtSignal(int)
    number_edited = pyqtSignal(int)
    delete_clicked = pyqtSignal(int)

    def __init__(self, index: int, path: Path):
        super().__init__()
        self.index = index
        self.setObjectName("pageThumb")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 10)
        layout.setSpacing(10)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setFixedSize(84, 100)
        pixmap = QPixmap(str(path))
        if not pixmap.isNull():
            self.image.setPixmap(pixmap.scaled(84, 100, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.number = QLabel(f"{index + 1:03d}")
        self.number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.number.setObjectName("pageNumber")
        self.number.setFixedHeight(24)
        layout.addWidget(self.image)
        layout.addWidget(self.number)
        self.image.mousePressEvent = self._image_press  # type: ignore[method-assign]
        self.number.mousePressEvent = self._number_press  # type: ignore[method-assign]
        self.delete_btn = QPushButton(self)
        self.delete_btn.setObjectName("thumbDelete")
        self.delete_btn.setIcon(trash_icon())
        self.delete_btn.setIconSize(QSize(14, 14))
        self.delete_btn.setFixedSize(18, 18)
        self.delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_btn.setToolTip(t("delete_page"))
        self.delete_btn.clicked.connect(lambda: self.delete_clicked.emit(self.index))
        self.delete_btn.hide()
        self.delete_btn.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.delete_btn.move(max(0, self.width() - 22), 4)

    def _image_press(self, event: QMouseEvent) -> None:
        self.page_clicked.emit(self.index)

    def _number_press(self, event: QMouseEvent) -> None:
        self.number_edited.emit(self.index)

    def set_selected(self, selected: bool, number_selected: bool) -> None:
        self.delete_btn.setVisible(selected)
        self.delete_btn.raise_()
        self.setStyleSheet(
            "#pageThumb { border: 3px solid #6d5efc; border-radius: 10px; background: transparent; }"
            if selected
            else "#pageThumb { border: 3px solid transparent; border-radius: 10px; background: transparent; }"
        )
        self.image.setStyleSheet("border: 0; background: transparent;")
        show_number_box = selected or number_selected
        self.number.setStyleSheet(
            "background: transparent; color: #eef2ff; border: 2px solid #ffffff; border-radius: 4px; padding: 2px 6px;"
            if show_number_box
            else "background: transparent; color: #eef2ff; border: 2px solid transparent; padding: 2px 6px;"
        )


def glossary_file(settings: dict, chapter: Path) -> Path | None:
    glossary_path = settings.get("glossary_path") or ""
    if not glossary_path:
        return None
    entries = parse_glossary(Path(glossary_path))
    if not entries:
        return None
    path = chapter / "sozluk.json"
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


class PageLoader(QThread):
    loaded = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, inputs: list[Path], out_dir: Path):
        super().__init__()
        self.inputs = inputs
        self.out_dir = out_dir

    def run(self) -> None:
        try:
            pages = collect_pages(self.inputs, self.out_dir)
            if not pages:
                raise RuntimeError(t("no_pages_in_files"))
            self.loaded.emit([str(path) for path in pages])
        except Exception as exc:
            self.failed.emit(str(exc))


class Worker(QThread):
    logged = pyqtSignal(str)
    progressed = pyqtSignal(str, int, int)
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, settings: dict, pages: list[Path], title: str):
        super().__init__()
        self.settings = settings
        self.pages = pages
        self.title = title

    def run(self) -> None:
        try:
            chapter = Path(self.settings["output_dir"]) / safe_name(self.title)
            chapter.mkdir(parents=True, exist_ok=True)
            project = prepare_project([], chapter, self.logged.emit, pages=self.pages)
            glossary_json = glossary_file(self.settings, chapter)
            config_path = chapter / "ballons_config.json"
            write_bt_config(self.settings, config_path, glossary_json)
            run_ballonstranslator(self.settings, project, config_path, self.logged.emit, self.progressed.emit)
            if fill_empty_translations(project, self.settings, self.logged.emit):
                render_config = chapter / "ballons_render.json"
                write_bt_config(self.settings, render_config, glossary_json, render_only=True)
                self.logged.emit(t("rerender"))
                run_ballonstranslator(self.settings, project, render_config, self.logged.emit, self.progressed.emit)
            export_outputs(self.settings, chapter, project, safe_name(self.title), self.logged.emit)
            self.finished_ok.emit(str(chapter))
        except Exception as exc:
            self.failed.emit(f"{exc}\n{traceback.format_exc()}")


class QueueWorker(QThread):
    logged = pyqtSignal(str)
    progressed = pyqtSignal(str, int, int)
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, settings: dict, jobs: list[dict]):
        super().__init__()
        self.settings = settings
        self.jobs = jobs

    def run(self) -> None:
        try:
            last = ""
            total = len(self.jobs)
            for index, job in enumerate(self.jobs, start=1):
                self.logged.emit(t("queue_progress", current=index, total=total, name=job["title"]))
                worker = Worker(self.settings, job["pages"], job["title"])
                worker.logged.connect(self.logged.emit)
                worker.progressed.connect(self.progressed.emit)
                chapter = {"path": "", "error": ""}

                def ok(path: str, bucket=chapter) -> None:
                    bucket["path"] = path

                def bad(message: str, bucket=chapter) -> None:
                    bucket["error"] = message

                worker.finished_ok.connect(ok)
                worker.failed.connect(bad)
                worker.run()
                if chapter["error"]:
                    raise RuntimeError(chapter["error"])
                last = chapter["path"]
                job["chapter"] = last
            self.finished_ok.emit(last)
        except Exception as exc:
            self.failed.emit(f"{exc}\n{traceback.format_exc()}")


class PreviewWorker(QThread):
    logged = pyqtSignal(str)
    progressed = pyqtSignal(str, int, int)
    finished_ok = pyqtSignal(str, str, int)
    failed = pyqtSignal(str)

    def __init__(self, settings: dict, page: Path, page_index: int):
        super().__init__()
        self.settings = settings
        self.page = page
        self.page_index = page_index

    def run(self) -> None:
        try:
            preview_root = CACHE_DIR / "onizleme"
            if preview_root.exists():
                shutil.rmtree(preview_root)
            project = preview_root / "proje"
            project.mkdir(parents=True)
            copied = copy_images([self.page], project)
            self.logged.emit(t("preview_page", page=self.page_index + 1))
            glossary_json = glossary_file(self.settings, preview_root)
            config_path = preview_root / "ballons_config.json"
            write_bt_config(self.settings, config_path, glossary_json)
            run_ballonstranslator(self.settings, project, config_path, self.logged.emit, self.progressed.emit)
            if fill_empty_translations(project, self.settings, self.logged.emit):
                render_config = preview_root / "ballons_render.json"
                write_bt_config(self.settings, render_config, glossary_json, render_only=True)
                run_ballonstranslator(self.settings, project, render_config, self.logged.emit, self.progressed.emit)
            results = result_images(project)
            if not results:
                raise RuntimeError(t("preview_missing"))
            self.finished_ok.emit(str(copied[0]), str(results[0]), self.page_index)
        except Exception as exc:
            self.failed.emit(f"{exc}\n{traceback.format_exc()}")


class SettingsPage(QWidget):
    saved = pyqtSignal()

    def __init__(self, settings: dict, window: "MainWindow"):
        super().__init__()
        self.settings = settings
        self.window = window
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 24)
        outer.setSpacing(16)

        self.heading = QLabel()
        self.heading.setObjectName("pageTitle")
        outer.addWidget(self.heading)

        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setAutoFillBackground(False)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setSpacing(16)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        layout.addWidget(self._language_card())
        layout.addWidget(self._translator_card())
        layout.addWidget(self._font_card())
        layout.addWidget(self._edit_card())
        layout.addWidget(self._output_card())
        layout.addStretch(1)

        self.save_btn = QPushButton()
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save)
        outer.addWidget(self.save_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.retranslate()

    def _card(self, title_key: str) -> tuple[QFrame, QVBoxLayout, QLabel]:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        label = QLabel()
        label.setObjectName("cardTitle")
        label.setProperty("title_key", title_key)
        layout.addWidget(label)
        return card, layout, label

    def _language_card(self) -> QFrame:
        card, layout, self.language_title = self._card("language")
        form = QFormLayout()
        self.ui_lang = QComboBox()
        for code, label in UI_LANGS:
            self.ui_lang.addItem(label, code)
        self._select_data(self.ui_lang, self.settings.get("ui_lang") or "en")
        self.ui_lang.currentIndexChanged.connect(self._change_ui_lang)
        self.source = QComboBox()
        self.target = QComboBox()
        for _label, value in LANGUAGES:
            self.source.addItem(language_label(value), value)
            self.target.addItem(language_label(value), value)
        self._select_data(self.source, self.settings["source_lang"])
        self._select_data(self.target, self.settings["target_lang"])
        self.ui_lang_label = QLabel()
        self.source_label = QLabel()
        self.target_label = QLabel()
        form.addRow(self.ui_lang_label, self.ui_lang)
        form.addRow(self.source_label, self.source)
        form.addRow(self.target_label, self.target)
        layout.addLayout(form)
        return card

    def _translator_card(self) -> QFrame:
        card, layout, self.translator_title = self._card("translator")
        form = QFormLayout()
        self.translator = QComboBox()
        self.translator.addItem("Yandex", "yandex")
        self.translator.addItem("Google", "google")
        self.translator.addItem("ChatGPT", "chatgpt")
        self.translator.addItem("Gemini", "gemini")
        self._select_data(self.translator, self.settings["translator"])
        self.yandex_key = QLineEdit(self.settings["yandex_api_key"])
        self.openai_key = QLineEdit(self.settings["openai_api_key"])
        self.openai_model = QLineEdit(self.settings["openai_model"])
        self.gemini_key = QLineEdit(self.settings["gemini_api_key"])
        self.gemini_model = QLineEdit(self.settings["gemini_model"])
        for field in (self.yandex_key, self.openai_key, self.gemini_key):
            field.setEchoMode(QLineEdit.EchoMode.Password)
        self.glossary = QLineEdit(self.settings["glossary_path"])
        self.translator_label = QLabel()
        self.yandex_key_label = QLabel()
        self.openai_key_label = QLabel()
        self.openai_model_label = QLabel()
        self.gemini_key_label = QLabel()
        self.gemini_model_label = QLabel()
        self.glossary_label = QLabel()
        form.addRow(self.translator_label, self.translator)
        form.addRow(self.yandex_key_label, self._browse_row(self.yandex_key, None))
        self.yandex_note = QLabel()
        self.yandex_note.setWordWrap(True)
        self.yandex_note.setObjectName("hint")
        form.addRow(self.yandex_note)
        form.addRow(self.openai_key_label, self.openai_key)
        form.addRow(self.openai_model_label, self.openai_model)
        form.addRow(self.gemini_key_label, self.gemini_key)
        form.addRow(self.gemini_model_label, self.gemini_model)
        self.glossary_button = QPushButton()
        form.addRow(self.glossary_label, self._browse_row(self.glossary, self._pick_glossary, self.glossary_button))
        layout.addLayout(form)
        self.llm_context = QCheckBox()
        self.llm_context.setChecked(self.settings["llm_context"])
        layout.addWidget(self.llm_context)
        return card

    def _font_card(self) -> QFrame:
        card, layout, self.font_title = self._card("font")
        self.font_hint = QLabel()
        self.font_hint.setWordWrap(True)
        self.font_hint.setObjectName("hint")
        layout.addWidget(self.font_hint)
        self.font_list = QListWidget()
        self.font_list.setMinimumHeight(280)
        self.font_list.setMaximumHeight(320)
        current = self.settings.get("font_family") or "Comic Neue"
        selected_row = 0
        for index, item in enumerate(FONTS):
            row = QListWidgetItem(item["label"])
            row.setData(Qt.ItemDataRole.UserRole, item["family"])
            row.setFont(QFont(item["family"], 16))
            self.font_list.addItem(row)
            if item["family"] == current:
                selected_row = index
        self.font_list.setCurrentRow(selected_row)
        self.font_preview = QLabel(SAMPLE_TEXT)
        self.font_preview.setObjectName("fontPreview")
        self.font_preview.setWordWrap(True)
        self.font_preview.setMinimumHeight(160)
        self.font_list.currentItemChanged.connect(self._update_font_preview)
        row = QHBoxLayout()
        row.addWidget(self.font_list, 1)
        row.addWidget(self.font_preview, 1)
        layout.addLayout(row)
        self._update_font_preview()
        return card

    def _edit_card(self) -> QFrame:
        card, layout, self.edit_title = self._card("page_edit")
        self.shortcut_hint = QLabel()
        self.shortcut_hint.setWordWrap(True)
        self.shortcut_hint.setObjectName("hint")
        layout.addWidget(self.shortcut_hint)
        form = QFormLayout()
        self.shortcut_edits: dict[str, QKeySequenceEdit] = {}
        self.shortcut_labels: dict[str, QLabel] = {}
        saved = self.settings.get("edit_shortcuts") or DEFAULTS["edit_shortcuts"]
        for key in DEFAULTS["edit_shortcuts"]:
            label = QLabel()
            edit = QKeySequenceEdit(QKeySequence(str(saved.get(key) or DEFAULTS["edit_shortcuts"][key])))
            self.shortcut_labels[key] = label
            self.shortcut_edits[key] = edit
            form.addRow(label, edit)
        layout.addLayout(form)
        return card

    def _output_card(self) -> QFrame:
        card, layout, self.output_title = self._card("output_engine")
        form = QFormLayout()
        self.output = QLineEdit(self.settings["output_dir"])
        self.output_label = QLabel()
        self.output_button = QPushButton()
        form.addRow(self.output_label, self._browse_row(self.output, self._pick_output, self.output_button))
        layout.addLayout(form)
        self.make_pdf = QCheckBox()
        self.make_html = QCheckBox()
        self.open_reader = QCheckBox()
        self.use_gpu = QCheckBox()
        self.make_pdf.setChecked(self.settings["make_pdf"])
        self.make_html.setChecked(self.settings["make_html"])
        self.open_reader.setChecked(self.settings["open_reader"])
        self.use_gpu.setChecked(self.settings["use_gpu"])
        for box in (self.make_pdf, self.make_html, self.open_reader, self.use_gpu):
            layout.addWidget(box)

        self.bt_status = QLabel()
        self.bt_status.setWordWrap(True)
        self.bt_status.setObjectName("hint")
        layout.addWidget(self.bt_status)
        self._refresh_bt_status()
        return card

    def _refresh_bt_status(self) -> None:
        if engine_ready():
            self.bt_status.setText(t("engine_ok"))
        else:
            self.bt_status.setText(t("engine_folder"))

    def _browse_row(self, field: QLineEdit, callback, button: QPushButton | None = None) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(field)
        if callback:
            if button is None:
                button = QPushButton()
            button.clicked.connect(callback)
            layout.addWidget(button)
        return row

    def _select_data(self, combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        combo.setCurrentIndex(max(0, index))

    def _update_font_preview(self) -> None:
        item = self.font_list.currentItem()
        family = item.data(Qt.ItemDataRole.UserRole) if item else "Comic Neue"
        self.font_preview.setFont(QFont(family, 20))
        self.font_preview.setStyleSheet(
            f"font-family: '{family}'; font-size: 22px; background: #10162a; border: 1px solid #33406a; border-radius: 12px; padding: 12px;"
        )
        self.font_preview.setText(f"{item.text() if item else family}\n{SAMPLE_TEXT}")

    def _pick_glossary(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, t("glossary_dialog"), "", t("glossary_filter"))
        if path:
            self.glossary.setText(path)

    def _pick_output(self) -> None:
        path = QFileDialog.getExistingDirectory(self, t("output_dir"), self.output.text())
        if path:
            self.output.setText(path)

    def selected_font(self) -> str:
        item = self.font_list.currentItem()
        if item:
            return str(item.data(Qt.ItemDataRole.UserRole))
        return "Comic Neue"

    def _change_ui_lang(self) -> None:
        code = self.ui_lang.currentData()
        if not code or code == self.settings.get("ui_lang"):
            return
        self.settings["ui_lang"] = code
        set_language(code)
        save_settings(self.settings)
        self.window.retranslate()

    def retranslate(self) -> None:
        self.heading.setText(t("settings"))
        self.language_title.setText(t("language"))
        self.translator_title.setText(t("translator"))
        self.font_title.setText(t("font"))
        self.edit_title.setText(t("page_edit"))
        self.shortcut_hint.setText(t("shortcut_hint"))
        shortcut_names = {
            "select": "tool_select",
            "text": "tool_text",
            "pen": "tool_draw",
            "eraser": "tool_erase",
            "highlighter": "tool_highlight",
            "heal": "tool_clean",
            "rect": "tool_rect",
            "ellipse": "tool_ellipse",
            "fill": "tool_fill",
            "delete": "tool_delete",
            "undo": "undo",
            "redo": "redo",
            "color": "pick_color",
            "save": "save_page",
            "brush_up": "brush_up",
            "brush_down": "brush_down",
        }
        for key, text_key in shortcut_names.items():
            self.shortcut_labels[key].setText(t(text_key))
        self.output_title.setText(t("output_engine"))
        self.ui_lang_label.setText(t("ui_language"))
        self.source_label.setText(t("source_lang"))
        self.target_label.setText(t("target_lang"))
        self.translator_label.setText(t("translator"))
        self.yandex_key_label.setText(t("yandex_key"))
        self.openai_key_label.setText(t("chatgpt_api"))
        self.openai_model_label.setText(t("chatgpt_model"))
        self.gemini_key_label.setText(t("gemini_api"))
        self.gemini_model_label.setText(t("gemini_model"))
        self.glossary_label.setText(t("glossary"))
        self.output_label.setText(t("output_dir"))
        self.yandex_note.setText(t("yandex_note"))
        self.font_hint.setText(t("font_hint"))
        self.llm_context.setText(t("llm_context"))
        self.make_pdf.setText(t("make_pdf"))
        self.make_html.setText(t("make_html"))
        self.open_reader.setText(t("open_reader"))
        self.use_gpu.setText(t("use_gpu"))
        self.glossary_button.setText(t("choose"))
        self.output_button.setText(t("choose"))
        self.save_btn.setText(t("save_settings"))
        source_value = self.source.currentData()
        target_value = self.target.currentData()
        self.source.blockSignals(True)
        self.target.blockSignals(True)
        for index in range(self.source.count()):
            value = self.source.itemData(index)
            self.source.setItemText(index, language_label(value))
            self.target.setItemText(index, language_label(value))
        self._select_data(self.source, source_value)
        self._select_data(self.target, target_value)
        self.source.blockSignals(False)
        self.target.blockSignals(False)
        self._refresh_bt_status()

    def save(self) -> None:
        self.settings.update(
            {
                "ui_lang": self.ui_lang.currentData(),
                "source_lang": self.source.currentData(),
                "target_lang": self.target.currentData(),
                "translator": self.translator.currentData(),
                "yandex_api_key": self.yandex_key.text().strip(),
                "openai_api_key": self.openai_key.text().strip(),
                "openai_model": self.openai_model.text().strip(),
                "gemini_api_key": self.gemini_key.text().strip(),
                "gemini_model": self.gemini_model.text().strip(),
                "glossary_path": self.glossary.text().strip(),
                "font_family": self.selected_font(),
                "output_dir": self.output.text().strip(),
                "make_pdf": self.make_pdf.isChecked(),
                "make_html": self.make_html.isChecked(),
                "open_reader": self.open_reader.isChecked(),
                "use_gpu": self.use_gpu.isChecked(),
                "llm_context": self.llm_context.isChecked(),
                "edit_shortcuts": {
                    key: edit.keySequence().toString() or DEFAULTS["edit_shortcuts"][key]
                    for key, edit in self.shortcut_edits.items()
                },
            }
        )
        set_language(self.settings["ui_lang"])
        save_settings(self.settings)
        self.saved.emit()
        self.window.retranslate()
        QMessageBox.information(self, t("saved"), t("settings_saved"))


class TranslatePage(QWidget):
    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.window = window
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)

        self.heading = QLabel()
        self.heading.setObjectName("pageTitle")
        layout.addWidget(self.heading)
        self.subtitle = QLabel()
        self.subtitle.setObjectName("hint")
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)

        buttons = QHBoxLayout()
        self.pdf_btn = QPushButton()
        self.image_btn = QPushButton()
        self.folder_btn = QPushButton()
        self.queue_add_btn = QPushButton()
        for button in (self.pdf_btn, self.image_btn, self.folder_btn, self.queue_add_btn):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.queue_panel = QWidget()
        queue_row = QHBoxLayout(self.queue_panel)
        queue_row.setContentsMargins(0, 0, 0, 0)
        self.queue_label = QLabel()
        self.queue_label.setMinimumWidth(52)
        self.queue_list = QListWidget()
        self.queue_list.setMaximumHeight(88)
        self.queue_remove_btn = QPushButton()
        self.queue_up_btn = QPushButton()
        self.queue_down_btn = QPushButton()
        queue_row.addWidget(self.queue_label)
        queue_row.addWidget(self.queue_list, 1)
        queue_row.addWidget(self.queue_remove_btn)
        queue_row.addWidget(self.queue_up_btn)
        queue_row.addWidget(self.queue_down_btn)
        self.queue_panel.hide()
        layout.addWidget(self.queue_panel)

        self.summary = QLabel()
        layout.addWidget(self.summary)

        self.thumbs = QListWidget()
        self.thumbs.setViewMode(QListWidget.ViewMode.IconMode)
        self.thumbs.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.thumbs.setMovement(QListWidget.Movement.Static)
        self.thumbs.setMaximumHeight(188)
        self.thumbs.setSpacing(8)
        self.thumbs.setIconSize(QSize(84, 118))
        self.thumbs.setObjectName("pageThumbs")
        layout.addWidget(self.thumbs)

        compare = QHBoxLayout()
        self.original_view = self._image_panel()
        self.result_view = self._image_panel()
        compare.addWidget(self.original_view["frame"], 1)
        compare.addWidget(self.result_view["frame"], 1)
        layout.addLayout(compare, 1)

        actions = QHBoxLayout()
        self.preview_btn = QPushButton()
        self.start_btn = QPushButton()
        self.start_btn.setObjectName("primary")
        actions.addWidget(self.preview_btn)
        actions.addWidget(self.start_btn)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(True)
        self.progress.setFormat("%p%")
        self.progress.setFixedHeight(22)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.stage = QLabel("")
        self.stage.hide()
        layout.addWidget(self.stage)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(160)
        self.log.hide()
        layout.addWidget(self.log)
        self.log_btn = QPushButton()
        self.log_btn.setMinimumWidth(140)
        self.log_btn.clicked.connect(self.toggle_log)
        layout.addWidget(self.log_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self.pdf_btn.clicked.connect(self.window.pick_pdf)
        self.image_btn.clicked.connect(self.window.pick_images)
        self.folder_btn.clicked.connect(self.window.pick_folder)
        self.queue_add_btn.clicked.connect(self.window.add_pdfs_to_queue)
        self.queue_remove_btn.clicked.connect(self.window.remove_queue_item)
        self.queue_up_btn.clicked.connect(lambda: self.window.move_queue_item(-1))
        self.queue_down_btn.clicked.connect(lambda: self.window.move_queue_item(1))
        self.queue_list.currentRowChanged.connect(self.window.select_queue_item)
        self.preview_btn.clicked.connect(self.window.start_preview)
        self.start_btn.clicked.connect(self.window.start)
        self.thumbs.currentRowChanged.connect(self.window.show_page)
        self.retranslate()
        self.summary.setText(t("no_file"))
        self.show_pixmap(self.original_view, None, t("no_page"))
        self.show_pixmap(self.result_view, None, t("no_page"))

    def _image_panel(self) -> dict:
        frame = QFrame()
        frame.setObjectName("card")
        layout = QVBoxLayout(frame)
        label = QLabel()
        label.setObjectName("cardTitle")
        image = QLabel()
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image.setMinimumHeight(240)
        image.setObjectName("pageImage")
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setWidget(image)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(label)
        layout.addWidget(scroll, 1)
        return {"frame": frame, "image": image, "title": label, "scroll": scroll, "path": ""}

    def set_busy(self, busy: bool) -> None:
        for button in (
            self.pdf_btn,
            self.image_btn,
            self.folder_btn,
            self.queue_add_btn,
            self.queue_remove_btn,
            self.queue_up_btn,
            self.queue_down_btn,
            self.preview_btn,
            self.start_btn,
        ):
            button.setEnabled(not busy)
        self.progress.setVisible(busy)
        self.stage.setVisible(busy)
        if busy:
            self.progress.setValue(0)

    def toggle_log(self) -> None:
        visible = self.log.isHidden()
        self.log.setVisible(visible)
        self.log_btn.setText(t("hide_errors") if visible else t("errors"))

    def show_log(self) -> None:
        self.log.show()
        self.log_btn.setText(t("hide_errors"))

    def show_pixmap(self, panel: dict, path: str | None, empty: str) -> None:
        panel["path"] = path or ""
        if not path:
            panel["image"].setPixmap(QPixmap())
            panel["image"].setText(empty)
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            panel["image"].setText(t("page_failed"))
            return
        area = panel["scroll"].viewport().size()
        target = QSize(max(1, area.width() - 12), max(1, area.height() - 12))
        panel["image"].setText("")
        panel["image"].setPixmap(
            pixmap.scaled(target, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )

    def refresh_images(self) -> None:
        for panel in (self.original_view, self.result_view):
            if panel["path"]:
                self.show_pixmap(panel, panel["path"], "")

    def retranslate(self) -> None:
        self.heading.setText(t("nav_translate"))
        self.subtitle.setText(t("translate_hint"))
        self.pdf_btn.setText(t("pick_pdf"))
        self.image_btn.setText(t("pick_images"))
        self.folder_btn.setText(t("pick_folder"))
        self.queue_add_btn.setText(t("queue_add"))
        self.queue_label.setText(t("queue"))
        self.queue_remove_btn.setText(t("queue_remove"))
        self.queue_up_btn.setText(t("queue_up"))
        self.queue_down_btn.setText(t("queue_down"))
        self.preview_btn.setText(t("preview"))
        self.window.refresh_queue_list()
        self.start_btn.setText(t("translate_save"))
        self.original_view["title"].setText(t("preview"))
        self.result_view["title"].setText(t("translation"))
        self.log_btn.setText(t("hide_errors") if not self.log.isHidden() else t("errors"))
        if not self.original_view["path"]:
            if self.window.pages:
                self.original_view["image"].setText(t("no_page"))
            elif self.window.inputs:
                self.original_view["image"].setText(t("pages_loading"))
            else:
                self.original_view["image"].setText(t("no_page"))
        if not self.result_view["path"]:
            if self.window.pages:
                self.result_view["image"].setText(t("no_preview_page"))
            elif self.window.inputs:
                self.result_view["image"].setText(t("no_preview_yet"))
            else:
                self.result_view["image"].setText(t("no_page"))


class MainWindow(QMainWindow):
    engine_status = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        set_language(self.settings["ui_lang"])
        self.inputs: list[Path] = []
        self.pages: list[Path] = []
        self.queue: list[dict] = []
        self.queue_index = -1
        self.number_row = -1
        self.last_chapter = ""
        self.worker: Worker | None = None
        self.queue_worker: QueueWorker | None = None
        self.preview_worker: PreviewWorker | None = None
        self.loader: PageLoader | None = None
        self.preview_original = ""
        self.preview_result = ""
        self.preview_row = -1
        self.engine_key = "engine_ready" if engine_ready() else "engine_absent"
        icon_path = APP_DIR / "assets" / "logo.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1560, 980)
        self.setAcceptDrops(True)

        root = QWidget()
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(240)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(18, 24, 18, 24)
        brand = QLabel("Webtoon\nÇeviri")
        brand.setObjectName("brand")
        side.addWidget(brand)
        self.nav_translate = QPushButton()
        self.nav_edit = QPushButton()
        self.nav_settings = QPushButton()
        self.nav_translate.setObjectName("navActive")
        self.nav_edit.setObjectName("nav")
        self.nav_settings.setObjectName("nav")
        self.nav_translate.clicked.connect(lambda: self.show_page_index(0))
        self.nav_edit.clicked.connect(lambda: self.show_page_index(1))
        self.nav_settings.clicked.connect(lambda: self.show_page_index(2))
        side.addWidget(self.nav_translate)
        side.addWidget(self.nav_edit)
        side.addWidget(self.nav_settings)
        side.addStretch(1)
        self.engine = QLabel()
        self.engine.setWordWrap(True)
        self.engine.setObjectName("hint")
        side.addWidget(self.engine)
        shell.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.translate_page = TranslatePage(self)
        self.edit_page = EditPages(self)
        self.settings_page = SettingsPage(self.settings, self)
        self.settings_page.saved.connect(self.reload_settings)
        self.edit_page.saved.connect(self.on_edit_saved)
        self.stack.addWidget(self.translate_page)
        self.stack.addWidget(self.edit_page)
        self.stack.addWidget(self.settings_page)
        shell.addWidget(self.stack, 1)
        self.apply_style()
        self.engine_status.connect(self._set_engine_status)
        self.retranslate()
        self.warm_engine()

    def apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QStackedWidget { background: #0b1020; color: #eef2ff; font-size: 14px; font-family: Segoe UI; }
            QWidget { background: transparent; color: #eef2ff; font-size: 14px; font-family: Segoe UI; }
            #sidebar { background: #080c18; border-right: 1px solid #1c2544; }
            #brand { font-size: 26px; font-weight: 700; color: #f7f8ff; padding-bottom: 18px; }
            #pageTitle { font-size: 28px; font-weight: 700; color: #f7f8ff; }
            #card { background: #151b31; border: 1px solid #2c3864; border-radius: 16px; }
            #cardTitle { font-size: 16px; font-weight: 600; background: transparent; color: #dfe6ff; }
            #hint { color: #9aabcc; background: transparent; }
            #fontPreview { background: #10162a; border: 1px solid #33406a; border-radius: 12px; padding: 12px; }
            #pageImage { background: #151b31; border: 0; }
            #pageScroll, #settingsScroll { background: transparent; border: 0; }
            #settingsScroll > QWidget > QWidget { background: transparent; }
            QPushButton { background: #232c4a; color: white; border: 0; border-radius: 12px; padding: 9px 14px; }
            QPushButton:hover { background: #2d3860; }
            QPushButton:disabled { background: #242a3d; color: #7d879c; }
            QPushButton#primary, QPushButton#navActive { background: #6d5efc; }
            QPushButton#primary:hover, QPushButton#navActive:hover { background: #7d70ff; }
            QPushButton#nav { background: transparent; text-align: left; padding: 10px 12px; }
            #toolPanel { background: #10162a; border: 1px solid #3a476e; border-radius: 14px; }
            #toolPanelTitle { color: #c9d4f5; font-size: 12px; font-weight: 700; letter-spacing: 1px; padding: 2px 4px 6px 4px; }
            QToolButton#editTool {
                background: #1a2238; color: #eef2ff; border: 1px solid #3d4b73; border-radius: 8px;
                padding: 6px 8px; text-align: left;
            }
            QToolButton#editTool:hover { background: #243056; border-color: #6d7eae; }
            QToolButton#editTool:checked { background: #2a3358; border: 1px solid #9b93ff; color: #ffffff; }
            QPushButton#toolSave {
                background: #1f6f5b; color: white; border: 1px solid #3d9a82; border-radius: 8px; padding: 8px 10px;
            }
            QPushButton#toolSave:hover { background: #25856d; }
            QListWidget, QTextEdit, QLineEdit, QComboBox, QSpinBox, QKeySequenceEdit {
                background: #10162a; color: #eef2ff; border: 1px solid #33406a; border-radius: 12px;
            }
            QSpinBox, QKeySequenceEdit { padding: 4px 8px; }
            QSpinBox::up-button, QSpinBox::down-button { width: 0; height: 0; border: 0; }
            #pageThumb { background: transparent; }
            QLineEdit, QComboBox { padding: 6px 10px; }
            QComboBox::drop-down { border: 0; background: transparent; width: 28px; }
            QLabel, QCheckBox { background: transparent; }
            QListWidget::item { padding: 6px; }
            QListWidget::item:selected { background: #6d5efc; }
            QListWidget#pageThumbs::item { padding: 2px; }
            QListWidget#pageThumbs::item:selected { background: transparent; }
            QSlider::groove:horizontal { height: 6px; background: #2a3358; border-radius: 3px; }
            QSlider::handle:horizontal {
                width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; background: #eef2ff;
            }
            QSlider::sub-page:horizontal { background: #6d5efc; border-radius: 3px; }
            #pageNumber { color: #eef2ff; }
            QPushButton#thumbDelete {
                background: #3a1218; border: 1px solid #ff4d4d; border-radius: 4px; padding: 0;
            }
            QPushButton#thumbDelete:hover { background: #5a1820; }
            QProgressBar {
                background: #1a2240; border: 1px solid #6d5efc; border-radius: 11px;
                text-align: center; color: #ffffff; height: 22px; font-weight: 600;
            }
            QProgressBar::chunk { background: #6d5efc; border-radius: 10px; }
            QCheckBox { spacing: 8px; }
            QCheckBox::indicator {
                width: 16px; height: 16px;
                border: 2px solid #6d5efc; border-radius: 4px;
                background: #ffffff;
            }
            QCheckBox::indicator:hover { border-color: #9b90ff; }
            QCheckBox::indicator:checked {
                background: #ffffff; border: 2px solid #6d5efc;
                image: url("__CHECK_TICK__");
            }
            """.replace("__CHECK_TICK__", checkbox_tick_url())
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "translate_page"):
            self.translate_page.refresh_images()

    def show_page_index(self, index: int) -> None:
        if index == 1:
            self.open_editor()
        self.stack.setCurrentIndex(index)
        self.nav_translate.setObjectName("navActive" if index == 0 else "nav")
        self.nav_edit.setObjectName("navActive" if index == 1 else "nav")
        self.nav_settings.setObjectName("navActive" if index == 2 else "nav")
        for button in (self.nav_translate, self.nav_edit, self.nav_settings):
            button.style().unpolish(button)
            button.style().polish(button)

    def retranslate(self) -> None:
        self.setWindowTitle(t("app_title"))
        self.nav_translate.setText(t("nav_translate"))
        self.nav_edit.setText(t("nav_edit"))
        self.nav_settings.setText(t("nav_settings"))
        self.engine.setText(t(self.engine_key))
        self.translate_page.retranslate()
        self.edit_page.retranslate()
        self.settings_page.retranslate()
        if self.pages:
            self.translate_page.summary.setText(t("pages_loaded", count=len(self.pages)))
        elif not self.inputs:
            self.translate_page.summary.setText(t("no_file"))

    def _set_engine_status(self, key: str) -> None:
        self.engine_key = key
        self.engine.setText(t(key))

    def refresh_engine(self) -> None:
        self._set_engine_status("engine_ready" if engine_ready() else "engine_absent")

    def warm_engine(self) -> None:
        if not engine_ready():
            return
        self._set_engine_status("engine_starting")

        def run() -> None:
            try:
                start_engine(dict(self.settings))
                self.engine_status.emit("engine_open")
            except Exception:
                self.engine_status.emit("engine_start_failed")

        threading.Thread(target=run, daemon=True).start()

    def closeEvent(self, event) -> None:
        stop_engine()
        super().closeEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls()]
        self.add_jobs(paths, replace=True)

    def set_inputs(self, paths: list[Path]) -> None:
        self.add_jobs(paths, replace=True)

    def add_pdfs_to_queue(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, t("queue_add"), "", "PDF (*.pdf)")
        if paths:
            self.add_jobs([Path(path) for path in paths], replace=False)

    def add_jobs(self, paths: list[Path], replace: bool) -> None:
        if replace:
            self.queue = []
        pdfs = [path for path in paths if path.suffix.lower() == ".pdf"]
        others = [path for path in paths if path.suffix.lower() != ".pdf"]
        jobs = [[pdf] for pdf in pdfs]
        if others:
            jobs.append(others)
        if not jobs and paths:
            jobs.append(paths)
        start = len(self.queue)
        for index, inputs in enumerate(jobs):
            title = inputs[0].stem if len(inputs) == 1 else "bolum"
            self.queue.append({"title": title, "inputs": inputs, "pages": [], "chapter": ""})
        self.refresh_queue_list()
        if self.queue:
            self.select_queue_item(start if not replace else 0)

    def refresh_queue_list(self) -> None:
        if not hasattr(self, "translate_page"):
            return
        current = self.queue_index
        self.translate_page.queue_list.blockSignals(True)
        self.translate_page.queue_list.clear()
        for index, job in enumerate(self.queue, start=1):
            self.translate_page.queue_list.addItem(
                t("queue_item", index=index, name=job["title"], count=len(job["pages"]))
            )
        if 0 <= current < len(self.queue):
            self.translate_page.queue_list.setCurrentRow(current)
        self.translate_page.queue_list.blockSignals(False)
        self.translate_page.queue_panel.setVisible(len(self.queue) > 1)

    def select_queue_item(self, row: int) -> None:
        if row < 0 or row >= len(self.queue):
            return
        self.queue_index = row
        job = self.queue[row]
        self.inputs = list(job["inputs"])
        if job["pages"]:
            self.pages = list(job["pages"])
            self.rebuild_thumbs()
            self.translate_page.summary.setText(t("pages_loaded", count=len(self.pages)))
            self.translate_page.thumbs.setCurrentRow(0)
            return
        self.pages = []
        self.preview_original = ""
        self.preview_result = ""
        self.preview_row = -1
        self.translate_page.thumbs.clear()
        self.translate_page.summary.setText(t("pages_preparing"))
        self.translate_page.show_pixmap(self.translate_page.original_view, None, t("pages_loading"))
        self.translate_page.show_pixmap(self.translate_page.result_view, None, t("no_preview_yet"))
        out_dir = CACHE_DIR / "sayfalar" / f"{row:03d}-{safe_folder(job['title'])}"
        self.loader = PageLoader(list(job["inputs"]), out_dir)
        self.loader.loaded.connect(self.on_pages_loaded)
        self.loader.failed.connect(self.on_pages_failed)
        self.loader.start()

    def remove_queue_item(self) -> None:
        row = self.translate_page.queue_list.currentRow()
        if row < 0 or row >= len(self.queue):
            return
        self.queue.pop(row)
        self.queue_index = -1
        self.refresh_queue_list()
        if self.queue:
            self.select_queue_item(min(row, len(self.queue) - 1))
        else:
            self.pages = []
            self.inputs = []
            self.translate_page.thumbs.clear()
            self.translate_page.summary.setText(t("no_file"))

    def move_queue_item(self, delta: int) -> None:
        row = self.translate_page.queue_list.currentRow()
        target = row + delta
        if row < 0 or target < 0 or target >= len(self.queue):
            return
        self.queue[row], self.queue[target] = self.queue[target], self.queue[row]
        self.queue_index = target
        self.refresh_queue_list()
        self.translate_page.queue_list.setCurrentRow(target)

    def rebuild_thumbs(self) -> None:
        self.translate_page.thumbs.clear()
        for index, path in enumerate(self.pages):
            item = QListWidgetItem()
            item.setSizeHint(QSize(112, 160))
            self.translate_page.thumbs.addItem(item)
            thumb = PageThumb(index, path)
            thumb.page_clicked.connect(self.on_thumb_page)
            thumb.number_clicked.connect(self.on_thumb_number)
            thumb.number_edited.connect(self.on_thumb_number_edit)
            thumb.delete_clicked.connect(self.delete_page)
            self.translate_page.thumbs.setItemWidget(item, thumb)
        self._refresh_thumb_selection()

    def _refresh_thumb_selection(self) -> None:
        current = self.translate_page.thumbs.currentRow()
        for index in range(self.translate_page.thumbs.count()):
            widget = self.translate_page.thumbs.itemWidget(self.translate_page.thumbs.item(index))
            if isinstance(widget, PageThumb):
                widget.set_selected(index == current, index == self.number_row)

    def delete_page(self, index: int) -> None:
        if index < 0 or index >= len(self.pages):
            return
        self.pages.pop(index)
        if 0 <= self.queue_index < len(self.queue):
            self.queue[self.queue_index]["pages"] = list(self.pages)
        self.preview_original = ""
        self.preview_result = ""
        self.preview_row = -1
        self.number_row = -1
        self.rebuild_thumbs()
        self.refresh_queue_list()
        if self.pages:
            row = min(index, len(self.pages) - 1)
            self.translate_page.thumbs.setCurrentRow(row)
            self.translate_page.summary.setText(t("pages_loaded", count=len(self.pages)))
            self.show_page(row)
        else:
            self.translate_page.summary.setText(t("no_pages_in_files"))
            self.translate_page.show_pixmap(self.translate_page.original_view, None, t("no_page"))
            self.translate_page.show_pixmap(self.translate_page.result_view, None, t("no_page"))

    def on_thumb_page(self, index: int) -> None:
        self.number_row = -1
        self.translate_page.thumbs.setCurrentRow(index)
        self._refresh_thumb_selection()

    def on_thumb_number(self, index: int) -> None:
        self.translate_page.thumbs.setCurrentRow(index)
        self.number_row = index
        self._refresh_thumb_selection()

    def on_thumb_number_edit(self, index: int) -> None:
        self.on_thumb_number(index)
        value, ok = QInputDialog.getInt(
            self,
            t("page_number"),
            t("page_number_hint"),
            index + 1,
            1,
            max(1, len(self.pages)),
        )
        if not ok or value == index + 1:
            return
        page = self.pages.pop(index)
        self.pages.insert(value - 1, page)
        if 0 <= self.queue_index < len(self.queue):
            self.queue[self.queue_index]["pages"] = list(self.pages)
        self.preview_original = ""
        self.preview_result = ""
        self.preview_row = -1
        self.number_row = value - 1
        self.rebuild_thumbs()
        self.translate_page.thumbs.setCurrentRow(value - 1)
        self.refresh_queue_list()

    def on_pages_loaded(self, pages: list[str]) -> None:
        self.pages = [Path(path) for path in pages]
        if 0 <= self.queue_index < len(self.queue):
            self.queue[self.queue_index]["pages"] = list(self.pages)
        self.rebuild_thumbs()
        self.translate_page.summary.setText(t("pages_loaded", count=len(self.pages)))
        self.refresh_queue_list()
        if self.pages:
            self.translate_page.thumbs.setCurrentRow(0)
            self.translate_page.refresh_images()

    def on_pages_failed(self, message: str) -> None:
        self.translate_page.summary.setText(message)
        QMessageBox.warning(self, t("pages_failed"), message)

    def show_page(self, row: int) -> None:
        if row < 0 or row >= len(self.pages):
            return
        self.translate_page.original_view["title"].setText(t("preview"))
        self.translate_page.result_view["title"].setText(t("translation"))
        if self.preview_result and row == self.preview_row:
            self.translate_page.show_pixmap(self.translate_page.original_view, self.preview_original, "")
            self.translate_page.show_pixmap(self.translate_page.result_view, self.preview_result, "")
            return
        self.translate_page.show_pixmap(self.translate_page.original_view, str(self.pages[row]), "")
        self.translate_page.show_pixmap(self.translate_page.result_view, None, t("no_preview_page"))

    def pick_pdf(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, t("pick_pdf"), "", "PDF (*.pdf)")
        if paths:
            self.add_jobs([Path(path) for path in paths], replace=True)

    def pick_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, t("pick_images"), "", t("images_filter"))
        if paths:
            self.set_inputs([Path(path) for path in paths])

    def pick_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, t("pick_folder"))
        if path:
            self.set_inputs([Path(path)])

    def reload_settings(self) -> None:
        self.settings = load_settings()
        self.settings_page.settings = self.settings
        set_language(self.settings["ui_lang"])
        self.refresh_engine()
        self.edit_page.apply_shortcuts(self.settings.get("edit_shortcuts") or DEFAULTS["edit_shortcuts"])
        self.retranslate()

    def _guard_engine(self) -> bool:
        if not engine_ready():
            QMessageBox.warning(self, t("engine_missing"), t("engine_missing_text"))
            return False
        if self.settings["translator"] == "chatgpt" and not self.settings["openai_api_key"]:
            QMessageBox.warning(self, t("key_needed"), t("chatgpt_key"))
            return False
        if self.settings["translator"] == "gemini" and not self.settings["gemini_api_key"]:
            QMessageBox.warning(self, t("key_needed"), t("gemini_key"))
            return False
        return True

    def _guard_ready(self) -> bool:
        if not self.pages:
            QMessageBox.warning(self, t("need_file"), t("need_file_text"))
            return False
        return self._guard_engine()

    def start_preview(self) -> None:
        if not self._guard_ready():
            return
        self.translate_page.set_busy(True)
        self.translate_page.log.clear()
        self.translate_page.stage.setText(t("preview_preparing"))
        row = self.translate_page.thumbs.currentRow()
        if row < 0:
            row = 0
        self.preview_worker = PreviewWorker(dict(self.settings), self.pages[row], row)
        self.preview_worker.logged.connect(self.translate_page.log.append)
        self.preview_worker.progressed.connect(self.on_progress)
        self.preview_worker.finished_ok.connect(self.on_preview_done)
        self.preview_worker.failed.connect(self.on_fail)
        self.preview_worker.start()

    def start(self) -> None:
        if self.queue:
            if any(not job["pages"] for job in self.queue):
                QMessageBox.warning(self, t("need_file"), t("pages_preparing"))
                return
            if not self._guard_engine():
                return
            self.translate_page.set_busy(True)
            self.translate_page.log.clear()
            jobs = [{"title": job["title"], "pages": list(job["pages"])} for job in self.queue]
            self.queue_worker = QueueWorker(dict(self.settings), jobs)
            self.queue_worker.logged.connect(self.translate_page.log.append)
            self.queue_worker.progressed.connect(self.on_progress)
            self.queue_worker.finished_ok.connect(self.on_queue_done)
            self.queue_worker.failed.connect(self.on_fail)
            self.queue_worker.start()
            return
        if not self._guard_ready():
            return
        title = self.inputs[0].stem if len(self.inputs) == 1 else "bolum"
        self.translate_page.set_busy(True)
        self.translate_page.log.clear()
        self.worker = Worker(dict(self.settings), list(self.pages), title)
        self.worker.logged.connect(self.translate_page.log.append)
        self.worker.progressed.connect(self.on_progress)
        self.worker.finished_ok.connect(self.on_done)
        self.worker.failed.connect(self.on_fail)
        self.worker.start()

    def on_progress(self, stage: str, current: int, total: int) -> None:
        self.translate_page.stage.setText(f"{stage_label(stage)}: {current}/{total}")
        self.translate_page.progress.setVisible(True)
        if total <= 0:
            return
        counts = getattr(self, "stage_counts", {})
        previous = counts.get(stage, 0)
        if current < previous or getattr(self, "stage_total", total) != total:
            counts = {}
            self.translate_page.progress.setValue(0)
        self.stage_total = total
        counts[stage] = max(counts.get(stage, 0), min(current, total))
        self.stage_counts = counts
        stages = ("Text Detection", "OCR", "Translation", "Inpaint")
        done = sum(counts.get(name, 0) for name in stages)
        value = min(99, int(99 * done / (4 * total)))
        self.translate_page.progress.setValue(max(self.translate_page.progress.value(), value))

    def show_finished_progress(self) -> None:
        self.translate_page.set_busy(False)
        self.translate_page.progress.setVisible(True)
        self.translate_page.progress.setValue(100)
        self.translate_page.stage.setVisible(False)

    def on_preview_done(self, original: str, translated: str, row: int) -> None:
        self.preview_original = original
        self.preview_result = translated
        self.preview_row = row
        self.translate_page.thumbs.setCurrentRow(row)
        self.show_page(row)
        self.show_finished_progress()

    def on_queue_done(self, chapter: str) -> None:
        if self.queue_worker is not None:
            for job, done in zip(self.queue, self.queue_worker.jobs):
                job["chapter"] = done.get("chapter", "")
        self.on_done(chapter)

    def on_done(self, chapter: str) -> None:
        self.show_finished_progress()
        self.last_chapter = chapter
        if 0 <= self.queue_index < len(self.queue):
            self.queue[self.queue_index]["chapter"] = chapter
        self.translate_page.log.append(t("output_folder", path=chapter))
        reader = Path(chapter) / "oku.html"
        if self.settings.get("open_reader") and reader.exists():
            import os

            os.startfile(reader)
        QMessageBox.information(self, t("done"), t("outputs_here", path=chapter))

    def on_fail(self, message: str) -> None:
        self.translate_page.set_busy(False)
        self.translate_page.log.append(message)
        self.translate_page.show_log()
        QMessageBox.critical(self, t("error"), message.splitlines()[0])

    def status_message(self, text: str) -> None:
        self.translate_page.summary.setText(text)

    def current_chapter(self) -> Path | None:
        if 0 <= self.queue_index < len(self.queue) and self.queue[self.queue_index].get("chapter"):
            return Path(self.queue[self.queue_index]["chapter"])
        if self.last_chapter:
            return Path(self.last_chapter)
        return None

    def open_editor(self) -> None:
        pages = list(self.pages)
        blocks: dict[str, list] = {}
        chapter = self.current_chapter()
        if chapter:
            project = chapter / "proje"
            results = result_images(project)
            if results:
                pages = results
            for json_path in project.glob("imgtrans_*.json"):
                data = json.loads(json_path.read_text(encoding="utf-8"))
                for name, items in (data.get("pages") or {}).items():
                    blocks[name] = items
                    blocks[Path(name).stem] = items
        if not pages:
            QMessageBox.information(self, t("nav_edit"), t("need_pages_edit"))
            return
        self.edit_page.set_pages(pages, blocks)

    def on_edit_saved(self, path: str) -> None:
        chapter = self.current_chapter()
        if chapter and Path(path).parent.name == "result":
            try:
                export_outputs(self.settings, chapter, chapter / "proje", chapter.name, lambda _text: None)
            except Exception:
                pass
        row = self.translate_page.thumbs.currentRow()
        if 0 <= row < len(self.pages):
            self.rebuild_thumbs()
            self.translate_page.thumbs.setCurrentRow(row)
            if self.preview_result and row == self.preview_row:
                self.preview_result = path
            self.show_page(row)


def _boot_log(text: str) -> None:
    try:
        folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "WebtoonCeviri"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "baslat.log").open("a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    except OSError:
        pass


def main() -> None:
    _boot_log("start")
    app = QApplication(sys.argv)
    icon_path = APP_DIR / "assets" / "logo.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    register_fonts()
    window = MainWindow()
    window.show()
    _boot_log(f"shown visible={window.isVisible()} hwnd={int(window.winId())} exe={sys.executable}")
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        _boot_log(traceback.format_exc())
        raise
