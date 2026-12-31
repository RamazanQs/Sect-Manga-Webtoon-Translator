import queue
import re
import threading
import time
from contextlib import nullcontext
from typing import Callable, List, Optional, Union
import os.path as osp

import cv2
import numpy as np
from packaging.requirements import Requirement
from qtpy.QtCore import QThread, Signal, QObject, QLocale, QTimer
from qtpy.QtWidgets import QApplication, QFileDialog, QMessageBox, QCheckBox

from .funcmaps import get_maskseg_method
from .packageinstall_thread import PackageInstallThread
from .package_manager import create_package_manager
from .torch_install_dialog import confirm_torch_install_device
from ballontranslator.utils.logger import logger as LOGGER
from ballontranslator.utils.registry import LazyModuleError, Registry
from ballontranslator.utils.imgproc_utils import AlphaRegion, QwenPadding, enlarge_window, get_block_mask, inpaint_crop
from ballontranslator.utils.io_utils import text_is_empty
from ballontranslator.modules.translators import MissingTranslatorParams
from ballontranslator.modules.exceptions import (
    CodexSignInRequiredError,
    LLMApiKeyRequiredError,
    LLMBaseURLRequiredError,
    LLMModelRequiredError,
    LLMRequestStopped,
    LLMUserActionRequiredError,
    ModuleRunError,
)
from ballontranslator.modules.base import BaseModule, soft_empty_cache
from ballontranslator.modules.inpaint.qwen_placement import QwenPlacement
from ballontranslator.modules import INPAINTERS, TRANSLATORS, TEXTDETECTORS, OCR, \
    GET_VALID_TRANSLATORS, GET_VALID_TEXTDETECTORS, GET_VALID_INPAINTERS, GET_VALID_OCR, \
    BaseTranslator, InpainterBase, TextDetectorBase, OCRBase, merge_config_module_params
import ballontranslator.modules as modules
modules.translators.SYSTEM_LANG = QLocale.system().name()
from ballontranslator.utils.textblock import TextBlock, sort_regions
from ballontranslator.utils.textblock_mask import region_mask
from ballontranslator.utils import shared
from ballontranslator.utils.message import create_error_dialog, create_info_dialog
from ballontranslator.utils.download_util import DownloadCancelled, sizeof_fmt
from ballontranslator.modules.inpaint import is_promptable_inpainter
from ballontranslator.modules.prepare_local_files import MissingDependency, ensure_module_files
from ballontranslator.utils.py_package_manager import (
    MissingModuleRequirements,
    collect_missing_module_requirements,
)
from .custom_widget import ImgtransProgressMessageBox, ParamComboBox, ProgressMessageBox
from .configpanel import ConfigPanel
from ballontranslator.utils.proj_imgtrans import ProjImgTrans
from ballontranslator.utils.config import pcfg, RunStatus, save_config
from ballontranslator.utils.llm_profiles import (
    LLM_INPAINT_KEY, LLM_OCR_KEY, LLMProfile, profile_by_id, profile_from_config,
)
from ballontranslator.utils.global_callbacks import register_global_callback
cfg_module = pcfg.module

# RUN can report the same missing LLM key from multiple page workers.
_llm_key_dialog_lock = threading.Lock()
_shown_llm_key_dialog_profiles = set()
_llm_model_dialog_lock = threading.Lock()
_shown_llm_model_dialog_profiles = set()
_llm_base_url_dialog_lock = threading.Lock()
_shown_llm_base_url_dialog_profiles = set()


def _create_page_error_dialog(
    exception: Exception,
    error_msg: str,
    exception_type: str,
    page_key: Optional[str] = None,
    page_label: str = 'Page',
) -> None:

    if page_key:
        error_msg = f'{error_msg}\n{page_label}: {page_key}'

    create_error_dialog(
        exception,
        error_msg,
        exception_type,
    )


def _show_llm_key_required_dialog(error: LLMApiKeyRequiredError):
    profile_key = error.profile_id or error.profile_name
    with _llm_key_dialog_lock:
        if profile_key in _shown_llm_key_dialog_profiles:
            return
        _shown_llm_key_dialog_profiles.add(profile_key)
    if not shared.HEADLESS:
        shared.show_llm_key_dialog_in_mainthread(error.profile_id, error.profile_name)
    else:
        LOGGER.error(str(error))


def _show_llm_model_required_dialog(error: LLMModelRequiredError):
    profile_key = (error.profile_id or error.profile_name, error.target)
    with _llm_model_dialog_lock:
        if profile_key in _shown_llm_model_dialog_profiles:
            return
        _shown_llm_model_dialog_profiles.add(profile_key)
    if not shared.HEADLESS:
        shared.show_llm_model_dialog_in_mainthread(error.profile_id, error.profile_name, error.target)
    else:
        LOGGER.error(str(error))


def _show_llm_base_url_required_dialog(error: LLMBaseURLRequiredError):
    profile_key = (error.profile_id or error.profile_name, error.target)
    with _llm_base_url_dialog_lock:
        if profile_key in _shown_llm_base_url_dialog_profiles:
            return
        _shown_llm_base_url_dialog_profiles.add(profile_key)
    if not shared.HEADLESS:
        shared.show_llm_base_url_dialog_in_mainthread(error.profile_id, error.profile_name, error.target)
    else:
        LOGGER.error(str(error))


def _show_llm_user_action_required_dialog(
    error: LLMUserActionRequiredError,
    error_msg: str,
    exception_type: str,
    page_key: Optional[str] = None,
    page_label: str = 'Page',
) -> None:
    """Route known setup errors and show every other actionable LLM failure.

    >>> issubclass(LLMApiKeyRequiredError, LLMUserActionRequiredError)
    True
    """
    if isinstance(error, CodexSignInRequiredError):
        from .codex_account import show_codex_sign_in_required
        show_codex_sign_in_required(error)
        return
    if isinstance(error, LLMApiKeyRequiredError):
        _show_llm_key_required_dialog(error)
        return
    if isinstance(error, LLMModelRequiredError):
        _show_llm_model_required_dialog(error)
        return
    if isinstance(error, LLMBaseURLRequiredError):
        _show_llm_base_url_required_dialog(error)
        return
    profile_id = str(getattr(error, 'profile_id', '') or '')
    _create_page_error_dialog(
        error,
        error_msg,
        f'{exception_type}:{type(error).__name__}:{profile_id}',
        page_key,
        page_label,
    )


def _reset_llm_key_required_dialogs():
    with _llm_key_dialog_lock:
        _shown_llm_key_dialog_profiles.clear()
    with _llm_model_dialog_lock:
        _shown_llm_model_dialog_profiles.clear()
    with _llm_base_url_dialog_lock:
        _shown_llm_base_url_dialog_profiles.clear()


def _mark_translation_finished(
    project: ProjImgTrans,
    page_key: str,
    translator: BaseTranslator,
) -> None:
    """Mark completion, then let the owning translator commit page context."""
    project.mark_translation_finished(page_key, translator.lang_target)
    translator.on_page_translation_finished(project, page_key)


class ModuleThread(QThread):
    """Worker thread that prepares and swaps one lazily selected module.

    Dependency checks, file preparation, imports, and model loading happen here
    so the active module remains usable if preparation is cancelled.

    Example:
        >>> thread = ModuleThread('ocr', registry)  # doctest: +SKIP
        >>> thread.requestCancelModuleInit()  # doctest: +SKIP
        >>> thread.cancel_event.is_set()  # doctest: +SKIP
        True
    """

    finish_set_module = Signal()
    module_prepare_progress = Signal(dict)
    _failed_set_module_msg = 'Failed to set module.'
    module_thread_stopped = Signal()

    def __init__(self, module_key: str, MODULE_REGISTER: Registry, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.job = None
        self.module: Union[TextDetectorBase, BaseTranslator, InpainterBase, OCRBase] = None
        self.module_register = MODULE_REGISTER
        self.module_key = module_key

        self.pipeline_pagekey_queue = []
        self.finished_counter = 0
        self.num_process_pages = 0
        self.imgtrans_proj: ProjImgTrans = None
        self.pipeline_stop_event = None
        # Shared with download helpers so Stop can cancel preparation cooperatively.
        self.cancel_event = threading.Event()
        self.last_set_success = False
        self.last_set_module_name = ''
        self.last_error = None
        self.last_missing_requirements = []

    def _emit_prepare_progress(self, payload: dict):
        payload = dict(payload)
        payload.setdefault('module_key', self.module_key)
        payload.setdefault('module', self.last_set_module_name)
        self.module_prepare_progress.emit(payload)

    def _prepare_module_class(self, module_name: str):
        # Prepare dependency/files first; resolving the class is the first real import.
        spec = self.module_register.get_spec(module_name)
        if spec is None:
            raise KeyError(f'Unknown {self.module_key} module: {module_name}')
        self._emit_prepare_progress({'event': 'checking_dependencies', 'message': self.tr('Checking dependencies')})
        if not ensure_module_files(spec, progress_callback=self._emit_prepare_progress, cancel_event=self.cancel_event):
            raise RuntimeError(f'Failed to prepare files for {self.module_key} module: {module_name}')
        if self.cancel_event.is_set():
            raise DownloadCancelled('Module preparation cancelled by user.')
        self._emit_prepare_progress({'event': 'importing', 'message': self.tr('Importing module')})
        module_class = self.module_register.resolve_module(module_name)
        if module_class is None:
            raise KeyError(f'Failed to resolve {self.module_key} module: {module_name}')
        return module_class

    def _discard_module_instance(self, module):
        if module is None:
            return
        try:
            module.unload_model(empty_cache=True)
        except Exception as e:
            LOGGER.warning(f'Failed to unload {self.module_key} module after failed preparation: {e}')

    def _set_module(self, module_name: str):
        old_module = self.module
        new_module = None
        self.last_set_module_name = module_name
        self.last_set_success = False
        self.last_error = None
        self.last_missing_requirements = []
        self.cancel_event.clear()
        try:
            same_module = old_module is not None and old_module.name == module_name
            if same_module and old_module.all_model_loaded():
                self.last_set_success = True
                return
            module: Union[TextDetectorBase, BaseTranslator, InpainterBase, OCRBase] = self._prepare_module_class(module_name)
            if same_module:
                new_module = old_module
                old_module = None
            else:
                params = cfg_module.get_params(self.module_key).get(module_name)
                self._emit_prepare_progress({'event': 'instantiating', 'message': self.tr('Creating module')})
                if params is not None:
                    new_module = module(**params)
                else:
                    new_module = module()
            if self.cancel_event.is_set():
                raise DownloadCancelled('Module preparation cancelled by user.')
            self._emit_prepare_progress({'event': 'loading_model', 'message': self.tr('Loading model')})
            new_module.load_model()
            if self.cancel_event.is_set():
                raise DownloadCancelled('Module preparation cancelled by user.')
            if old_module is not None:
                old_module.unload_model(empty_cache=True)
                old_module = None
            self.module = new_module
            new_module = None
            self.last_set_success = True
        except DownloadCancelled as e:
            # Failed preparation should leave the user-selected module unresolved, not fall back.
            self.module = None
            self._discard_module_instance(new_module)
            self._discard_module_instance(old_module)
            self.last_error = e
            LOGGER.info(f'Cancelled preparing {self.module_key} module {module_name}.')
        except MissingDependency as e:
            self.module = None
            self._discard_module_instance(new_module)
            self._discard_module_instance(old_module)
            self.last_error = e
            self.last_missing_requirements = e.requirements
        except Exception as e:
            self.module = None
            self._discard_module_instance(new_module)
            self._discard_module_instance(old_module)
            missing = self._missing_requirements_from_exception(module_name, e)
            if missing:
                self.last_error = e
                self.last_missing_requirements = missing
            else:
                self.last_error = e
        finally:
            self.finish_set_module.emit()

    def _missing_requirements_from_exception(self, module_name: str, exception: Exception) -> List[str]:
        spec = self.module_register.get_spec(module_name)
        dependencies = spec.dependencies if spec is not None and spec.dependencies else []
        if not dependencies:
            return []

        import_name = None
        probe = exception
        while probe is not None:
            if isinstance(probe, ModuleNotFoundError):
                import_name = probe.name or import_name
                if import_name:
                    break
            if isinstance(probe, LazyModuleError) and isinstance(probe.__cause__, ModuleNotFoundError):
                import_name = probe.__cause__.name or import_name
                if import_name:
                    break
            probe = probe.__cause__ or probe.__context__

        if not import_name:
            return []
        requirement = create_package_manager().requirement_for_import_name(import_name, dependencies)
        return [requirement] if requirement is not None else []

    def installMissingPackagesAndSetModule(
        self,
        module_name: str,
        requirements: List[str],
        torch_device: str = None,
        torch_cuda_version: str = None,
    ):
        self.job = lambda: self._install_missing_then_set(
            module_name,
            requirements,
            torch_device=torch_device,
            torch_cuda_version=torch_cuda_version,
        )
        self.start()

    def _install_missing_then_set(
        self,
        module_name: str,
        requirements: List[str],
        torch_device: str = None,
        torch_cuda_version: str = None,
    ):
        self.last_set_module_name = module_name
        self.last_set_success = False
        self.last_error = None
        self.last_missing_requirements = []
        self.cancel_event.clear()
        self._emit_prepare_progress({'event': 'installing_packages', 'message': self.tr('Installing packages')})
        result = create_package_manager().install(
            requirements,
            progress_callback=self._emit_prepare_progress,
            torch_device=torch_device,
            torch_cuda_version=torch_cuda_version,
        )
        if not result.ok:
            self.last_error = RuntimeError(
                f'Failed to install package(s): {", ".join(requirements)}\n'
                f'Command: {result.command_text}\n'
                f'Exit code: {result.returncode}\n'
                f'{result.stderr or result.stdout or result.error}'
            )
            self.finish_set_module.emit()
            return
        self._set_module(module_name)

    def pipeline_finished(self):
        if self.imgtrans_proj is None:
            return True
        elif self.finished_counter >= self.num_process_pages:
            return True
        return False

    def initImgtransPipeline(self, proj: ProjImgTrans, stop_event: threading.Event = None):
        if self.isRunning():
            self.terminate()
        self.imgtrans_proj = proj
        self.finished_counter = 0
        self.pipeline_pagekey_queue.clear()
        self.pipeline_stop_event = stop_event

    def requestCancelModuleInit(self):
        self.cancel_event.set()

    def run(self):
        try:
            if self.job is not None:
                self.job()
        except LLMUserActionRequiredError as e:
            _show_llm_user_action_required_dialog(
                e,
                self.tr('Module task failed.'),
                f'ModuleThreadFailed:{self.module_key}',
            )
            if self.pipeline_stop_event is not None:
                self.pipeline_stop_event.set()
        except LLMRequestStopped:
            LOGGER.info(f'{self.module_key} task stopped by user.')
        except Exception as e:
            create_error_dialog(e, self.tr('Module task failed.'), f'ModuleThreadFailed:{self.module_key}')
        finally:
            self.job = None


class InpaintThread(ModuleThread):

    finish_inpaint = Signal(dict)
    inpainting = False    
    inpaint_failed = Signal()

    def __init__(self, *args, **kwargs) -> None:
        super().__init__('inpainter', INPAINTERS, *args, **kwargs)
        self._qwen_placement: Optional[QwenPlacement] = None

    def run(self) -> None:
        # A dependency-install retry runs the same preparation job on this thread.
        placement = self._qwen_placement
        with placement.activate() if placement is not None else nullcontext():
            super().run()

    @property
    def inpainter(self) -> InpainterBase:
        return self.module

    def setInpainter(self, inpainter: str, *, qwen_placement: Optional[QwenPlacement] = None) -> None:
        self._qwen_placement = qwen_placement
        self.job = lambda : self._set_module(inpainter)
        self.start()

    def inpaint(
        self, img: np.ndarray, mask: np.ndarray, img_key: Optional[str] = None,
        inpaint_rect: Optional[List[int]] = None, *, profile: Optional[LLMProfile] = None,
        use_mask: bool = True, prompt: Optional[str] = None, qwen_padding: Optional[QwenPadding] = None,
        qwen_placement: Optional[QwenPlacement] = None, alpha_region: Optional[AlphaRegion] = None,
    ) -> None:
        # A canvas request must not inherit a stopped pipeline's event.
        self._qwen_placement = qwen_placement
        self.pipeline_stop_event = threading.Event()
        self.job = lambda: self._inpaint(img, mask, img_key, inpaint_rect, profile=profile,
                                        use_mask=use_mask, prompt=prompt, qwen_padding=qwen_padding,
                                        alpha_region=alpha_region)
        self.start()
    
    def _inpaint(
        self, img: np.ndarray, mask: np.ndarray, img_key: Optional[str] = None,
        inpaint_rect: Optional[List[int]] = None, *, profile: Optional[LLMProfile] = None,
        use_mask: bool = True, prompt: Optional[str] = None, qwen_padding: Optional[QwenPadding] = None,
        alpha_region: Optional[AlphaRegion] = None,
    ) -> None:
        inpaint_dict = {}
        self.inpainting = True
        module_name = getattr(self.inpainter, 'name', type(self.inpainter).__name__)
        context = (
            f'inpainter={module_name!r}, '
            f'backend={profile.backend if profile is not None else "native"!r}, '
            f'model={profile.image_model if profile is not None else "-"!r}, '
            f'rectangle={inpaint_rect}, use_mask={use_mask}'
        )
        LOGGER.info('Draw inpaint started: %s', context)
        started = time.monotonic()
        outcome = 'failed'
        try:
            if hasattr(self.inpainter, 'set_stop_event'):
                self.inpainter.set_stop_event(self.pipeline_stop_event)
            if not use_mask:
                # Alpha preservation and undo metadata share the actual edited area.
                mask = np.full_like(mask, 255)
            options = {} if profile is None else {'profile': profile, 'use_mask': use_mask}
            if prompt is not None:
                options['prompt'] = prompt
            if qwen_padding is not None:
                options['qwen_padding'] = qwen_padding
            if alpha_region is not None:
                options['alpha_region'] = alpha_region
            inpainted = self.inpainter.inpaint(img, mask, **options)
            inpaint_dict = {
                'inpainted': inpainted,
                'img': img,
                'mask': mask,
                'img_key': img_key,
                'inpaint_rect': inpaint_rect
            }
            outcome = 'completed'
            self.finish_inpaint.emit(inpaint_dict)
        except LLMUserActionRequiredError as e:
            outcome = 'requires-action'
            _show_llm_user_action_required_dialog(
                e,
                self.tr('Inpainting Failed.'),
                'InpaintFailed',
            )
            if self.pipeline_stop_event is not None:
                self.pipeline_stop_event.set()
            self.inpaint_failed.emit()
        except LLMRequestStopped:
            outcome = 'cancelled'
            self.inpaint_failed.emit()
        except Exception as e:
            create_error_dialog(e, self.tr('Inpainting Failed.'), 'InpaintFailed')
            self.inpaint_failed.emit()
        finally:
            self.inpainting = False
            # Dialog helpers already log failure details; keep timing context quiet.
            log = LOGGER.debug if outcome in ('failed', 'requires-action') else LOGGER.info
            log('Draw inpaint %s: %s, elapsed=%.3fs', outcome, context, time.monotonic() - started)


class TextDetectThread(ModuleThread):
    
    finish_detect_page = Signal(str)
    def __init__(self, *args, **kwargs) -> None:
        super().__init__('textdetector', TEXTDETECTORS, *args, **kwargs)

    def setTextDetector(self, textdetector: str):
        self.job = lambda : self._set_module(textdetector)
        self.start()

    @property
    def textdetector(self) -> TextDetectorBase:
        return self.module


class OCRThread(ModuleThread):

    finish_ocr_page = Signal(str)
    ocr_server_started = Signal()

    def __init__(self, *args, **kwargs) -> None:
        super().__init__('ocr', OCR, *args, **kwargs)
        self.serving_ocr = False
        self._ocr_jobs: queue.Queue = queue.Queue()

    def setOCR(self, ocr: str):
        self.stop_ocr_server()
        self.job = lambda : self._set_module(ocr)
        self.start()

    def run(self):
        self.serving_ocr = False
        super().run()
        if self.last_set_success and self.module is not None:
            self._serve_ocr()

    def _serve_ocr(self) -> None:
        self.serving_ocr = True
        self.ocr_server_started.emit()
        try:
            while True:
                job = self._ocr_jobs.get()
                if job is None:
                    break
                fn, done, box = job
                try:
                    box["result"] = fn()
                except Exception as exc:
                    box["error"] = exc
                finally:
                    done.set()
        finally:
            self.serving_ocr = False

    def stop_ocr_server(self) -> None:
        if self.isRunning() and self.serving_ocr:
            self._ocr_jobs.put(None)
            self.wait(15000)

    def run_ocr_sync(self, fn):
        if QThread.currentThread() is self or not self.serving_ocr:
            return fn()
        done = threading.Event()
        box = {}
        self._ocr_jobs.put((fn, done, box))
        while not done.wait(0.1):
            if not self.isRunning():
                raise RuntimeError("OCR thread stopped")
        if "error" in box:
            raise box["error"]
        return box.get("result")

    @property
    def ocr(self) -> OCRBase:
        return self.module


class TranslateThread(ModuleThread):

    progress_changed = Signal(int)

    def __init__(self, *args, **kwargs) -> None:
        super().__init__('translator', TRANSLATORS, *args, **kwargs)
        self.translator: BaseTranslator = self.module

    def _set_translator(self, translator: str):
        
        old_translator = self.translator
        new_translator = None
        source, target = cfg_module.translate_source, cfg_module.translate_target
        self.last_set_module_name = translator
        self.last_set_success = False
        self.last_error = None
        self.last_missing_requirements = []
        self.cancel_event.clear()
        try:
            same_translator = old_translator is not None and old_translator.name == translator
            if same_translator and old_translator.all_model_loaded():
                self.last_set_success = True
                self.finish_set_module.emit()
                return
            params = cfg_module.translator_params.get(translator)
            translator_module: BaseTranslator = self._prepare_module_class(translator)
            if same_translator:
                new_translator = old_translator
                old_translator = None
            else:
                self._emit_prepare_progress({'event': 'instantiating', 'message': self.tr('Creating module')})
                if params is not None:
                    new_translator = translator_module(source, target, raise_unsupported_lang=False, **params)
                else:
                    new_translator = translator_module(source, target, raise_unsupported_lang=False)
            if self.cancel_event.is_set():
                raise DownloadCancelled('Module preparation cancelled by user.')
            self._emit_prepare_progress({'event': 'loading_model', 'message': self.tr('Loading model')})
            new_translator.load_model()
            if self.cancel_event.is_set():
                raise DownloadCancelled('Module preparation cancelled by user.')
            cfg_module.translate_source = new_translator.lang_source
            cfg_module.translate_target = new_translator.lang_target
            cfg_module.translator = new_translator.name
            if old_translator is not None:
                old_translator.unload_model(empty_cache=True)
                old_translator = None
            self.translator = new_translator
            new_translator = None
            self.last_set_success = True
        except DownloadCancelled as e:
            self.translator = None
            self._discard_module_instance(new_translator)
            self._discard_module_instance(old_translator)
            self.last_error = e
            LOGGER.info(f'Cancelled preparing translator {translator}.')
        except MissingDependency as e:
            self.translator = None
            self._discard_module_instance(new_translator)
            self._discard_module_instance(old_translator)
            self.last_error = e
            self.last_missing_requirements = e.requirements
        except Exception as e:
            self.translator = None
            self._discard_module_instance(new_translator)
            self._discard_module_instance(old_translator)
            missing = self._missing_requirements_from_exception(translator, e)
            if missing:
                self.last_error = e
                self.last_missing_requirements = missing
            else:
                self.last_error = e
        finally:
            self.module = self.translator
            self.finish_set_module.emit()

    def setTranslator(self, translator: str):
        self.job = lambda : self._set_translator(translator)
        self.start()

    def installMissingPackagesAndSetModule(
        self,
        translator: str,
        requirements: List[str],
        torch_device: str = None,
        torch_cuda_version: str = None,
    ):
        self.job = lambda: self._install_missing_then_set_translator(
            translator,
            requirements,
            torch_device=torch_device,
            torch_cuda_version=torch_cuda_version,
        )
        self.start()

    def _install_missing_then_set_translator(
        self,
        translator: str,
        requirements: List[str],
        torch_device: str = None,
        torch_cuda_version: str = None,
    ):
        self.last_set_module_name = translator
        self.last_set_success = False
        self.last_error = None
        self.last_missing_requirements = []
        self.cancel_event.clear()
        self._emit_prepare_progress({'event': 'installing_packages', 'message': self.tr('Installing packages')})
        result = create_package_manager().install(
            requirements,
            progress_callback=self._emit_prepare_progress,
            torch_device=torch_device,
            torch_cuda_version=torch_cuda_version,
        )
        if not result.ok:
            self.last_error = RuntimeError(
                f'Failed to install package(s): {", ".join(requirements)}\n'
                f'Command: {result.command_text}\n'
                f'Exit code: {result.returncode}\n'
                f'{result.stderr or result.stdout or result.error}'
            )
            self.module = self.translator
            self.finish_set_module.emit()
            return
        self._set_translator(translator)

    def _translate_page(
        self,
        project: ProjImgTrans,
        page_key: str,
    ):
        page = project.pages[page_key]
        # A failed or partially completed full-page request must never leave the
        # old page eligible as history.
        project.begin_full_page_translation(page_key)
        success = True
        if hasattr(self.translator, 'set_stop_event'):
            self.translator.set_stop_event(self.pipeline_stop_event)
        try:
            self.translator.translate_textblk_lst(
                page,
                project=project,
                page_key=page_key,
                full_page=True,
            )
            _mark_translation_finished(project, page_key, self.translator)
        except LLMUserActionRequiredError as e:
            success = False
            _show_llm_user_action_required_dialog(
                e,
                self.tr('Translation Failed.'),
                'TranslationFailed',
                page_key,
                self.tr('Page'),
            )
            if self.pipeline_stop_event is not None:
                self.pipeline_stop_event.set()
        except LLMRequestStopped:
            success = False
            LOGGER.info('Translation stopped by user.')
        except Exception as e:
            success = False
            _create_page_error_dialog(
                e,
                self.tr('Translation Failed.'),
                'TranslationFailed',
                page_key,
                self.tr('Page'),
            )
        return success

    def push_pagekey_queue(self, page_key: str):
        self.pipeline_pagekey_queue.append(page_key)

    def runTranslatePipeline(self, imgtrans_proj: ProjImgTrans, stop_event: threading.Event):
        self.initImgtransPipeline(imgtrans_proj, stop_event)
        self.job = self._run_translate_pipeline
        self.start()


    def _run_translate_pipeline(self):
        delay = self.translator.delay()
        stop_event = self.pipeline_stop_event or threading.Event()

        while not self.pipeline_finished():
            if stop_event.is_set():
                self.module_thread_stopped.emit()
                break

            if len(self.pipeline_pagekey_queue) == 0:
                stop_event.wait(0.1)
                continue
            
            page_key = self.pipeline_pagekey_queue.pop(0)
            self.blockSignals(True)
            try:
                self._translate_page(self.imgtrans_proj, page_key)
            except Exception as e:
                # TODO: allowing retry/skip/terminate
                msg = '{}\n{}: {}'.format(
                    self.tr('Translation Failed.'),
                    self.tr('Page'),
                    page_key,
                )
                if isinstance(e, MissingTranslatorParams):
                    msg = msg + '\n' + self.tr('{param} is required for {translator}').format(
                        param=str(e),
                        translator=self.translator.name,
                    )
                    
                self.blockSignals(False)
                create_error_dialog(e, msg, 'TranslationFailed')
                # self.imgtrans_proj = None
                # self.finished_counter = 0
                # self.pipeline_pagekey_queue = []
                # return
            self.blockSignals(False)
            if stop_event.is_set():
                self.module_thread_stopped.emit()
                break
            self.finished_counter += 1
            self.progress_changed.emit(self.finished_counter)

            if not self.pipeline_finished() and delay > 0:
                stop_event.wait(delay)


class ImgtransThread(QThread):

    pipeline_stopped = Signal()
    update_detect_progress = Signal(int)
    update_ocr_progress = Signal(int)
    update_translate_progress = Signal(int)
    update_inpaint_progress = Signal(int)

    finish_blktrans_stage = Signal(str, int)
    finish_blktrans = Signal(int, list)
    unload_modules = Signal(list)

    detect_counter = 0
    ocr_counter = 0
    translate_counter = 0
    inpaint_counter = 0

    def __init__(self, 
                 textdetect_thread: TextDetectThread,
                 ocr_thread: OCRThread,
                 translate_thread: TranslateThread,
                 inpaint_thread: InpaintThread,
                 *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.textdetect_thread = textdetect_thread
        self.ocr_thread = ocr_thread
        self.translate_thread = translate_thread
        self.translate_thread.module_thread_stopped.connect(self.on_module_thread_stopped)
        self.translate_thread.finished.connect(self.on_module_thread_stopped)
        self.inpaint_thread = inpaint_thread
        self.job = None
        self.imgtrans_proj: ProjImgTrans = None
        self.stop_event = threading.Event()
        self._pipeline_stop_emitted = False
        self.pages_to_process = None
        register_global_callback('user_request_stop', self.isStopRequested)

    def on_module_thread_stopped(self):
        self._emit_pipeline_stopped_if_ready(imgtrans_running=self.isRunning())

    def isStopRequested(self):
        return self.stop_event.is_set()

    def clearStopRequest(self) -> None:
        # Each job has its own cancellation and transport-cache identity; late
        # work from the previous job must retain its previous stop signal.
        self.stop_event = threading.Event()
        self._pipeline_stop_emitted = False

    def _emit_pipeline_stopped_if_ready(self, imgtrans_running: bool):
        if not self.isStopRequested() or self._pipeline_stop_emitted:
            return
        if imgtrans_running or self.translate_thread.isRunning():
            return
        self._pipeline_stop_emitted = True
        self.pipeline_stopped.emit()

    @property
    def textdetector(self) -> TextDetectorBase:
        return self.textdetect_thread.textdetector

    @property
    def ocr(self) -> OCRBase:
        return self.ocr_thread.ocr
    
    @property
    def translator(self) -> BaseTranslator:
        return self.translate_thread.translator

    @property
    def inpainter(self) -> InpainterBase:
        return self.inpaint_thread.inpainter

    def runImgtransPipeline(
        self,
        imgtrans_proj: ProjImgTrans,
        pages_to_process=None,
    ):
        self.imgtrans_proj = imgtrans_proj
        self.pages_to_process = pages_to_process  # 保存需要处理的页面列表
        self.num_pages = len(self.imgtrans_proj.pages)
        self.clearStopRequest()
        # 创建处理索引到实际页面索引的映射
        self.process_idx_to_page_idx = {}
        self.job = self._imgtrans_pipeline
        self.start()
    
    def requestStop(self):
        """请求停止当前任务"""
        self.stop_event.set()

    def _stop_on_stage_failure(
        self,
        exception: ModuleRunError,
        error_msg: str,
        exception_type: str,
        page_key: str = None,
    ):
        _create_page_error_dialog(
            exception,
            error_msg,
            exception_type,
            page_key,
            self.tr('Page'),
        )
        self.requestStop()

    def runBlktransPipeline(
        self,
        blk_list: List[TextBlock],
        mode: int,
        blk_ids: List[int],
        *,
        page_key: str = None,
    ):
        self.clearStopRequest()
        self.job = lambda : self._blktrans_pipeline(
            blk_list,
            mode,
            blk_ids,
            page_key=page_key,
        )
        self.start()

    def _translate_textblocks(
        self,
        blk_list: List[TextBlock],
        *,
        project: ProjImgTrans = None,
        page_key: str = None,
        full_page: bool = False,
    ) -> bool:
        translator = self.translate_thread.module or self.translate_thread.translator
        if translator is None:
            _create_page_error_dialog(
                RuntimeError('Translator is not loaded.'),
                self.tr('Translation Failed.'),
                'TranslationFailed',
                page_key,
                self.tr('Page'),
            )
            return False
        if hasattr(translator, 'set_stop_event'):
            translator.set_stop_event(self.stop_event)
        try:
            translator.translate_textblk_lst(
                blk_list,
                project=project,
                page_key=page_key,
                full_page=full_page,
            )
            return True
        except LLMUserActionRequiredError as e:
            _show_llm_user_action_required_dialog(
                e,
                self.tr('Translation Failed.'),
                'TranslationFailed',
                page_key,
                self.tr('Page'),
            )
            self.requestStop()
        except LLMRequestStopped:
            LOGGER.info('Translation stopped by user.')
        except Exception as e:
            _create_page_error_dialog(
                e,
                self.tr('Translation Failed.'),
                'TranslationFailed',
                page_key,
                self.tr('Page'),
            )
        return False

    def _translate_full_page(
        self,
        project: ProjImgTrans,
        page_key: str,
        blk_list: List[TextBlock],
    ) -> bool:
        project.begin_full_page_translation(page_key)
        success = self._translate_textblocks(
            blk_list,
            project=project,
            page_key=page_key,
            full_page=True,
        )
        if success:
            _mark_translation_finished(project, page_key, self.translator)
        return success

    def _blktrans_pipeline(
        self,
        blk_list: List[TextBlock],
        mode: int,
        blk_ids: List[int],
        *,
        page_key: str = None,
    ):
        tgt_img = self.imgtrans_proj.img_array if self.imgtrans_proj is not None else None
        tgt_mask = self.imgtrans_proj.mask_array if self.imgtrans_proj is not None else None
        if tgt_img is None:
            self.finish_blktrans.emit(mode, blk_ids)
            return
        if page_key is None:
            page_key = getattr(self.imgtrans_proj, 'current_img', None)
        if mode >= 0 and mode < 3:
            ocr_module = self.ocr_thread.module
            if hasattr(ocr_module, 'set_stop_event'):
                ocr_module.set_stop_event(self.stop_event)
            try:
                self.ocr_thread.run_ocr_sync(
                    lambda: ocr_module.run_ocr(tgt_img, blk_list, split_textblk=True)
                )
            except LLMUserActionRequiredError as e:
                _show_llm_user_action_required_dialog(
                    e,
                    self.tr('OCR Failed.'),
                    'OCRFailed',
                    page_key,
                    self.tr('Page'),
                )
                self.requestStop()
                self.finish_blktrans.emit(mode, blk_ids)
                return
            except LLMRequestStopped:
                LOGGER.info('OCR stopped by user.')
                self.finish_blktrans.emit(mode, blk_ids)
                return
            except ModuleRunError as e:
                _create_page_error_dialog(
                    e,
                    self.tr('OCR Failed.'),
                    'OCRFailed',
                    page_key,
                    self.tr('Page'),
                )
                self.finish_blktrans.emit(mode, blk_ids)
                return
            self.finish_blktrans.emit(mode, blk_ids)

        if mode != 0 and mode < 3:
            success = self._translate_textblocks(
                blk_list,
                project=self.imgtrans_proj,
                page_key=page_key,
            )
            # A selected run completes the page only when no source-bearing block
            # is still waiting for a translation.
            if success and page_key is not None:
                page = self.imgtrans_proj.pages.get(page_key)
                if page is not None and all(
                    not block.get_text().strip()
                    or bool(str(getattr(block, 'translation', '') or '').strip())
                    for block in page
                ):
                    _mark_translation_finished(
                        self.imgtrans_proj,
                        page_key,
                        self.translator,
                    )
            self.finish_blktrans.emit(mode, blk_ids)
        if self.isStopRequested():
            return
        if mode > 1:
            if hasattr(self.inpaint_thread.inpainter, 'set_stop_event'):
                self.inpaint_thread.inpainter.set_stop_event(self.stop_event)
            to_inpaint = self.imgtrans_proj.inpainted_array
            im_h, im_w = tgt_img.shape[:2]
            inpainter_name = getattr(self.inpainter, 'name', cfg_module.inpainter)
            padding = pcfg.drawpanel.qwen_padding if inpainter_name == 'qwen-image-2-1-turbo' else None
            options = {'qwen_padding': padding} if padding is not None else {}
            maskseg_method = region_mask if inpainter_name == LLM_INPAINT_KEY else get_maskseg_method()
            progress_prod = 100. / len(blk_list) if len(blk_list) > 0 else 0
            for ii, blk in enumerate(blk_list):
                if self.isStopRequested():
                    break
                xyxy_ori = np.array(blk.xyxy, dtype=np.int64)
                xyxy_ori[::2] = np.clip(xyxy_ori[::2], 0, im_w)
                xyxy_ori[1::2] = np.clip(xyxy_ori[1::2], 0, im_h)
                edit_rect = xyxy_ori.tolist()
                ox1, oy1, ox2, oy2 = edit_rect
                blk.region_inpaint_dict = None
                if oy2 - oy1 > 2 and ox2 - ox1 > 2:
                    x1, y1, x2, y2 = enlarge_window(edit_rect, im_w, im_h)
                    im = np.copy(to_inpaint[y1: y2, x1: x2])
                    inpaint_mask_array, _, _ = maskseg_method(im, mask=tgt_mask[y1: y2, x1: x2])
                    mask = self.post_process_mask(inpaint_mask_array)
                    if padding is not None:
                        # Keep segmentation independent of Qwen's context. Nearby
                        # lettering in the extra margin is reference artwork only.
                        mask = mask[oy1 - y1:oy2 - y1, ox1 - x1:ox2 - x1]
                    if mask.any():
                        if padding is not None:
                            im, mask, (x1, y1, x2, y2), alpha_region = inpaint_crop(
                                to_inpaint, mask, edit_rect, padding, alpha_bounds=(x1, y1, x2, y2),
                            )
                            options['alpha_region'] = alpha_region
                        try:
                            inpainted = self.inpainter.inpaint(im, mask, **options)
                        except LLMUserActionRequiredError as e:
                            _show_llm_user_action_required_dialog(
                                e,
                                self.tr('Inpainting Failed.'),
                                'InpaintFailed',
                                page_key,
                                self.tr('Page'),
                            )
                            self.requestStop()
                            self.finish_blktrans.emit(mode, blk_ids)
                            return
                        except LLMRequestStopped:
                            LOGGER.info('Inpainting stopped by user.')
                            self.requestStop()
                            self.finish_blktrans.emit(mode, blk_ids)
                            return
                        rx1, ry1 = max(0, ox1 - x1), max(0, oy1 - y1)
                        rx2, ry2 = min(x2 - x1, ox2 - x1), min(y2 - y1, oy2 - y1)
                        if ry2 > ry1 and rx2 > rx1:
                            # Keep undo/redo from retaining the whole context window.
                            region = np.s_[ry1:ry2, rx1:rx2]
                            blk.region_inpaint_dict = {
                                'img': im[region].copy(),
                                'mask': mask[region].copy(),
                                'inpaint_rect': edit_rect,
                                'inpainted': inpainted[region].copy(),
                            }
                    self.finish_blktrans_stage.emit('inpaint', int((ii+1) * progress_prod))
        self.finish_blktrans.emit(mode, blk_ids)

    def _imgtrans_pipeline(self) -> None:
        self.detect_counter = 0
        self.ocr_counter = 0
        self.translate_counter = 0
        self.inpaint_counter = 0
        
        # 如果指定了pages_to_process，只处理这些页面
        all_pages = list(self.imgtrans_proj.pages.keys())
        if self.pages_to_process is not None and len(self.pages_to_process) > 0:
            pages_to_iterate = self.pages_to_process
            self.num_pages = num_pages = len(self.pages_to_process)
            # 建立处理索引到实际页面索引的映射
            for process_idx, page_name in enumerate(pages_to_iterate):
                if page_name in all_pages:
                    self.process_idx_to_page_idx[process_idx] = all_pages.index(page_name)
            LOGGER.info(f'Processing specific pages: {len(pages_to_iterate)} pages')
        else:
            pages_to_iterate = all_pages
            self.num_pages = num_pages = len(self.imgtrans_proj.pages)
            # 处理索引等于实际页面索引
            for i in range(num_pages):
                self.process_idx_to_page_idx[i] = i
            LOGGER.info(f'Processing all {num_pages} pages')
        if cfg_module.enable_translate and self.translator is not None:
            describe_run = getattr(
                self.translator,
                'translation_run_description',
                None,
            )
            if callable(describe_run):
                try:
                    LOGGER.info(describe_run())
                except Exception as error:
                    # Diagnostics must never make an otherwise valid run fail.
                    LOGGER.debug(
                        f'Unable to describe translation run settings: {error}'
                    )
        self.textdetect_thread.num_process_pages = self.num_pages
        self.ocr_thread.num_process_pages = self.num_pages
        self.inpaint_thread.num_process_pages = self.num_pages
        self.translate_thread.num_process_pages = self.num_pages

        low_vram_trans = False
        if self.translator is not None:
            low_vram_trans = self.translator.low_vram_mode
            self.parallel_trans = not self.translator.is_computational_intensive() and not low_vram_trans
        else:
            self.parallel_trans = False
        if self.parallel_trans and cfg_module.enable_translate:
            self.translate_thread.runTranslatePipeline(self.imgtrans_proj, self.stop_event)

        for imgname in pages_to_iterate:
            
            # 检查是否请求停止
            if self.isStopRequested():
                LOGGER.info('Image translation pipeline stopped by user')
                break
                
            img = self.imgtrans_proj.read_img(imgname)
            mask = blk_list = None
            need_save_mask = False
            blk_removed: List[TextBlock] = []
            if cfg_module.enable_detect:
                # Detection can replace or reorder blocks, so old translations
                # are never compatible even if detection later fails.
                self.imgtrans_proj.begin_detection(imgname)
                try:
                    mask, blk_list = self.textdetector.detect(img, self.imgtrans_proj)
                    need_save_mask = True
                except ModuleRunError as e:
                    self._stop_on_stage_failure(
                        e,
                        self.tr('Text Detection Failed.'),
                        'TextDetectFailed',
                        imgname,
                    )
                    break
                self.detect_counter += 1
                if pcfg.module.keep_exist_textlines:
                    blk_list = self.imgtrans_proj.pages[imgname] + blk_list
                    blk_list = sort_regions(blk_list)
                    existed_mask = self.imgtrans_proj.load_mask_by_imgname(imgname)
                    if existed_mask is not None:
                        mask = np.bitwise_or(mask, existed_mask)
                self.imgtrans_proj.pages[imgname] = blk_list

                if mask is not None and not cfg_module.enable_ocr:
                    self.imgtrans_proj.save_mask(imgname, mask)
                    need_save_mask = False
                    
                self.imgtrans_proj.update_page_progress(imgname, RunStatus.FIN_DET)
                self.update_detect_progress.emit(self.detect_counter)

            if blk_list is None:
                blk_list = self.imgtrans_proj.pages[imgname] if imgname in self.imgtrans_proj.pages else []

            if cfg_module.enable_ocr:
                if hasattr(self.ocr, 'set_stop_event'):
                    self.ocr.set_stop_event(self.stop_event)
                try:
                    # full_page is an LLMOCR-only extension; preserve the
                    # historical two-argument contract for custom OCR modules.
                    if getattr(self.ocr, 'name', '') == LLM_OCR_KEY:
                        ocr_result = self.ocr_thread.run_ocr_sync(
                            lambda: self.ocr.run_ocr(
                                img,
                                blk_list,
                                full_page=True,
                            )
                        )
                    else:
                        ocr_result = self.ocr_thread.run_ocr_sync(
                            lambda: self.ocr.run_ocr(img, blk_list)
                        )
                    if isinstance(ocr_result, list):
                        blk_list = ocr_result
                    if mask is None:
                        mask = self.imgtrans_proj.load_mask_by_imgname(imgname)
                    blk_list, mask = self._recover_missed_sfx(img, blk_list, mask)
                    self.imgtrans_proj.pages[imgname] = blk_list
                    if mask is not None:
                        need_save_mask = True
                    self.ocr_counter += 1

                    if pcfg.restore_ocr_empty:
                        blk_list_updated = []
                        for blk in blk_list:
                            text = blk.get_text()
                            if text_is_empty(text):
                                blk_removed.append(blk)
                            else:
                                blk_list_updated.append(blk)

                        if len(blk_removed) > 0:
                            blk_list.clear()
                            blk_list += blk_list_updated

                            if mask is None:
                                mask = self.imgtrans_proj.load_mask_by_imgname(imgname)
                            if mask is not None:
                                inpainted = None
                                if not cfg_module.enable_inpaint:
                                    inpainted = self.imgtrans_proj.load_inpainted_by_imgname(imgname)
                                for blk in blk_removed:
                                    xywh = blk.bounding_rect()
                                    blk_mask, xyxy = get_block_mask(xywh, mask, blk.angle)
                                    if blk_mask is not None:
                                        x1, y1, x2, y2 = xyxy
                                        if inpainted is not None:
                                            # blk_mask can be a view; restore before clearing it.
                                            mskpnt = np.where(blk_mask)
                                            inpainted[y1: y2, x1: x2][mskpnt] = img[y1: y2, x1: x2][mskpnt]
                                        mask[y1: y2, x1: x2] = 0
                                        need_save_mask = True
                                if inpainted is not None and need_save_mask:
                                    self.imgtrans_proj.save_inpainted(imgname, inpainted)
                                if need_save_mask:
                                    self.imgtrans_proj.save_mask(imgname, mask)
                                    need_save_mask = False
                except LLMUserActionRequiredError as e:
                    _show_llm_user_action_required_dialog(
                        e,
                        self.tr('OCR Failed.'),
                        'OCRFailed',
                        imgname,
                        self.tr('Page'),
                    )
                    self.requestStop()
                    break
                except LLMRequestStopped:
                    LOGGER.info('OCR stopped by user.')
                    self.requestStop()
                    break
                except ModuleRunError as e:
                    self._stop_on_stage_failure(
                        e,
                        self.tr('OCR Failed.'),
                        'OCRFailed',
                        imgname,
                    )
                    break
                self.imgtrans_proj.update_page_progress(imgname, RunStatus.FIN_OCR)
                self.update_ocr_progress.emit(self.ocr_counter)

            if need_save_mask and mask is not None:
                self.imgtrans_proj.save_mask(imgname, mask)
                need_save_mask = False

            # Headless mode uses this same router; it has no translation-only branch.
            if cfg_module.enable_translate:
                if self.parallel_trans:
                    self.translate_thread.push_pagekey_queue(imgname)
                elif not low_vram_trans:
                    self._translate_full_page(
                        self.imgtrans_proj,
                        imgname,
                        blk_list,
                    )
                    if self.isStopRequested():
                        break
                    self.translate_counter += 1
                    self.update_translate_progress.emit(self.translate_counter)

            if self.isStopRequested():
                LOGGER.info('Image translation pipeline stopped.')
                break
                        
            if cfg_module.enable_inpaint:
                if hasattr(self.inpainter, 'set_stop_event'):
                    self.inpainter.set_stop_event(self.stop_event)
                if mask is None:
                    mask = self.imgtrans_proj.load_mask_by_imgname(imgname)
                    
                if mask is not None or cfg_module.inpainter == LLM_INPAINT_KEY:
                    try:
                        _tighten_sfx_blocks(img, blk_list)
                        if mask is not None:
                            for blk in blk_list:
                                if _sfx_letters(blk):
                                    mask = _paint_sfx_mask(img, mask, blk)
                        inpainted = self.inpainter.inpaint(img, mask, blk_list)
                        inpainted = _erase_edge_caption_ink(img, inpainted, blk_list)
                        inpainted = _erase_bubble_remnants(img, inpainted, blk_list)
                        inpainted = _restore_cleared_art(img, inpainted, blk_list)
                        inpainted = _repair_caption_frames(img, inpainted)
                        inpainted = _erase_bubble_remnants(img, inpainted, blk_list)
                        inpainted = _restore_bubble_outlines(img, inpainted, blk_list)
                        inpainted = _rebuild_sfx_background(img, inpainted, blk_list)
                        inpainted = _erase_sfx_remnants(img, inpainted, blk_list)
                        inpainted = _erase_empty_letter_marks(img, inpainted, blk_list)
                        inpainted = _restore_bubble_outlines(img, inpainted, blk_list)
                        self.imgtrans_proj.save_inpainted(imgname, inpainted)
                    except LLMUserActionRequiredError as e:
                        _show_llm_user_action_required_dialog(
                            e,
                            self.tr('Inpainting Failed.'),
                            'InpaintFailed',
                            imgname,
                            self.tr('Page'),
                        )
                        self.requestStop()
                        break
                    except LLMRequestStopped:
                        LOGGER.info('Inpainting stopped by user.')
                        self.requestStop()
                        break
                    except Exception as e:
                        _create_page_error_dialog(
                            e,
                            self.tr('Inpainting Failed.'),
                            'InpaintFailed',
                            imgname,
                            self.tr('Page'),
                        )
                    
                self.inpaint_counter += 1
                self.imgtrans_proj.update_page_progress(imgname, RunStatus.FIN_INPAINT)
                self.update_inpaint_progress.emit(self.inpaint_counter)
            else:
                if len(blk_removed) > 0:
                    self.imgtrans_proj.load_mask_by_imgname
        
        if cfg_module.enable_translate and low_vram_trans and not self.isStopRequested():
            unload_modules(self, ['textdetector', 'inpainter', 'ocr'])
            for imgname in pages_to_iterate:
                # 检查是否请求停止
                if self.isStopRequested():
                    LOGGER.info('Translation stopped by user')
                    break
                    
                blk_list = self.imgtrans_proj.pages[imgname]
                self._translate_full_page(
                    self.imgtrans_proj,
                    imgname,
                    blk_list,
                )
                if self.isStopRequested():
                    break
                self.translate_counter += 1
                self.update_translate_progress.emit(self.translate_counter)

        self._emit_pipeline_stopped_if_ready(imgtrans_running=False)

    def _recover_missed_sfx(self, img: np.ndarray, blk_list: List[TextBlock], mask):
        source = str(getattr(pcfg.module, "translate_source", "") or "")
        if source.lower() not in {"english", "en", "ingilizce"}:
            return blk_list, mask
        if img is None or self.ocr is None:
            return blk_list, mask
        spoken = [blk for blk in blk_list if (blk.get_text() or "").strip()]
        boxes = _missed_sfx_boxes(img, spoken)
        if not boxes:
            return blk_list, mask
        candidates = []
        im_h, im_w = img.shape[:2]
        for x1, y1, x2, y2 in boxes:
            px1, py1 = max(0, x1 - 8), max(0, y1 - 8)
            px2, py2 = min(im_w, x2 + 8), min(im_h, y2 + 8)
            candidates.append(TextBlock(
                xyxy=[px1, py1, px2, py2],
                lines=[[[px1, py1], [px2, py1], [px2, py2], [px1, py2]]],
            ))
        try:
            self.ocr_thread.run_ocr_sync(lambda: self.ocr.run_ocr(img, candidates))
        except Exception as exc:
            LOGGER.warning(f"Missed text recovery failed: {exc}")
            return blk_list, mask
        from ballontranslator.utils.translation_polish import _SFX
        known = {re.sub(r"[^A-Z]", "", (blk.get_text() or "").upper()) for blk in spoken}
        chosen = {}
        for block, box in zip(candidates, boxes):
            letters = re.sub(r"[^A-Za-z]", "", block.get_text() or "").upper()
            if letters not in _SFX:
                continue
            if letters in known:
                continue
            if _sfx_claimed(spoken, *box):
                continue
            score = _sfx_ink_score(img, box)
            previous = chosen.get(letters)
            if previous is None or score > previous[0]:
                chosen[letters] = (score, block, box)
        added = []
        for letters, (_score, block, box) in chosen.items():
            x1, y1, x2, y2 = box
            block.xyxy = [x1, y1, x2, y2]
            block.lines = [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]]]
            block.text = letters
            block.label = "recovered-sfx"
            _tighten_sfx_block(img, block)
            added.append(block)
            mask = _paint_sfx_mask(img, mask, block)
        if added:
            blk_list = list(blk_list) + added
            LOGGER.info("Recovered missed text: " + ", ".join(blk.get_text() for blk in added))
        return blk_list, mask

    def detect_finished(self) -> bool:
        if self.imgtrans_proj is None:
            return True
        return self.detect_counter == self.num_pages or not cfg_module.enable_detect

    def ocr_finished(self) -> bool:
        if self.imgtrans_proj is None:
            return True
        return self.ocr_counter == self.num_pages or not cfg_module.enable_ocr

    def translate_finished(self) -> bool:
        if self.imgtrans_proj is None \
            or not cfg_module.enable_ocr \
            or not cfg_module.enable_translate:
            return True
        if self.parallel_trans:
            # 检查翻译计数器是否达到需要处理的页面数
            return self.translate_thread.finished_counter >= self.num_pages
        return self.translate_counter == self.num_pages or not cfg_module.enable_translate

    def inpaint_finished(self) -> bool:
        if self.imgtrans_proj is None or not cfg_module.enable_inpaint:
            return True
        return self.inpaint_counter == self.num_pages or not cfg_module.enable_inpaint

    def run(self):
        try:
            if self.job is not None:
                self.job()
        except LLMUserActionRequiredError as e:
            _show_llm_user_action_required_dialog(
                e,
                self.tr('Image translation failed.'),
                'ImageTranslationFailed',
            )
            self.requestStop()
            self._emit_pipeline_stopped_if_ready(imgtrans_running=False)
        except LLMRequestStopped:
            LOGGER.info('Image translation task stopped by user.')
            self._emit_pipeline_stopped_if_ready(imgtrans_running=False)
        except Exception as e:
            create_error_dialog(e, self.tr('Image translation failed.'), 'ImageTranslationFailed')
        finally:
            self.job = None

    def recent_finished_index(self, ref_counter: int) -> int:
        if cfg_module.enable_detect:
            ref_counter = min(ref_counter, self.detect_counter)
        if cfg_module.enable_ocr:
            ref_counter = min(ref_counter, self.ocr_counter)
        if cfg_module.enable_inpaint:
            ref_counter = min(ref_counter, self.inpaint_counter)
        if cfg_module.enable_translate:
            if self.parallel_trans:
                ref_counter = min(ref_counter, self.translate_thread.finished_counter)
            else:
                ref_counter = min(ref_counter, self.translate_counter)

        process_idx = ref_counter - 1
        # 将处理索引转换为实际页面索引
        if hasattr(self, 'process_idx_to_page_idx') and process_idx in self.process_idx_to_page_idx:
            return self.process_idx_to_page_idx[process_idx]
        return process_idx


def unload_modules(self, module_names):
    model_deleted = False
    for module in module_names:
        module: BaseModule = getattr(self, module)
        if module is not None:
            module_deleted = module.unload_model()
            model_deleted = model_deleted or module_deleted
    if model_deleted:
        soft_empty_cache()


class ModuleManager(QObject):
    imgtrans_proj: ProjImgTrans = None

    canvas_inpaint_finished = Signal(dict)
    canvas_inpaint_failed = Signal()
    inpaint_th_finished = Signal()

    imgtrans_pipeline_finished = Signal()
    blktrans_pipeline_finished = Signal(int, list)
    page_trans_finished = Signal(int)
    module_selection_changed = Signal(str, str)

    is_waiting_th = False
    block_set_inpainter = False

    def __init__(self, 
                 imgtrans_proj: ProjImgTrans,
                 *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.imgtrans_proj = imgtrans_proj
        self._pending_canvas_inpaint: Optional[dict] = None
        self._canvas_inpaint_request: Optional[dict] = None
        self.check_inpaint_fin_timer = QTimer(self)
        self.check_inpaint_fin_timer.timeout.connect(self.check_inpaint_th_finished)
        self.prepare_msgbox: ProgressMessageBox = None
        self._preparing_thread: ModuleThread = None
        self._pending_prepare_queue = []
        self._pending_prepare_success = None
        self._pending_prepare_failure = None
        self._pending_batch_package_queue = []
        self._pending_batch_package_success = None
        self._pending_batch_package_failure = None
        self._package_install_retried = set()
        self.package_install_thread: PackageInstallThread = None
        self.config_panel: ConfigPanel = None
        self.parent_widget = None

    def setupThread(
        self,
        config_panel: ConfigPanel,
        imgtrans_progress_msgbox: ImgtransProgressMessageBox,
        parent_widget=None,
    ):
        self.config_panel = config_panel
        self.parent_widget = parent_widget
        self.textdetect_thread = TextDetectThread()

        self.ocr_thread = OCRThread()
        
        self.translate_thread = TranslateThread()
        self.translate_thread.progress_changed.connect(self.on_update_translate_progress)

        self.inpaint_thread = InpaintThread()
        self.inpaint_thread.finish_inpaint.connect(self.on_finish_inpaint)
        self.inpaint_thread.inpaint_failed.connect(self.on_canvas_inpaint_failed)
        self.inpaint_thread.finished.connect(self._continue_canvas_inpaint)

        self.prepare_msgbox = ProgressMessageBox(self.tr('Preparing module: '), True, parent_widget)
        self.prepare_msgbox.stop_clicked.connect(self.cancelModulePreparation)

        for module_thread in [self.textdetect_thread, self.ocr_thread, self.translate_thread, self.inpaint_thread]:
            module_thread.module_prepare_progress.connect(self.on_module_prepare_progress)
            module_thread.finish_set_module.connect(lambda th=module_thread: self.on_module_prepare_finished(th))
            module_thread.finished.connect(self._continue_pending_prepare)
        self.ocr_thread.ocr_server_started.connect(self._continue_pending_prepare)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.ocr_thread.stop_ocr_server)

        self.package_install_thread = PackageInstallThread()
        self.package_install_thread.package_prepare_progress.connect(self.on_module_prepare_progress)
        self.package_install_thread.finish_install.connect(self.on_batch_package_install_finished)

        self.progress_msgbox = imgtrans_progress_msgbox
        self.progress_msgbox.stop_clicked.connect(self.stopImgtransPipeline)

        self.imgtrans_thread = ImgtransThread(self.textdetect_thread, self.ocr_thread, self.translate_thread, self.inpaint_thread)
        self.imgtrans_thread.imgtrans_proj = self.imgtrans_proj
        self.imgtrans_thread.update_detect_progress.connect(self.on_update_detect_progress)
        self.imgtrans_thread.update_ocr_progress.connect(self.on_update_ocr_progress)
        self.imgtrans_thread.update_translate_progress.connect(self.on_update_translate_progress)
        self.imgtrans_thread.update_inpaint_progress.connect(self.on_update_inpaint_progress)
        self.imgtrans_thread.finish_blktrans_stage.connect(self.on_finish_blktrans_stage)
        self.imgtrans_thread.finish_blktrans.connect(self.on_finish_blktrans)
        self.imgtrans_thread.pipeline_stopped.connect(self.on_imgtrans_thread_stopped)
        self.imgtrans_thread.finished.connect(self._continue_canvas_inpaint)

        merge_config_module_params(
            cfg_module.translator_params, GET_VALID_TRANSLATORS(), TRANSLATORS.get)
        merge_config_module_params(
            cfg_module.inpainter_params, GET_VALID_INPAINTERS(), INPAINTERS.get)
        merge_config_module_params(
            cfg_module.textdetector_params, GET_VALID_TEXTDETECTORS(), TEXTDETECTORS.get)
        merge_config_module_params(
            cfg_module.ocr_params, GET_VALID_OCR(), OCR.get)

        config_panel.unload_models.connect(self.unload_all_models)
        config_panel.prepare_selected_modules.connect(self.prepareSelectedModules)
        config_panel.reinstall_torch.connect(self.reinstallTorch)


    def _thread_for_module_key(self, module_key: str) -> ModuleThread:
        return {
            'textdetector': self.textdetect_thread,
            'ocr': self.ocr_thread,
            'translator': self.translate_thread,
            'inpainter': self.inpaint_thread,
        }[module_key]

    def _setter_for_module_key(self, module_key: str):
        return {
            'textdetector': self.setTextDetector,
            'ocr': self.setOCR,
            'translator': self.setTranslator,
            'inpainter': self.setInpainter,
        }[module_key]

    def _registry_for_module_key(self, module_key: str) -> Registry:
        return {
            'textdetector': TEXTDETECTORS,
            'ocr': OCR,
            'translator': TRANSLATORS,
            'inpainter': INPAINTERS,
        }[module_key]

    def _module_ready(self, module_key: str, module_name: str) -> bool:
        thread = self._thread_for_module_key(module_key)
        module = thread.module
        return module is not None and module.name == module_name and module.all_model_loaded()

    def translator_metadata(self, translator: str = None):
        if translator is None:
            translator = cfg_module.translator
        if self.translator is not None and self.translator.name == translator:
            src_list = self.translator.supported_src_list
            tgt_list = self.translator.supported_tgt_list
            source = self.translator.lang_source
            target = self.translator.lang_target
        else:
            spec = TRANSLATORS.get_spec(translator)
            default_langs = list(modules.translators.LANGMAP_GLOBAL.keys())
            src_list = spec.supported_src_list if spec is not None and spec.supported_src_list else default_langs
            tgt_list = spec.supported_tgt_list if spec is not None and spec.supported_tgt_list else default_langs
            if not src_list:
                src_list = default_langs
            if not tgt_list:
                tgt_list = default_langs
            source = cfg_module.translate_source if cfg_module.translate_source in src_list else src_list[0]
            target = cfg_module.translate_target if cfg_module.translate_target in tgt_list else tgt_list[0]
        return {
            'name': translator,
            'supported_src_list': src_list,
            'supported_tgt_list': tgt_list,
            'lang_source': source,
            'lang_target': target,
        }

    def _prepare_modules_then(self, required_modules: List[tuple], on_success: Callable, on_failure: Callable = None):
        # RUN may need several stages; prepare them serially to keep one modal dialog.
        queue = [
            (module_key, module_name) for module_key, module_name in required_modules
            if self._thread_for_module_key(module_key).isRunning()
            or not self._module_ready(module_key, module_name)
        ]
        if not queue:
            on_success()
            return
        missing_modules = self._missing_module_requirements_for_modules(queue)
        if missing_modules:
            self._handle_batch_missing_packages(queue, missing_modules, on_success, on_failure)
            return
        self._begin_prepare_queue(queue, on_success, on_failure)

    def _begin_prepare_queue(self, queue: List[tuple], on_success: Callable, on_failure: Callable = None):
        self._package_install_retried.clear()
        self._pending_prepare_queue = queue
        self._pending_prepare_success = on_success
        self._pending_prepare_failure = on_failure
        self._continue_pending_prepare()

    def _missing_module_requirements_for_modules(self, required_modules: List[tuple]) -> List[MissingModuleRequirements]:
        module_specs = []
        for module_key, module_name in required_modules:
            spec = self._registry_for_module_key(module_key).get_spec(module_name)
            if spec is None:
                continue
            module_specs.append((module_key, module_name, spec))
        return collect_missing_module_requirements(module_specs, create_package_manager())

    def _continue_pending_prepare(self) -> None:
        if self._pending_prepare_success is None and self._pending_prepare_failure is None:
            return
        while self._pending_prepare_queue:
            module_key, module_name = self._pending_prepare_queue[0]
            # A preparation signal can arrive before native work leaves run().
            thread = self._thread_for_module_key(module_key)
            if thread.isRunning() and not getattr(thread, "serving_ocr", False):
                return
            if self._module_ready(module_key, module_name):
                self._pending_prepare_queue.pop(0)
                continue
            self._setter_for_module_key(module_key)(module_name)
            return

        on_success = self._pending_prepare_success
        self._pending_prepare_success = None
        self._pending_prepare_failure = None
        self._package_install_retried.clear()
        if on_success is not None:
            on_success()

    @staticmethod
    def _combined_missing_requirements(missing_modules: List[MissingModuleRequirements]) -> List[str]:
        """Return a de-duplicated install list for a batch of modules.

        >>> items = [
        ...     MissingModuleRequirements('ocr', 'mit48px', ['torch', 'einops']),
        ...     MissingModuleRequirements('textdetector', 'ctd', ['torch', 'torchvision']),
        ... ]
        >>> ModuleManager._combined_missing_requirements(items)
        ['torch', 'einops', 'torchvision']
        """

        return list(dict.fromkeys(
            requirement
            for missing_module in missing_modules
            for requirement in missing_module.requirements
        ))

    @staticmethod
    def _missing_modules_text(missing_modules: List[MissingModuleRequirements]) -> str:
        """Format missing packages for the batch install dialog.

        >>> item = MissingModuleRequirements('ocr', 'mit48px', ['torch', 'einops'])
        >>> ModuleManager._missing_modules_text([item])
        'ocr/mit48px: torch, einops'
        """

        return '\n'.join(
            f'{item.module_key}/{item.module_name}: {", ".join(item.requirements)}'
            for item in missing_modules
        )

    def _install_and_auto_install_checked(self, msgbox: QMessageBox, install_btn, auto_install_checker: QCheckBox) -> bool:
        should_install = msgbox.clickedButton() is install_btn
        if should_install and auto_install_checker.isChecked():
            pcfg.package_manager.auto_install_missing_packages = True
            if self.config_panel is not None and not self.config_panel.package_auto_install_checker.isChecked():
                self.config_panel.package_auto_install_checker.setChecked(True)
            save_config()
        return should_install

    def _handle_batch_missing_packages(
        self,
        queue: List[tuple],
        missing_modules: List[MissingModuleRequirements],
        on_success: Callable,
        on_failure: Callable = None,
    ):
        requirements = self._combined_missing_requirements(missing_modules)
        missing_text = self._missing_modules_text(missing_modules)

        if pcfg.package_manager.auto_install_missing_packages:
            self._install_batch_missing_packages(queue, requirements, on_success, on_failure)
            return

        if shared.HEADLESS:
            LOGGER.error(f'Selected modules require package(s):\n{missing_text}')
            if on_failure is not None:
                on_failure()
            return

        if self._ask_install_missing_package_batch(missing_modules, requirements):
            self._install_batch_missing_packages(queue, requirements, on_success, on_failure)
            return

        if on_failure is not None:
            on_failure()

    def _ask_install_missing_package_batch(
        self,
        missing_modules: List[MissingModuleRequirements],
        requirements: List[str],
    ) -> bool:
        command_preview = create_package_manager().preview_command(requirements)
        msgbox = QMessageBox()
        msgbox.setIcon(QMessageBox.Question)
        msgbox.setWindowTitle(self.tr('Missing packages'))
        msgbox.setText(
            self.tr('Selected modules require missing package(s):\n{modules}').format(
                modules=self._missing_modules_text(missing_modules),
            )
        )
        msgbox.setInformativeText(self.tr('Install the missing package(s) now?'))
        msgbox.setDetailedText(command_preview)
        install_btn = msgbox.addButton(self.tr('Install'), QMessageBox.AcceptRole)
        msgbox.addButton(self.tr('Not Now'), QMessageBox.RejectRole)
        auto_install_checker = QCheckBox(self.tr("Install all missing packages and don't show again"))
        msgbox.setCheckBox(auto_install_checker)
        msgbox.exec()
        return self._install_and_auto_install_checked(msgbox, install_btn, auto_install_checker)

    def _install_batch_missing_packages(
        self,
        queue: List[tuple],
        requirements: List[str],
        on_success: Callable,
        on_failure: Callable = None,
    ):
        if self.package_install_thread is None:
            raise RuntimeError('Package install thread is not initialized.')
        if self.package_install_thread.isRunning():
            LOGGER.warning('Package installation is already running.')
            if on_failure is not None:
                on_failure()
            return
        accepted, torch_device, torch_cuda_version = self._confirm_torch_install_device(requirements)
        if not accepted:
            if on_failure is not None:
                on_failure()
            return
        self._pending_batch_package_queue = queue
        self._pending_batch_package_success = on_success
        self._pending_batch_package_failure = on_failure
        self._show_package_install_dialog(requirements)
        self.package_install_thread.installPackages(
            requirements,
            torch_device=torch_device,
            torch_cuda_version=torch_cuda_version,
        )

    def _confirm_torch_install_device(self, requirements: List[str]):
        if shared.HEADLESS:
            return True, None, None
        return confirm_torch_install_device(requirements, parent=self.parent_widget)

    def reinstallTorch(self) -> None:
        if self.package_install_thread is None or self.package_install_thread.isRunning():
            LOGGER.warning('Package installation is already running.')
            return
        accepted, torch_device, torch_cuda_version = confirm_torch_install_device(
            ['torch'], parent=self.config_panel,
        )
        if not accepted:
            return
        self.config_panel.setTorchInstalling()
        self._show_package_install_dialog(['torch'])
        if not self.package_install_thread.installPackages(
            ['torch'],
            torch_device=torch_device,
            torch_cuda_version=torch_cuda_version,
        ):
            self.config_panel.refreshTorchStatus()

    def _show_package_install_dialog(self, requirements: List[str]):
        if shared.HEADLESS:
            LOGGER.info(f'Installing package(s): {", ".join(requirements)}')
            return
        self.prepare_msgbox.zero_progress()
        self.prepare_msgbox.setTaskName(self.tr('Installing packages: '))
        self.prepare_msgbox.updateTaskProgress(0, self._installing_packages_summary(requirements))
        if self.prepare_msgbox.stop_button is not None:
            self.prepare_msgbox.stop_button.setEnabled(False)
            self.prepare_msgbox.stop_button.setText(self.tr('Installing...'))
        self.prepare_msgbox.setFixedWidth(self.progress_msgbox.sizeHint().width())
        self.prepare_msgbox.show_fitted()

    def on_batch_package_install_finished(self):
        if not shared.HEADLESS:
            self.prepare_msgbox.done(0)
        if self.config_panel is not None:
            self.config_panel.refreshTorchStatus()

        queue = self._pending_batch_package_queue
        on_success = self._pending_batch_package_success
        on_failure = self._pending_batch_package_failure
        self._pending_batch_package_queue = []
        self._pending_batch_package_success = None
        self._pending_batch_package_failure = None

        if self.package_install_thread.last_success:
            if shared.HEADLESS:
                self._begin_prepare_queue(queue, on_success, on_failure)
            else:
                QTimer.singleShot(0, lambda: self._begin_prepare_queue(queue, on_success, on_failure))
            return

        if self.package_install_thread.last_error is not None:
            create_error_dialog(
                self.package_install_thread.last_error,
                self.tr('Failed to install packages'),
                'InstallPackages:batch',
            )
        if on_failure is not None:
            on_failure()

    def _show_prepare_dialog(self, thread: ModuleThread, module_name: str):
        self._preparing_thread = thread
        if shared.HEADLESS:
            LOGGER.info(f'Preparing {thread.module_key} module: {module_name}')
            return
        # Match the RUN progress widget geometry/style for first-run preparation.
        self.prepare_msgbox.zero_progress()
        self.prepare_msgbox.setTaskName(self.tr('Preparing module: '))
        self.prepare_msgbox.updateTaskProgress(0, module_name)
        self.prepare_msgbox.setFixedWidth(self.progress_msgbox.sizeHint().width())
        self.prepare_msgbox.show_fitted()

    def cancelModulePreparation(self):
        if self._preparing_thread is not None:
            self._preparing_thread.requestCancelModuleInit()

    @staticmethod
    def _installing_packages_summary(requirements: List[str]) -> str:
        """Return a compact install summary for the modal progress panel.

        >>> ModuleManager._installing_packages_summary(['torch', 'torchvision'])
        'torch...'
        >>> ModuleManager._installing_packages_summary(['einops'])
        'einops'
        """

        reqs = list(dict.fromkeys(requirements))
        if not reqs:
            return 'packages'
        try:
            first = Requirement(reqs[0]).name
        except Exception:
            first = str(reqs[0])
        return first + ('...' if len(reqs) > 1 else '')

    def _package_download_progress_message(self, payload: dict):
        """Format installer download progress for the preparation dialog.

        >>> manager = ModuleManager.__new__(ModuleManager)
        >>> manager._package_download_progress_message({
        ...     'message': 'Downloading torch.whl',
        ...     'downloaded': 50,
        ...     'total': 100,
        ...     'speed': 25,
        ...     'eta': 2,
        ... })
        ('Downloading torch.whl', '50.0% | 25.0 B/s | ETA 0:00:02')
        """

        message = payload.get('message') or self.tr('Downloading package')
        downloaded = payload.get('downloaded') or 0
        total = payload.get('total')
        status = []
        if total:
            percent = downloaded / total * 100
            status.append(f'{percent:.1f}%')

        speed = payload.get('speed')
        if speed:
            status.append(self.tr('{speed}/s').format(speed=sizeof_fmt(speed)))
        eta = payload.get('eta')
        if eta is not None:
            status.append(self.tr('ETA {eta}').format(eta=self._format_duration(eta)))
        return message, ' | '.join(status)

    @staticmethod
    def _format_duration(seconds: int) -> str:
        seconds = max(int(seconds), 0)
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f'{hours}:{minutes:02d}:{seconds:02d}'

    def on_module_prepare_progress(self, payload: dict):
        # Download callbacks report bytes; imports/model-loads report coarse stages.
        event = payload.get('event', '')
        module_name = payload.get('module', '')
        message = payload.get('message', '')
        verbose_message = None
        path = payload.get('path') or payload.get('file') or ''
        if path:
            path = osp.basename(path)

        progress = {
            'checking_dependencies': 5,
            'module_file_group': 10,
            'file_check': 15,
            'file_start': 20,
            'archive_extract': 75,
            'archive_move': 85,
            'installing_packages': 25,
            'package_output': 25,
            'package_download_progress': 30,
            'importing': 88,
            'instantiating': 92,
            'loading_model': 96,
            'file_done': 100,
        }.get(event, 0)
        if event == 'file_progress':
            total = payload.get('total')
            downloaded = payload.get('downloaded') or 0
            if total:
                progress = max(20, min(74, int(downloaded / total * 54) + 20))
            else:
                progress = 35
        elif event == 'package_download_progress':
            message, verbose_message = self._package_download_progress_message(payload)
            total = payload.get('total')
            downloaded = payload.get('downloaded') or 0
            if total:
                progress = max(0, min(100, int(downloaded / total * 100)))
        elif event in {'installing_packages', 'package_output'}:
            verbose_message = ''
        if not message:
            message = path or module_name

        if shared.HEADLESS:
            if event in {'checking_dependencies', 'file_start', 'archive_extract', 'installing_packages', 'package_output', 'importing', 'loading_model'}:
                LOGGER.info(f'{message}: {event}')
            return
        if self.prepare_msgbox is not None:
            self.prepare_msgbox.updateTaskProgress(progress, message, verbose_message)

    def on_module_prepare_finished(self, thread: ModuleThread):
        if self._preparing_thread is thread:
            if not shared.HEADLESS:
                self.prepare_msgbox.done(0)
            self._preparing_thread = None

        if not thread.last_set_success and thread.last_missing_requirements:
            if self._handle_missing_packages(thread):
                return

        if self._pending_prepare_success is None and self._pending_prepare_failure is None:
            if not thread.last_set_success and thread.last_error is not None:
                self._show_module_prepare_failure(thread)
            return

        if thread.last_set_success:
            if shared.HEADLESS:
                self._continue_pending_prepare()
            else:
                # Let Qt finish closing the prepare dialog before showing RUN progress.
                QTimer.singleShot(0, self._continue_pending_prepare)
        else:
            self._show_module_prepare_failure(thread)
            self._finish_pending_prepare_failure()

    def _finish_pending_prepare_failure(self):
        on_failure = self._pending_prepare_failure
        self._pending_prepare_queue = []
        self._pending_prepare_success = None
        self._pending_prepare_failure = None
        self._package_install_retried.clear()
        if on_failure is not None:
            on_failure()

    def _clear_install_retry_if_standalone_prepare(self):
        if self._pending_prepare_success is None and self._pending_prepare_failure is None:
            self._package_install_retried.clear()

    def _handle_missing_packages(self, thread: ModuleThread) -> bool:
        requirements = list(dict.fromkeys(thread.last_missing_requirements))
        retry_key = (thread.module_key, thread.last_set_module_name, tuple(requirements))
        if retry_key in self._package_install_retried:
            self._show_module_prepare_failure(thread)
            if self._pending_prepare_success is not None or self._pending_prepare_failure is not None:
                self._finish_pending_prepare_failure()
            return True

        if pcfg.package_manager.auto_install_missing_packages:
            self._install_missing_packages_and_retry(thread, requirements, retry_key)
            return True

        if shared.HEADLESS:
            LOGGER.error(
                f'Module {thread.last_set_module_name} requires package(s): '
                f'{", ".join(requirements)}'
            )
            return False

        should_install = self._ask_install_missing_packages(thread, requirements)
        if should_install:
            self._install_missing_packages_and_retry(thread, requirements, retry_key)
            return True
        return False

    def _ask_install_missing_packages(self, thread: ModuleThread, requirements: List[str]) -> bool:
        command_preview = create_package_manager().preview_command(requirements)
        msgbox = QMessageBox()
        msgbox.setIcon(QMessageBox.Question)
        msgbox.setWindowTitle(self.tr('Missing packages'))
        msgbox.setText(
            self.tr('Module "{module}" requires missing package(s):\n{packages}').format(
                module=thread.last_set_module_name,
                packages=', '.join(requirements),
            )
        )
        msgbox.setInformativeText(self.tr('Install the missing package(s) now?'))
        msgbox.setDetailedText(command_preview)
        install_btn = msgbox.addButton(self.tr('Install'), QMessageBox.AcceptRole)
        msgbox.addButton(self.tr('Not Now'), QMessageBox.RejectRole)
        auto_install_checker = QCheckBox(self.tr("Install all missing packages and don't show again"))
        msgbox.setCheckBox(auto_install_checker)
        msgbox.exec()
        return self._install_and_auto_install_checked(msgbox, install_btn, auto_install_checker)

    def _install_missing_packages_and_retry(self, thread: ModuleThread, requirements: List[str], retry_key: tuple):
        accepted, torch_device, torch_cuda_version = self._confirm_torch_install_device(requirements)
        if not accepted:
            return
        self._package_install_retried.add(retry_key)
        self._show_prepare_dialog(thread, thread.last_set_module_name)
        thread.installMissingPackagesAndSetModule(
            thread.last_set_module_name,
            requirements,
            torch_device=torch_device,
            torch_cuda_version=torch_cuda_version,
        )

    def _show_module_prepare_failure(self, thread: ModuleThread):
        if thread.last_error is None:
            return
        msg = self.tr('Failed to set module ') + thread.last_set_module_name
        create_error_dialog(thread.last_error, msg, f'FailedSetModule:{thread.module_key}:{thread.last_set_module_name}')

    def unload_all_models(self):
        unload_modules(self, ('textdetector', 'inpainter', 'ocr', 'translator'))

    @property
    def translator(self) -> BaseTranslator:
        return self.translate_thread.translator

    @property
    def inpainter(self) -> InpainterBase:
        return self.inpaint_thread.inpainter

    @property
    def textdetector(self) -> TextDetectorBase:
        return self.textdetect_thread.textdetector

    @property
    def ocr(self) -> OCRBase:
        return self.ocr_thread.ocr

    def inpainterBusy(self):
        return self.inpaint_thread.isRunning()

    def inpaint(
        self, img: np.ndarray, mask: np.ndarray, img_key: Optional[str] = None,
        inpaint_rect: Optional[List[int]] = None, *, profile: Optional[LLMProfile] = None,
        use_mask: bool = True, prompt: Optional[str] = None, qwen_padding: Optional[QwenPadding] = None,
        qwen_placement: Optional[QwenPlacement] = None, alpha_region: Optional[AlphaRegion] = None, **kwargs: object,
    ) -> None:
        if self.inpaint_thread.isRunning():
            LOGGER.warning('Waiting for inpainting to finish')
            return
        self.inpaint_thread.inpaint(img, mask, img_key, inpaint_rect, profile=profile,
                                    use_mask=use_mask, prompt=prompt, qwen_padding=qwen_padding,
                                    qwen_placement=qwen_placement, alpha_region=alpha_region)

    def terminateRunningThread(self) -> None:
        if self.textdetect_thread.isRunning():
            self.textdetect_thread.quit()
        if self.ocr_thread.isRunning():
            self.ocr_thread.stop_ocr_server()
            self.ocr_thread.quit()
        if self.inpaint_thread.isRunning():
            if self.inpaint_thread.pipeline_stop_event is not None:
                self.inpaint_thread.pipeline_stop_event.set()
            self.inpaint_thread.quit()
        if self.translate_thread.isRunning():
            self.translate_thread.quit()

    def _module_preparation_running(self) -> bool:
        module_threads = [self.textdetect_thread, self.ocr_thread, self.translate_thread, self.inpaint_thread]
        package_running = self.package_install_thread is not None and self.package_install_thread.isRunning()
        return package_running or any(
            thread.isRunning() and not getattr(thread, "serving_ocr", False)
            for thread in module_threads
        )

    def _selected_modules(self) -> List[tuple]:
        return [
            ('textdetector', cfg_module.textdetector),
            ('ocr', cfg_module.ocr),
            ('translator', cfg_module.translator),
            ('inpainter', cfg_module.inpainter),
        ]

    def prepareSelectedModules(self):
        if self.imgtrans_thread.isRunning() or self._module_preparation_running():
            create_info_dialog(self.tr('Module preparation is already running.'))
            return
        self._prepare_modules_then(
            self._selected_modules(),
            lambda: create_info_dialog(self.tr('Selected modules are ready.')),
        )

    def check_inpaint_th_finished(self):
        if self.inpaint_thread.isRunning():
            return
        self.block_set_inpainter = False
        self.check_inpaint_fin_timer.stop()
        self.inpaint_th_finished.emit()

    def runImgtransPipeline(
        self,
        pages_to_process=None,
        render_only=False,
    ):
        _reset_llm_key_required_dialogs()
        if self.imgtrans_proj.is_empty:
            LOGGER.info('proj file is empty, nothing to do')
            self.progress_msgbox.hide()
            return
        self.last_finished_index = -1
        self.terminateRunningThread()
        
        if (render_only or cfg_module.all_stages_disabled()) and \
                self.imgtrans_proj is not None and self.imgtrans_proj.num_pages > 0:
            # Rendering reuses the normal page-finished path without preparing
            # or running any pipeline module.
            page_indexes = range(self.imgtrans_proj.num_pages)
            if not render_only and pages_to_process is not None:
                page_index_by_name = {
                    page_name: index
                    for index, page_name in enumerate(self.imgtrans_proj.pages)
                }
                page_indexes = (
                    page_index_by_name[page_name]
                    for page_name in pages_to_process
                    if page_name in page_index_by_name
                )
            for ii in page_indexes:
                self.page_trans_finished.emit(ii)
            self.imgtrans_pipeline_finished.emit()
            return

        required_modules = []
        if cfg_module.enable_detect:
            required_modules.append(('textdetector', cfg_module.textdetector))
        if cfg_module.enable_ocr:
            required_modules.append(('ocr', cfg_module.ocr))
        if cfg_module.enable_translate:
            required_modules.append(('translator', cfg_module.translator))
        if cfg_module.enable_inpaint:
            required_modules.append(('inpainter', cfg_module.inpainter))
        self._prepare_modules_then(
            required_modules,
            lambda: self._startImgtransPipeline(
                pages_to_process,
            ),
            on_failure=lambda: self.imgtrans_pipeline_finished.emit() if shared.HEADLESS else None,
        )

    def _startImgtransPipeline(
        self,
        pages_to_process=None,
    ):
        if self.prepare_msgbox is not None and self.prepare_msgbox.isVisible():
            self.prepare_msgbox.done(0)
        self.progress_msgbox.detect_bar.setVisible(cfg_module.enable_detect)
        self.progress_msgbox.ocr_bar.setVisible(cfg_module.enable_ocr)
        self.progress_msgbox.translate_bar.setVisible(cfg_module.enable_translate)
        self.progress_msgbox.inpaint_bar.setVisible(cfg_module.enable_inpaint)
        self.progress_msgbox.zero_progress()
        self.progress_msgbox.show_fitted()
        self.imgtrans_thread.runImgtransPipeline(
            self.imgtrans_proj,
            pages_to_process,
        )
    
    def stopImgtransPipeline(self):
        """停止图像翻译流程"""
        LOGGER.info('Stopping image translation pipeline...')
        self.imgtrans_thread.requestStop()

    def runBlktransPipeline(
        self,
        blk_list: List[TextBlock],
        mode: int,
        blk_ids: List[int],
        *,
        page_key: str = None,
    ):
        _reset_llm_key_required_dialogs()
        self.terminateRunningThread()
        required_modules = []
        if mode >= 0 and mode < 3:
            required_modules.append(('ocr', cfg_module.ocr))
        if mode != 0 and mode < 3:
            required_modules.append(('translator', cfg_module.translator))
        if mode >= 2:
            required_modules.append(('inpainter', cfg_module.inpainter))
        self._prepare_modules_then(
            required_modules,
            lambda: self._startBlktransPipeline(
                blk_list,
                mode,
                blk_ids,
                page_key=page_key,
            ),
        )

    def _startBlktransPipeline(
        self,
        blk_list: List[TextBlock],
        mode: int,
        blk_ids: List[int],
        *,
        page_key: str = None,
    ):
        if self.prepare_msgbox is not None and self.prepare_msgbox.isVisible():
            self.prepare_msgbox.done(0)
        self.progress_msgbox.hide_all_bars()
        if mode >= 0 and mode < 3:
            self.progress_msgbox.ocr_bar.show()
        if mode >= 2:
            self.progress_msgbox.inpaint_bar.show()
        if mode != 0 and mode < 3:
            self.progress_msgbox.translate_bar.show()
        self.progress_msgbox.zero_progress()
        self.progress_msgbox.show_fitted()
        self.imgtrans_thread.runBlktransPipeline(
            blk_list,
            mode,
            blk_ids,
            page_key=page_key,
        )

    def on_finish_blktrans_stage(self, stage: str, progress: int):
        if stage == 'ocr':
            self.progress_msgbox.updateOCRProgress(progress)
        elif stage == 'translate':
            self.progress_msgbox.updateTranslateProgress(progress)
        elif stage == 'inpaint':
            self.progress_msgbox.updateInpaintProgress(progress)
        else:
            raise NotImplementedError(f'Unknown stage: {stage}')
        
    def on_finish_blktrans(self, mode: int, blk_ids: List):
        self.blktrans_pipeline_finished.emit(mode, blk_ids)
        self.progress_msgbox.hide()

    def _on_update_stage_progress(self, stage: str, progress: int, update_progress: Callable[[int], None]):
        ri = self.imgtrans_thread.recent_finished_index(progress)
        if stage in shared.pbar:
            shared.pbar[stage].update(1)
        progress = int(progress / self.imgtrans_thread.num_pages * 100)
        update_progress(progress)
        if ri != self.last_finished_index:
            self.last_finished_index = ri
            self.page_trans_finished.emit(ri)
        if progress == 100:
            self.finishImgtransPipeline()

    def on_update_detect_progress(self, progress: int):
        self._on_update_stage_progress('detect', progress, self.progress_msgbox.updateDetectProgress)

    def on_update_ocr_progress(self, progress: int):
        self._on_update_stage_progress('ocr', progress, self.progress_msgbox.updateOCRProgress)

    def on_update_translate_progress(self, progress: int):
        self._on_update_stage_progress('translate', progress, self.progress_msgbox.updateTranslateProgress)

    def on_update_inpaint_progress(self, progress: int):
        self._on_update_stage_progress('inpaint', progress, self.progress_msgbox.updateInpaintProgress)

    def progress(self):
        progress = {}
        num_pages = self.imgtrans_thread.num_pages
        if cfg_module.enable_detect:
            progress['detect'] = self.imgtrans_thread.detect_counter / num_pages
        if cfg_module.enable_ocr:
            progress['ocr'] = self.imgtrans_thread.ocr_counter / num_pages
        if cfg_module.enable_inpaint:
            progress['inpaint'] = self.imgtrans_thread.inpaint_counter / num_pages
        if cfg_module.enable_translate:
            progress['translate'] = self.imgtrans_thread.translate_counter / num_pages
        return progress

    def proj_finished(self):
        if self.imgtrans_thread.detect_finished() \
            and self.imgtrans_thread.ocr_finished() \
                and self.imgtrans_thread.translate_finished() \
                    and self.imgtrans_thread.inpaint_finished():
            return True
        return False

    def finishImgtransPipeline(self) -> None:
        # Stopped runs finish through the worker shutdown path, not progress.
        if not self.imgtrans_thread.isStopRequested() and self.proj_finished():
            self.progress_msgbox.hide()
            self.imgtrans_pipeline_finished.emit()
    
    def on_imgtrans_thread_stopped(self):
        """线程完成时确保关闭进度对话框"""
        # 线程完成了，直接关闭窗口
        self.progress_msgbox.hide()
        self.imgtrans_pipeline_finished.emit()

    def _select_module(self, module_key: str, module_name: str, valid_modules: List[str]):
        if module_name is None:
            module_name = getattr(cfg_module, module_key)
        if module_name not in valid_modules:
            LOGGER.warning(f'Ignoring invalid {module_key} module selection: {module_name}')
            return

        setattr(cfg_module, module_key, module_name)
        self.module_selection_changed.emit(module_key, module_name)

    def selectTranslator(self, translator: str = None):
        self._select_module('translator', translator, GET_VALID_TRANSLATORS())

    def selectInpainter(self, inpainter: str = None):
        self._select_module('inpainter', inpainter, GET_VALID_INPAINTERS())

    def selectTextDetector(self, textdetector: str = None):
        self._select_module('textdetector', textdetector, GET_VALID_TEXTDETECTORS())

    def selectOCR(self, ocr: str = None):
        self._select_module('ocr', ocr, GET_VALID_OCR())

    def setTranslator(self, translator: str = None):
        if translator is None:
            translator = cfg_module.translator
        if self.translate_thread.isRunning():
            LOGGER.warning('Cancelling a running translation/module preparation thread.')
            self.translate_thread.requestCancelModuleInit()
            return
        self._clear_install_retry_if_standalone_prepare()
        self._show_prepare_dialog(self.translate_thread, translator)
        self.translate_thread.setTranslator(translator)

    def setInpainter(self, inpainter: str = None):
        
        if self.block_set_inpainter:
            return
        
        if inpainter is None:
            inpainter =cfg_module.inpainter
        
        if self.inpaint_thread.isRunning():
            self.inpaint_thread.requestCancelModuleInit()
            return

        self._clear_install_retry_if_standalone_prepare()
        self._show_prepare_dialog(self.inpaint_thread, inpainter)
        request = self._pending_canvas_inpaint
        placement = None
        if (self._pending_prepare_success == self._continue_canvas_inpaint
                and request is not None and request['inpainter'] == inpainter):
            placement = request.get('qwen_placement')
        self.inpaint_thread.setInpainter(inpainter, qwen_placement=placement)

    def setTextDetector(self, textdetector: str = None):
        if textdetector is None:
            textdetector = cfg_module.textdetector
        if self.textdetect_thread.isRunning():
            LOGGER.warning('Cancelling a running text detection/module preparation thread.')
            self.textdetect_thread.requestCancelModuleInit()
            return
        self._clear_install_retry_if_standalone_prepare()
        self._show_prepare_dialog(self.textdetect_thread, textdetector)
        self.textdetect_thread.setTextDetector(textdetector)

    def setOCR(self, ocr: str = None):
        if ocr is None:
            ocr = cfg_module.ocr
        if self.ocr_thread.isRunning() and not self.ocr_thread.serving_ocr:
            LOGGER.warning('Cancelling a running OCR/module preparation thread.')
            self.ocr_thread.requestCancelModuleInit()
            return
        if self.ocr_thread.serving_ocr:
            self.ocr_thread.stop_ocr_server()
        self._clear_install_retry_if_standalone_prepare()
        self._show_prepare_dialog(self.ocr_thread, ocr)
        self.ocr_thread.setOCR(ocr)

    def on_finish_inpaint(self, inpaint_dict: dict) -> None:
        request = self._canvas_inpaint_request
        apply_result = request is not None and self._canvas_inpaint_source_matches(request)
        self._canvas_inpaint_request = None
        if apply_result:
            # Validate the whole inference window above, then commit only the selection.
            if (edit_rect := request.get('edit_rect')) is not None:
                left, top = request['inpaint_rect'][:2]
                x1, y1, x2, y2 = edit_rect
                region = np.s_[y1 - top:y2 - top, x1 - left:x2 - left]
                for key in ('img', 'inpainted', 'mask'):
                    inpaint_dict[key] = inpaint_dict[key][region].copy()
                inpaint_dict['inpaint_rect'] = edit_rect
            self.canvas_inpaint_finished.emit(inpaint_dict)
        else:
            reason = 'source image changed' if request is not None else 'page changed or request cancelled'
            LOGGER.info('Draw inpaint result discarded: %s, rectangle=%s', reason, inpaint_dict.get('inpaint_rect'))
            if request is not None:
                self.canvas_inpaint_failed.emit()

    def _canvas_inpaint_source_matches(self, request: dict) -> bool:
        source = request['source']
        if source is not self.imgtrans_proj.inpainted_array:
            return False
        rect = request.get('inpaint_rect')
        if rect is not None:
            x1, y1, x2, y2 = rect
            source = source[y1:y2, x1:x2]
        # Undo/redo can edit the same array. Ignore changes outside this crop.
        return np.array_equal(source, request['img'])

    def canvas_inpaint(self, inpaint_dict: dict) -> None:
        """Freeze drawing selections until module preparation and the worker finish.

        >>> manager.canvas_inpaint(request)  # doctest: +SKIP
        """
        draw = pcfg.drawpanel
        profile = None
        if self._pending_canvas_inpaint is not None:
            LOGGER.info('Draw inpaint queued request discarded: replaced by a newer request, rectangle=%s',
                        self._pending_canvas_inpaint.get('inpaint_rect'))
        if draw.inpainter == LLM_INPAINT_KEY:
            selected = profile_by_id(cfg_module.llm_profiles, draw.inpaint_llm_id)
            if selected is None:
                self._pending_canvas_inpaint = None
                _show_llm_user_action_required_dialog(
                    LLMUserActionRequiredError(self.tr(
                        'The drawing LLM profile is unavailable. Select a profile in the drawing panel.'
                    )),
                    self.tr('Inpainting Failed.'), 'InpaintFailed',
                )
                self.canvas_inpaint_failed.emit()
                return
            profile = profile_from_config(selected)
            profile.image_model = draw.inpaint_llm_model or profile.image_model
        use_mask = inpaint_dict.get('use_mask', True)
        LOGGER.info('Draw inpaint submitted: inpainter=%r, backend=%r, model=%r, rectangle=%s, use_mask=%s',
                    draw.inpainter, profile.backend if profile is not None else 'native',
                    profile.image_model if profile is not None else '-',
                    inpaint_dict.get('inpaint_rect'), use_mask)
        # The page and drawing selections may change while an older job finishes.
        self._pending_canvas_inpaint = {
            **inpaint_dict,
            'source': self.imgtrans_proj.inpainted_array,
            'img': inpaint_dict['img'].copy(),
            'mask': inpaint_dict['mask'].copy(),
            'inpainter': draw.inpainter,
            'profile': profile,
            'use_mask': use_mask,
        }
        if draw.inpainter == 'qwen-image-2-1-turbo':
            params = self.moduleParams('inpainter', draw.inpainter)
            self._pending_canvas_inpaint['qwen_placement'] = QwenPlacement.capture(params)
            self._pending_canvas_inpaint['qwen_padding'] = draw.qwen_padding
        override = draw.inpaint_prompt_override.strip()
        if override and is_promptable_inpainter(draw.inpainter):
            if profile is None:
                self._pending_canvas_inpaint['prompt'] = override
            else:
                profile.image_prompt = override
        self._continue_canvas_inpaint()

    def _continue_canvas_inpaint(self) -> None:
        # Preparation can finish before QThread.run() returns. Resume here
        # after any wait and validate the frozen crop once before proceeding.
        inpaint_dict = self._pending_canvas_inpaint
        if (
            inpaint_dict is None
            or self.inpaint_thread.isRunning()
            or self.imgtrans_thread.isRunning()
            or self._pending_prepare_success is not None
            or self._pending_batch_package_success is not None
        ):
            return
        if not self._canvas_inpaint_source_matches(inpaint_dict):
            self._fail_pending_canvas_inpaint('source image changed')
            return
        if not self._module_ready('inpainter', inpaint_dict['inpainter']):
            self._prepare_modules_then(
                [('inpainter', inpaint_dict['inpainter'])],
                self._continue_canvas_inpaint,
                self._fail_pending_canvas_inpaint,
            )
            return
        self._pending_canvas_inpaint = None
        self._canvas_inpaint_request = inpaint_dict
        worker_request = dict(inpaint_dict)
        worker_request.pop('source')
        worker_request.pop('inpainter')
        # Native modules may edit their input; keep the comparison snapshot intact.
        worker_request['img'] = inpaint_dict['img'].copy()
        self.inpaint(**worker_request)

    def _fail_pending_canvas_inpaint(self, reason: str = 'preparation failed or cancelled') -> None:
        if self._pending_canvas_inpaint is not None:
            LOGGER.debug('Draw inpaint queued request discarded: %s; inpainter=%r, rectangle=%s', reason,
                         self._pending_canvas_inpaint['inpainter'],
                         self._pending_canvas_inpaint.get('inpaint_rect'))
            self._pending_canvas_inpaint = None
            self.canvas_inpaint_failed.emit()

    def on_canvas_inpaint_failed(self) -> None:
        notify = self._canvas_inpaint_request is not None
        self._canvas_inpaint_request = None
        if notify:
            self.canvas_inpaint_failed.emit()
    
    def moduleParams(self, module_key: str, module_name: str) -> dict:
        return cfg_module.get_params(module_key).get(module_name)

    def moduleRuntimeActionsEnabled(
        self,
        module_key: str,
        module_name: str,
    ) -> bool:
        active_module = self._active_module(module_key)
        return active_module is not None and active_module.name == module_name

    def _active_module(self, module_key: str):
        return {
            'translator': self.translator,
            'inpainter': self.inpainter,
            'textdetector': self.textdetector,
            'ocr': self.ocr,
        }[module_key]

    def onModuleParamEdited(
        self,
        module_key: str,
        module_name: str,
        param_key: str,
        param_content: dict,
    ) -> None:
        active_module = self._active_module(module_key)
        if active_module is not None and active_module.name == module_name:
            self.updateModuleSetupParam(active_module, param_key, param_content)
            cfg_module.get_params(module_key)[module_name] = active_module.params
            return
        self.updateStoredModuleSetupParam(module_key, module_name, param_key, param_content)

    def updateStoredModuleSetupParam(self, module_key: str, module_name: str, param_key: str, param_content: dict):
        if param_content.get('flush', False):
            return

        module_params = cfg_module.get_params(module_key).get(module_name)
        if module_params is None or param_key not in module_params:
            return

        param_value = param_content['content']
        if param_content.get('select_path', False):
            dialog = QFileDialog()
            f = module_params[param_key].get('path_filter', None)
            param_value = dialog.getOpenFileUrl(self.parent(), filter=f)[0].toLocalFile()
            if not osp.exists(param_value):
                return
            param_widget: ParamComboBox = param_content['widget']
            param_widget.setCurrentText(param_value)

        self.updateParamDictValue(module_params, param_key, param_value)

    def updateParamDictValue(self, params: dict, param_key: str, param_value, convert_dtype=True):
        p = params[param_key]
        if isinstance(p, dict):
            if convert_dtype:
                try:
                    val_type = p.get('data_type', type(p['value']))
                    param_value = val_type(param_value)
                except ValueError:
                    dtype = type(p['value'])
                    LOGGER.warning(f'Invalid param value {param_value} for defined dtype: {dtype}')
                    return
            p['value'] = param_value
        else:
            if convert_dtype:
                try:
                    param_value = type(p)(param_value)
                except ValueError:
                    LOGGER.warning(f'Invalid param value {param_value} for defined dtype: {type(p)}, revert to original value {p}')
                    return
            params[param_key] = param_value

    def updateModuleSetupParam(self, 
                               module: Union[InpainterBase, BaseTranslator],
                               param_key: str, param_content: dict):
            
        if param_content.get('flush', False):
            param_widget: ParamComboBox = param_content['widget']
            param_widget.blockSignals(True)
            current_item = param_widget.currentText()
            param_widget.clear()
            param_widget.addItems(module.flush(param_key))
            param_widget.setCurrentText(current_item)
            param_widget.blockSignals(False)
        elif param_content.get('select_path', False):
            dialog = QFileDialog()
            f = module.params[param_key].get('path_filter', None)
            p = dialog.getOpenFileUrl(self.parent(), filter=f)[0].toLocalFile()
            if osp.exists(p):
                param_widget: ParamComboBox = param_content['widget']
                param_widget.setCurrentText(p)
        else:
            module.updateParam(param_key, param_content['content'])

    def handle_page_changed(self) -> None:
        if self._pending_canvas_inpaint is not None:
            LOGGER.info('Draw inpaint queued request discarded: page changed, rectangle=%s',
                        self._pending_canvas_inpaint.get('inpaint_rect'))
        if self._canvas_inpaint_request is not None:
            LOGGER.info('Draw inpaint cancellation requested: page changed.')
        self._pending_canvas_inpaint = None
        self._canvas_inpaint_request = None
        if not self.imgtrans_thread.isRunning():
            # Killing a QThread inside native model inference can abort the
            # process. Let it finish, discard its result, then run the next page.
            if self.inpaint_thread.pipeline_stop_event is not None:
                self.inpaint_thread.pipeline_stop_event.set()


def _restore_cleared_art(original: np.ndarray, inpainted: np.ndarray, blocks: List[TextBlock]) -> np.ndarray:
    if original is None or inpainted is None or not blocks:
        return inpainted
    result = inpainted.copy()
    gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    im_h, im_w = gray.shape[:2]
    for blk in blocks:
        if (blk.get_text() or "").strip() or (blk.translation or "").strip():
            continue
        x1, y1, x2, y2 = [int(v) for v in blk.xyxy]
        x1, y1 = max(0, x1 - 4), max(0, y1 - 4)
        x2, y2 = min(im_w, x2 + 4), min(im_h, y2 + 4)
        region = gray[y1:y2, x1:x2]
        if region.size == 0 or float((region > 210).mean()) >= 0.55:
            continue
        result[y1:y2, x1:x2] = original[y1:y2, x1:x2]
    return result


def _thin_caption_rows(horiz: np.ndarray, rows: np.ndarray) -> np.ndarray:
    if rows.size == 0:
        return rows
    kept = []
    start = int(rows[0])
    prev = start
    group = [start]
    def flush(items: list[int]) -> None:
        if items and items[-1] - items[0] + 1 <= 4:
            kept.extend(items)
    for row in rows[1:]:
        row = int(row)
        if row <= prev + 1:
            group.append(row)
        else:
            flush(group)
            group = [row]
        prev = row
    flush(group)
    return np.array(kept, dtype=np.int32)


def _caption_strokes(gray: np.ndarray) -> np.ndarray:
    dark = (gray < 160).astype(np.uint8) * 255
    horiz = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (48, 1)))
    vert = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 54)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(vert, 8)
    kept = np.zeros_like(vert)
    for index in range(1, count):
        if int(stats[index][3]) >= 54:
            kept[labels == index] = 255
    return cv2.dilate(cv2.bitwise_or(horiz, kept), cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))


def _erase_edge_band_scraps(original: np.ndarray, inpainted: np.ndarray) -> np.ndarray:
    if original is None or inpainted is None:
        return inpainted
    result = inpainted.copy()
    gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    im_h, im_w = gray.shape[:2]
    for y0, y1 in ((0, min(im_h, 56)), (max(0, im_h - 56), im_h)):
        region = gray[y0:y1]
        if region.size == 0 or float((region > 210).mean()) < 0.58:
            continue
        current = result[y0:y1]
        current_gray = current.mean(axis=2) if current.ndim == 3 else current
        dark = ((region < 165) | (current_gray < 175)).astype(np.uint8) * 255
        strokes = _caption_strokes(gray)[y0:y1]
        scraps = cv2.bitwise_and(dark, cv2.bitwise_not(strokes))
        light = cv2.boxFilter((region > 200).astype(np.float32), -1, (7, 7))
        scraps[light < 0.35] = 0
        scraps = cv2.dilate(scraps, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        scraps[strokes > 0] = 0
        if y0 == 0:
            top_dark = ((region[: min(18, region.shape[0])] < 175) | (current_gray[: min(18, current_gray.shape[0])] < 185)).astype(np.uint8) * 255
            top_strokes = strokes[: top_dark.shape[0]]
            top_dark[top_strokes > 0] = 0
            scraps[: top_dark.shape[0]] = cv2.bitwise_or(scraps[: top_dark.shape[0]], top_dark)
            scraps[strokes > 0] = 0
        if np.any(scraps):
            current[scraps > 0] = (255, 255, 255)
            result[y0:y1] = current
    return result


def _repair_caption_frames(original: np.ndarray, inpainted: np.ndarray) -> np.ndarray:
    if original is None or inpainted is None:
        return inpainted
    result = inpainted.copy()
    gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    if result.ndim == 3 and original.ndim == 3 and result.shape[2] == 3 and original.shape[2] == 3:
        # Saved pages may be BGR or RGB; compare in grayscale and copy source pixels as stored.
        pass
    im_h, im_w = gray.shape[:2]
    for y0, y1 in ((0, min(im_h, 120)), (max(0, im_h - 120), im_h)):
        region = gray[y0:y1]
        if region.size == 0 or float((region > 210).mean()) < 0.72:
            continue
        dark = (region < 150).astype(np.uint8) * 255
        horiz = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (80, 1)))
        raw_rows = np.where((horiz > 0).sum(axis=1) >= 80)[0]
        rows = _thin_caption_rows(horiz, raw_rows)
        if rows.size == 0:
            continue
        border_cols = []
        for row in rows:
            xs = np.where(horiz[row] > 0)[0]
            if xs.size and int(xs.max()) - int(xs.min()) >= 160:
                border_cols.extend((int(xs.min()), int(xs.max())))
        left_cols = [col for col in border_cols if col < im_w / 2]
        right_cols = [col for col in border_cols if col >= im_w / 2]
        if not left_cols or not right_cols:
            continue
        left = int(np.median(left_cols))
        right = int(np.median(right_cols))
        if right - left < 60:
            continue
        top = 0 if y0 == 0 else int(rows.min())
        bottom = region.shape[0] - 1 if y1 == im_h else int(rows.max())
        interior = region[top:bottom + 1, left:right + 1]
        if interior.size == 0 or float(interior.mean()) < 200:
            continue
        frame = np.zeros(region.shape, np.uint8)
        for row in rows:
            frame[max(0, int(row) - 1):int(row) + 2, max(0, left - 2):min(region.shape[1], right + 3)] = 255
        frame[top:bottom + 1, max(0, left - 2):min(region.shape[1], left + 3)] = 255
        frame[top:bottom + 1, max(0, right - 2):min(region.shape[1], right + 3)] = 255
        current = result[y0:y1]
        current_gray = current.mean(axis=2) if current.ndim == 3 else current
        leftover = np.zeros(region.shape, np.uint8)
        x_left = left + 3
        x_right = max(x_left + 1, right - 2)
        leftover[top:bottom + 1, x_left:x_right] = (current_gray[top:bottom + 1, x_left:x_right] < 200).astype(np.uint8) * 255
        leftover = cv2.dilate(leftover, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        strokes = _caption_strokes(region)
        leftover[frame > 0] = 0
        leftover[strokes > 0] = 0
        fill = result[y0:y1]
        fill[leftover > 0] = (255, 255, 255)
        lost = ((frame > 0) | (strokes > 0)) & (current_gray > 175) & (region < 160)
        fill[lost] = original[y0:y1][lost]
        result[y0:y1] = fill
    result = _erase_edge_band_scraps(original, result)
    result = _erase_edge_letter_stubs(original, result)
    return result


def _erase_edge_caption_ink(original: np.ndarray, inpainted: np.ndarray, blocks: List[TextBlock]) -> np.ndarray:
    if original is None or inpainted is None or not blocks:
        return inpainted
    result = inpainted.copy()
    gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    im_h, im_w = gray.shape[:2]
    for blk in blocks:
        if _sfx_letters(blk):
            continue
        x1, y1, x2, y2 = [int(v) for v in blk.xyxy]
        if y1 > 36 and y2 < im_h - 36:
            continue
        near_top = y1 <= 36
        near_bottom = y2 >= im_h - 36
        x1, x2 = max(0, x1 - 6), min(im_w, x2 + 6)
        if near_top:
            y1, y2 = 0, min(im_h, max(y2, 0) , 78)
            y2 = min(im_h, 78)
        elif near_bottom:
            y1, y2 = max(0, im_h - 78), im_h
        else:
            continue
        region = gray[y1:y2, x1:x2]
        if region.size == 0 or float((region > 200).mean()) < 0.42:
            continue
        dark = (region < 170).astype(np.uint8) * 255
        horiz = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (24, 1)))
        vert = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 42)))
        letters = cv2.bitwise_and(dark, cv2.bitwise_not(cv2.bitwise_or(horiz, vert)))
        light = cv2.boxFilter((region > 200).astype(np.float32), -1, (7, 7))
        letters[light < 0.42] = 0
        letters = cv2.dilate(letters, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        letters[light < 0.32] = 0
        if not np.any(letters):
            continue
        fill = result[y1:y2, x1:x2]
        fill[letters > 0] = (255, 255, 255)
        result[y1:y2, x1:x2] = fill
    return result


def _erase_bubble_remnants(original: np.ndarray, inpainted: np.ndarray, blocks: List[TextBlock]) -> np.ndarray:
    if original is None or inpainted is None or not blocks:
        return inpainted
    result = inpainted.copy()
    gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    im_h, im_w = gray.shape[:2]
    for blk in blocks:
        if not (blk.translation or "").strip():
            continue
        if _sfx_letters(blk):
            continue
        x1, y1, x2, y2 = [int(v) for v in blk.xyxy]
        x1, y1 = max(0, x1 - 22), max(0, y1 - 18)
        x2, y2 = min(im_w, x2 + 22), min(im_h, y2 + 18)
        x1, y1, x2, y2 = _expand_white_region(gray, x1, y1, x2, y2)
        if y1 <= 12:
            y1 = 0
        if y2 >= im_h - 12:
            y2 = im_h
        region = gray[y1:y2, x1:x2]
        edge_band = y1 <= 0 or y2 >= im_h
        white_need = 0.34 if edge_band else 0.50
        if region.size == 0 or float((region > 200).mean()) < white_need:
            continue
        current = result[y1:y2, x1:x2]
        current_gray = current.mean(axis=2) if current.ndim == 3 else current
        still = np.abs(current_gray.astype(np.int16) - region.astype(np.int16)) < 30
        light_frac = cv2.boxFilter((region > 200).astype(np.float32), -1, (11, 11))
        letters = ((region < 185) & (light_frac > 0.42) & still).astype(np.uint8) * 255
        strokes = _caption_strokes(region)
        letters[strokes > 0] = 0
        letters = cv2.dilate(letters, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        letters[strokes > 0] = 0
        letters[~still] = 0
        drop = ((current_gray < 220) & still & ((letters > 0) | ((current_gray < 190) & (light_frac > 0.55)))).astype(np.uint8) * 255
        dark = (current_gray < 210).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(dark, 8)
        height, width = dark.shape
        if count > 1:
            for index in range(1, count):
                x, y, w, h, area = [int(v) for v in stats[index]]
                touches = x <= 1 or y <= 1 or x + w >= width - 1 or y + h >= height - 1
                if area > 1400 or w > width * 0.62 or h > height * 0.62:
                    continue
                if touches and area > 900 and not edge_band:
                    continue
                cx = min(width - 1, x + w // 2)
                cy = min(height - 1, y + h // 2)
                if light_frac[cy, cx] < 0.40 and area > 80:
                    continue
                if not np.any(still[labels == index]):
                    continue
                drop[labels == index] = 255
        drop = cv2.dilate(drop, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        drop[~still] = 0
        drop[strokes > 0] = 0
        outline = np.zeros(region.shape, np.uint8)
        dark_outline = (region < 95).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(dark_outline, 8)
        for index in range(1, count):
            x, y, w, h, area = [int(v) for v in stats[index]]
            if (w >= 40 or h >= 36) and area / max(1, w * h) <= 0.38:
                outline[labels == index] = 255
        outline = cv2.dilate(outline, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        drop[outline > 0] = 0
        drop[strokes > 0] = 0
        small = (current_gray < 160).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(small, 8)
        for index in range(1, count):
            x, y, w, h, area = [int(v) for v in stats[index]]
            if area < 4 or area > 180 or w > 28 or h > 28:
                continue
            cx = min(width - 1, x + max(0, w // 2))
            cy = min(height - 1, y + max(0, h // 2))
            if light_frac[cy, cx] < 0.50:
                continue
            if not np.any(still[labels == index]):
                continue
            drop[labels == index] = 255
        drop[outline > 0] = 0
        drop[strokes > 0] = 0
        drop[~still] = 0
        specks = ((current_gray < 205) & (light_frac > 0.62) & still).astype(np.uint8) * 255
        pale = ((current_gray < 236) & (current_gray > 150) & (light_frac > 0.78)).astype(np.uint8) * 255
        specks = cv2.bitwise_or(specks, pale)
        specks[outline > 0] = 0
        specks[strokes > 0] = 0
        drop = cv2.bitwise_or(drop, specks)
        current[drop > 0] = (255, 255, 255)
        if not _caption_frame(region):
            interior = _white_bubble_interior(region, blk.xyxy, x1, y1)
            if interior is None and float((region > 210).mean()) >= 0.42:
                interior = _fuzzy_bubble_interior(region)
            hull = _bubble_hull_mask(interior)
            if hull is not None:
                dist = cv2.distanceTransform(hull, cv2.DIST_L2, 3)
                protect = (region < 120) & (dist < 7)
                leftover = (hull > 0) & ~protect & (current.mean(axis=2) < 248)
                current[leftover] = (255, 255, 255)
                ghost = (hull > 0) & (dist >= 8) & (current.mean(axis=2) < 246) & (region > 140)
                current[ghost] = (255, 255, 255)
        result[y1:y2, x1:x2] = current
    return result


def _expand_white_region(gray: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> tuple[int, int, int, int]:
    if gray is None or gray.size == 0:
        return x1, y1, x2, y2
    im_h, im_w = gray.shape[:2]
    for _ in range(36):
        grew = False
        if x1 > 0 and float((gray[y1:y2, x1 - 1] > 205).mean()) >= 0.72:
            x1 -= 1
            grew = True
        if x2 < im_w and float((gray[y1:y2, min(im_w - 1, x2)] > 205).mean()) >= 0.72:
            x2 += 1
            grew = True
        if y1 > 0 and float((gray[y1 - 1, x1:x2] > 205).mean()) >= 0.72:
            y1 -= 1
            grew = True
        if y2 < im_h and float((gray[min(im_h - 1, y2), x1:x2] > 205).mean()) >= 0.72:
            y2 += 1
            grew = True
        if not grew:
            break
    return max(0, x1 - 4), max(0, y1 - 4), min(im_w, x2 + 4), min(im_h, y2 + 4)


def _caption_frame(region: np.ndarray) -> bool:
    if region is None or region.size == 0:
        return False
    dark = region < 80
    height, width = region.shape[:2]

    def thin_centers(flags) -> list:
        centers = []
        index = 0
        length = len(flags)
        while index < length:
            if not flags[index]:
                index += 1
                continue
            start = index
            while index < length and flags[index]:
                index += 1
            if index - start <= 5:
                centers.append((start + index - 1) / 2)
        return centers

    def far_apart(centers, span: int) -> bool:
        return any(right - left >= span * 0.35 for left in centers for right in centers)

    horiz_flags = []
    for y in range(height):
        row = dark[y]
        horiz_flags.append(float(row.mean()) > 0.28 and int(row.sum()) > width * 0.42)
    vert_flags = []
    for x in range(width):
        col = dark[:, x]
        vert_flags.append(float(col.mean()) > 0.28 and int(col.sum()) > height * 0.42)
    return far_apart(thin_centers(horiz_flags), height) or far_apart(thin_centers(vert_flags), width)


def _bubble_hull_mask(interior: np.ndarray):
    if interior is None or interior.size == 0:
        return None
    ys, xs = np.where(interior > 0)
    if len(xs) < 40:
        return None
    hull = cv2.convexHull(np.stack([xs, ys], axis=1).astype(np.int32))
    mask = np.zeros(interior.shape, np.uint8)
    cv2.fillConvexPoly(mask, hull, 255)
    mask = cv2.erode(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    if int((mask > 0).sum()) < 300:
        return None
    if float((mask > 0).mean()) > 0.97 and int((interior > 0).sum()) < interior.size * 0.2:
        return None
    return mask


def _fill_mask_holes(mask: np.ndarray) -> np.ndarray:
    if mask is None or mask.size == 0:
        return mask
    height, width = mask.shape[:2]
    flood = cv2.bitwise_not(mask)
    hole_mask = np.zeros((height + 2, width + 2), np.uint8)
    for x in range(width):
        if flood[0, x] == 255:
            cv2.floodFill(flood, hole_mask, (x, 0), 0)
        if flood[height - 1, x] == 255:
            cv2.floodFill(flood, hole_mask, (x, height - 1), 0)
    for y in range(height):
        if flood[y, 0] == 255:
            cv2.floodFill(flood, hole_mask, (0, y), 0)
        if flood[y, width - 1] == 255:
            cv2.floodFill(flood, hole_mask, (width - 1, y), 0)
    filled = cv2.bitwise_or(mask, flood)
    if int((filled > 0).sum()) > mask.size * 0.92:
        return mask
    return filled


def _white_bubble_interior(region: np.ndarray, xyxy, origin_x: int, origin_y: int):
    if region is None or region.size == 0:
        return None
    if float((region > 205).mean()) < 0.28:
        return None
    height, width = region.shape
    barrier = (region < 125).astype(np.uint8) * 255
    barrier = cv2.dilate(barrier, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    barrier = cv2.morphologyEx(barrier, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    canvas = np.full(region.shape, 255, np.uint8)
    canvas[barrier > 0] = 0
    bx1, by1, bx2, by2 = [int(v) for v in xyxy]
    cx = min(width - 1, max(0, (bx1 + bx2) // 2 - origin_x))
    cy = min(height - 1, max(0, (by1 + by2) // 2 - origin_y))
    if canvas[cy, cx] == 0:
        found = False
        for radius in range(1, 36):
            y0, y1 = max(0, cy - radius), min(height, cy + radius + 1)
            x0, x1 = max(0, cx - radius), min(width, cx + radius + 1)
            ys, xs = np.where(canvas[y0:y1, x0:x1] > 0)
            if len(xs):
                cx, cy = int(xs[0] + x0), int(ys[0] + y0)
                found = True
                break
        if not found:
            return None
    cv2.floodFill(canvas, None, (cx, cy), 128)
    interior = (canvas == 128).astype(np.uint8) * 255
    area = int((interior > 0).sum())
    if area < 400 or area > region.size * 0.94:
        return None
    if _caption_frame(region):
        return None
    light = cv2.boxFilter((region > 190).astype(np.float32), -1, (15, 15))
    leaked = (interior > 0) & (light < 0.22) & (region > 135)
    if int(leaked.sum()) > max(40, int(area * 0.06)):
        return None
    interior = cv2.dilate(interior, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    outline = ((region < 95) & (light < 0.42)).astype(np.uint8) * 255
    outline = cv2.dilate(outline, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    interior[outline > 0] = 0
    if int((interior > 0).sum()) < 300:
        return None
    return interior


def _fuzzy_bubble_interior(region: np.ndarray):
    if region is None or region.size == 0:
        return None
    white = (region > 215).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(white, 8)
    if count <= 1:
        return None
    best = 1 + int(np.argmax(stats[1:, 4]))
    if int(stats[best][4]) < 500:
        return None
    blob = (labels == best).astype(np.uint8) * 255
    blob = cv2.morphologyEx(blob, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21)))
    height, width = blob.shape
    flood = blob.copy()
    mask = np.zeros((height + 2, width + 2), np.uint8)
    flooded = False
    for x in range(width):
        for y in (0, height - 1):
            if flood[y, x] == 0:
                cv2.floodFill(flood, mask, (x, y), 255)
                flooded = True
    for y in range(height):
        for x in (0, width - 1):
            if flood[y, x] == 0:
                cv2.floodFill(flood, mask, (x, y), 255)
                flooded = True
    if not flooded:
        return None
    interior = cv2.bitwise_or(blob, cv2.bitwise_not(flood))
    if int((interior > 0).sum()) > region.size * 0.94:
        return None
    if _caption_frame(region):
        return None
    light = cv2.boxFilter((region > 190).astype(np.float32), -1, (15, 15))
    interior[light < 0.35] = 0
    if int((interior > 0).sum()) < 300:
        return None
    return interior


def _erase_edge_letter_stubs(original: np.ndarray, inpainted: np.ndarray) -> np.ndarray:
    if original is None or inpainted is None:
        return inpainted
    result = inpainted.copy()
    gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    im_h, im_w = gray.shape[:2]
    for y0, y1 in ((0, min(im_h, 36)), (max(0, im_h - 36), im_h)):
        band = gray[y0:y1]
        if band.size == 0 or float((band > 200).mean()) < 0.28:
            continue
        current = result[y0:y1]
        current_gray = current.mean(axis=2) if current.ndim == 3 else current
        dark = ((band < 185) | (current_gray < 200)).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(dark, 8)
        drop = np.zeros(band.shape, np.uint8)
        for index in range(1, count):
            x, y, w, h, area = [int(v) for v in stats[index]]
            if area < 3 or area > 1200 or w > 180 or h > 34:
                continue
            if w >= 48 and h <= 4:
                continue
            drop[labels == index] = 255
        light = cv2.boxFilter((band > 200).astype(np.float32), -1, (9, 9))
        specks = ((current_gray < 210) & (light > 0.55)).astype(np.uint8) * 255
        strokes = _caption_strokes(band)
        specks[strokes > 0] = 0
        drop = cv2.bitwise_or(drop, specks)
        if not np.any(drop):
            continue
        drop = cv2.dilate(drop, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        drop[strokes > 0] = 0
        current[drop > 0] = (255, 255, 255)
        result[y0:y1] = current
    return result


def _restore_bubble_outlines(original: np.ndarray, inpainted: np.ndarray, blocks=None) -> np.ndarray:
    if original is None or inpainted is None:
        return inpainted
    gray_o = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    gray_i = cv2.cvtColor(inpainted, cv2.COLOR_RGB2GRAY) if inpainted.ndim == 3 else inpainted
    dark = (gray_o < 90).astype(np.uint8) * 255
    count, labels, stats, _ = cv2.connectedComponentsWithStats(dark, 8)
    keep = np.zeros_like(dark)
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 50 or w < 48 or h < 28:
            continue
        if area / max(1, w * h) > 0.22:
            continue
        keep[labels == index] = 255
    light_frac = cv2.boxFilter((gray_o > 200).astype(np.float32), -1, (11, 11))
    keep[(gray_o < 120) & (light_frac > 0.74)] = 0
    if blocks:
        im_h, im_w = gray_o.shape[:2]
        for block in blocks:
            word = _sfx_letters(block)
            if not word:
                continue
            x1, y1, x2, y2 = [int(v) for v in block.xyxy]
            x1, y1 = max(0, x1 - 12), max(0, y1 - 12)
            x2, y2 = min(im_w, x2 + 12), min(im_h, y2 + 12)
            crop = original[y1:y2, x1:x2]
            if crop.size == 0 or crop.ndim != 3:
                continue
            letters = _sfx_word_mask(crop, word)
            if int((letters > 0).sum()) < 20:
                continue
            letters = cv2.dilate(letters, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
            keep[y1:y2, x1:x2][letters > 0] = 0
    lost = (keep > 0) & (gray_i > 175) & (gray_o < 110)
    if not np.any(lost):
        return inpainted
    result = inpainted.copy()
    result[lost] = original[lost]
    return result


def _sfx_ink_score(img: np.ndarray, box: tuple[int, int, int, int]) -> float:
    x1, y1, x2, y2 = box
    crop = img[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
    if crop.size == 0 or crop.ndim != 3:
        return 0.0
    mx = crop.max(axis=2).astype(np.int16)
    mn = crop.min(axis=2).astype(np.int16)
    return float((((mx - mn) > 48) & (mx > 70)).mean())


def _tighten_sfx_blocks(img: np.ndarray, blocks: List[TextBlock]) -> None:
    if img is None or not blocks:
        return
    for block in blocks:
        if _sfx_letters(block):
            _tighten_sfx_block(img, block)


def _tighten_sfx_block(img: np.ndarray, block: TextBlock) -> None:
    if img is None or img.ndim != 3:
        return
    im_h, im_w = img.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in block.xyxy]
    pad_x = 220 if _sfx_letters(block) in {"TREMBLE", "TIREMBLE", "SHAKE", "YELL"} else 130
    x1, y1 = max(0, x1 - pad_x), max(0, y1 - 40)
    x2, y2 = min(im_w, x2 + pad_x), min(im_h, y2 + 40)
    crop = img[y1:y2, x1:x2]
    if crop.size == 0:
        return
    word = _sfx_letters(block)
    ox1, oy1, ox2, oy2 = [int(v) for v in block.xyxy]
    original_crop = img[max(0, oy1):min(im_h, oy2), max(0, ox1):min(im_w, ox2)]
    if word in {"EAGER", "UPSET"} and original_crop.size:
        local_mask = _sfx_word_mask(original_crop, word)
        if int((local_mask > 0).sum()) >= 80:
            return
    ink = _sfx_word_mask(crop, word)
    local = np.zeros(ink.shape, np.uint8)
    lx1, ly1 = max(0, ox1 - x1), max(0, oy1 - y1)
    lx2, ly2 = min(ink.shape[1], ox2 - x1), min(ink.shape[0], oy2 - y1)
    if lx2 > lx1 and ly2 > ly1:
        local[ly1:ly2, lx1:lx2] = 255
    count, labels, stats, _ = cv2.connectedComponentsWithStats((ink > 0).astype(np.uint8), 8)
    chosen = np.zeros_like(ink)
    window = max(1, ink.shape[0] * ink.shape[1])
    for index in range(1, count):
        area = int(stats[index][4])
        if area < 24 or area > window * 0.42:
            continue
        component = labels == index
        if local.any() and int((component & (local > 0)).sum()) < max(8, int(area * 0.12)):
            cx = int(stats[index][0] + stats[index][2] / 2)
            cy = int(stats[index][1] + stats[index][3] / 2)
            reach = 110 if word in {"TREMBLE", "TIREMBLE", "SHAKE", "YELL"} else 36
            if not (lx1 - reach <= cx <= lx2 + reach and ly1 - 36 <= cy <= ly2 + 36):
                continue
        chosen[component] = 255
    if int((chosen > 0).sum()) >= 24:
        ink = chosen
    ys, xs = np.where(ink > 0)
    if len(xs) < 12:
        return
    nx1 = max(0, x1 + int(xs.min()) - 10)
    ny1 = max(0, y1 + int(ys.min()) - 10)
    nx2 = min(im_w, x1 + int(xs.max()) + 11)
    ny2 = min(im_h, y1 + int(ys.max()) + 11)
    if nx2 - nx1 < 16 or ny2 - ny1 < 14:
        return
    ox1, oy1, ox2, oy2 = [int(v) for v in block.xyxy]
    original_area = max(1, (ox2 - ox1) * (oy2 - oy1))
    letter_area = max(1, (nx2 - nx1) * (ny2 - ny1))
    if letter_area > original_area * 1.8:
        return
    block.xyxy = [nx1, ny1, nx2, ny2]
    block.lines = [[[nx1, ny1], [nx2, ny1], [nx2, ny2], [nx1, ny2]]]
    block._bounding_rect = None


def _sfx_ink_mask(crop: np.ndarray) -> np.ndarray:
    if crop is None or crop.size == 0:
        return np.zeros((1, 1), np.uint8)
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) if crop.ndim == 3 else crop
    box_h, box_w = gray.shape[:2]
    if float(gray.mean()) < 145:
        bright = (gray > max(188, int(gray.mean()) + 36)).astype(np.uint8) * 255
        bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(bright, 8)
        keep = np.zeros_like(bright)
        for index in range(1, count):
            x, y, w, h, area = [int(v) for v in stats[index]]
            if 12 <= area <= 1800 and w < box_w * 0.9 and h < box_h * 0.9:
                keep[labels == index] = 255
        return keep
    cleaned = (gray < 130).astype(np.uint8) * 255
    min_run = max(36, int(box_w * 0.34))
    for y in range(box_h):
        x = 0
        while x < box_w:
            if cleaned[y, x] == 0:
                x += 1
                continue
            start = x
            while x < box_w and cleaned[y, x] > 0:
                x += 1
            if x - start >= min_run:
                cleaned[y, start:x] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cleaned, 8)
    keep = np.zeros_like(cleaned)
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 8 or area > 2600 or w > box_w * 0.96 or h > box_h * 0.9:
            continue
        keep[labels == index] = 255
    return keep


def _sfx_color_mask(crop: np.ndarray) -> np.ndarray:
    if crop is None or crop.size == 0 or crop.ndim != 3:
        return np.zeros((1, 1), np.uint8)
    mx = crop.max(axis=2).astype(np.int16)
    mn = crop.min(axis=2).astype(np.int16)
    sat = (((mx - mn) > 36) & (mx > 70)).astype(np.uint8) * 255
    count, labels, stats, _ = cv2.connectedComponentsWithStats(sat, 8)
    keep = np.zeros_like(sat)
    box_h, box_w = sat.shape[:2]
    kept = 0
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 40 or area > box_w * box_h * 0.62 or w > box_w * 0.98 or h > box_h * 0.98:
            continue
        keep[labels == index] = 255
        kept += area
    if kept < 60 or kept > box_w * box_h * 0.7:
        return np.zeros_like(sat)
    return keep


def _sfx_word_mask(crop: np.ndarray, word: str) -> np.ndarray:
    word = (word or "").upper()
    if crop is None or crop.size == 0 or crop.ndim != 3:
        return np.zeros((1, 1), np.uint8)
    if word in {"UPSET", "ANXIOUS"}:
        mask = _blue_sfx_mask(crop)
        if int((mask > 0).sum()) >= 80:
            gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
            near = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
            outline = ((gray > 200) & (near > 0)).astype(np.uint8) * 255
            return cv2.dilate(cv2.bitwise_or(mask, outline), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    if word in {"YELL"}:
        mask = _warm_letter_cluster(crop)
        if int((mask > 0).sum()) >= 80:
            return mask
    if word in {"EAGER"}:
        mask = _eager_letter_mask(crop)
        if int((mask > 0).sum()) >= 40:
            return mask
    if word in {"TREMBLE", "TIREMBLE", "SHAKE"}:
        mask = _tremble_letter_mask(crop)
        if int((mask > 0).sum()) >= 40:
            return mask
    return _sfx_letter_mask(crop)


def _warm_letter_cluster(crop: np.ndarray) -> np.ndarray:
    red = crop[:, :, 0].astype(np.int16)
    blue = crop[:, :, 2].astype(np.int16)
    mx = crop.max(axis=2).astype(np.int16)
    mn = crop.min(axis=2).astype(np.int16)
    sat = mx - mn
    seed = ((red > blue + 28) & (red > 130) & (sat > 55)).astype(np.uint8) * 255
    if int((seed > 0).sum()) < 80:
        return np.zeros(crop.shape[:2], np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(seed, 8)
    box_h, box_w = seed.shape
    pieces = []
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 180 or area > box_w * box_h * 0.22 or w < 18 or h < 28 or h > 150:
            continue
        if x <= max(12, int(box_w * 0.18)) and (w >= 84 or h >= 120):
            continue
        pieces.append((index, x, y, w, h, area, y + h / 2))
    if not pieces:
        return np.zeros_like(seed)
    pieces = [piece for piece in pieces if piece[3] <= 92 and piece[4] <= 128]
    if not pieces:
        return np.zeros_like(seed)
    bodies = [piece for piece in pieces if piece[4] >= 70]
    if len(bodies) < 2:
        bodies = pieces
    bodies.sort(key=lambda item: item[1] + item[3] / 2)
    groups = [[bodies[0]]]
    for piece in bodies[1:]:
        prev = groups[-1][-1]
        same_row = abs(piece[6] - prev[6]) <= 48
        if same_row and piece[1] <= prev[1] + prev[3] + 36:
            groups[-1].append(piece)
        else:
            groups.append([piece])
    best = max(groups, key=lambda group: sum(item[5] for item in group))
    bx1 = min(item[1] for item in best)
    bx2 = max(item[1] + item[3] for item in best)
    by1 = min(item[2] for item in best)
    by2 = max(item[2] + item[4] for item in best)
    used = {id(best)}
    merged = True
    while merged:
        merged = False
        for group in groups:
            if id(group) in used:
                continue
            gx1 = min(item[1] for item in group)
            gx2 = max(item[1] + item[3] for item in group)
            gy1 = min(item[2] for item in group)
            gy2 = max(item[2] + item[4] for item in group)
            close_x = gx1 <= bx2 + 36 and gx2 >= bx1 - 36
            close_y = gy1 <= by2 + 28 and gy2 >= by1 - 28
            if close_x and close_y and gx1 >= bx1 - 90:
                best.extend(group)
                used.add(id(group))
                bx1, bx2 = min(bx1, gx1), max(bx2, gx2)
                by1, by2 = min(by1, gy1), max(by2, gy2)
                merged = True
    keep = np.zeros_like(seed)
    for index, *_rest in best:
        keep[labels == index] = 255
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    near = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    outline = ((gray > 175) & (near > 0)).astype(np.uint8) * 255
    shadow = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 29)))
    down = np.zeros_like(keep)
    down[16:] = keep[:-16]
    shadow = cv2.bitwise_or(shadow, cv2.dilate(down, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 17))))
    warm = ((crop[:, :, 0].astype(np.int16) > crop[:, :, 2].astype(np.int16) + 12) & (crop[:, :, 0] > 100) & (shadow > 0)).astype(np.uint8) * 255
    pale = ((gray > 168) & (shadow > 0) & (crop[:, :, 0].astype(np.int16) > crop[:, :, 2].astype(np.int16) + 6)).astype(np.uint8) * 255
    return cv2.dilate(cv2.bitwise_or(cv2.bitwise_or(cv2.bitwise_or(keep, outline), warm), pale), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))


def _eager_letter_mask(crop: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    sat = crop.max(axis=2).astype(np.int16) - crop.min(axis=2).astype(np.int16)
    bright = ((gray > 188) & (sat < 48)).astype(np.uint8) * 255
    dark = (gray < 100).astype(np.uint8) * 255
    near_dark = cv2.dilate(dark, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    bright = cv2.bitwise_and(bright, near_dark)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(bright, 8)
    keep = np.zeros_like(bright)
    box_h, box_w = bright.shape
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 18 or area > 2200 or w > box_w * 0.42 or h > box_h * 0.55:
            continue
        if y <= 2 or y + h >= box_h - 2:
            continue
        if float((gray[labels == index] < 60).mean()) > 0.08:
            continue
        if y + h / 2 > box_h * 0.72:
            continue
        if w >= 36 and h <= 7:
            continue
        if float(sat[labels == index].mean()) > 36:
            continue
        if float(gray[labels == index].mean()) < 165:
            continue
        keep[labels == index] = 255
    if int((keep > 0).sum()) < 40:
        return np.zeros_like(bright)
    near = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    outline = ((gray < 110) & (near > 0)).astype(np.uint8) * 255
    letter_left = int(np.where(keep > 0)[1].min()) if np.any(keep) else 0
    outline[:, :max(0, letter_left - 2)] = 0
    near_core = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))) > 0
    outline[~near_core] = 0
    outline[(gray < 55) & ~near_core] = 0
    keep[gray < 55] = 0
    mask = cv2.bitwise_or(keep, outline)
    mask[gray < 48] = 0
    return cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))


def _tremble_letter_mask(crop: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    sat = crop.max(axis=2).astype(np.int16) - crop.min(axis=2).astype(np.int16)
    bright = ((gray > 198) & (sat < 28)).astype(np.uint8) * 255
    dark = (gray < 105).astype(np.uint8) * 255
    near_dark = cv2.dilate(dark, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    letters = cv2.bitwise_and(bright, near_dark)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(letters, 8)
    keep = np.zeros_like(letters)
    pieces = []
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 70 or area > 700 or w < 16 or w > 68 or h < 26 or h > 78:
            continue
        if float(sat[labels == index].mean()) > 26:
            continue
        if float(gray[labels == index].mean()) < 210:
            continue
        pieces.append((index, x, y, w, h, area, y + h / 2))
    if len(pieces) < 3:
        return np.zeros_like(letters)
    pieces.sort(key=lambda item: item[1])
    groups = [[pieces[0]]]
    for piece in pieces[1:]:
        prev = groups[-1][-1]
        if piece[1] <= prev[1] + prev[3] + 52 and abs(piece[6] - prev[6]) <= 64:
            groups[-1].append(piece)
        else:
            groups.append([piece])
    best = max(groups, key=lambda group: (len(group), sum(item[5] for item in group)))
    if len(best) < 3:
        return np.zeros_like(letters)
    changed = True
    while changed:
        changed = False
        bx1 = min(item[1] for item in best)
        bx2 = max(item[1] + item[3] for item in best)
        by = sum(item[6] for item in best) / len(best)
        for piece in pieces:
            if piece in best:
                continue
            close = piece[1] <= bx2 + 40 and piece[1] + piece[3] >= bx1 - 40
            if close and abs(piece[6] - by) <= 70:
                best.append(piece)
                changed = True
    for index, *_rest in best:
        keep[labels == index] = 255
    near = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    outline = ((gray < 110) & (near > 0) & (sat < 28)).astype(np.uint8) * 255
    skin = ((sat > 28) & (gray > 120) & (gray < 230)).astype(np.uint8) * 255
    outline[skin > 0] = 0
    dark_line = (gray < 80).astype(np.uint8) * 255
    panel = cv2.morphologyEx(dark_line, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (18, 1)))
    panel = cv2.bitwise_or(panel, cv2.morphologyEx(dark_line, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 18))))
    panel = cv2.dilate(panel, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    white_core = keep > 0
    outline[panel > 0] = 0
    keep[(panel > 0) & (gray < 170)] = 0
    skin = ((sat > 18) & (gray > 85) & (gray < 235)).astype(np.uint8) * 255
    near_skin = cv2.dilate(skin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    outline[(near_skin > 0) & ~white_core] = 0
    keep[(near_skin > 0) & (gray < 200)] = 0
    letters = cv2.bitwise_or(keep, outline)
    closed = cv2.morphologyEx(letters, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(letters)
    cv2.drawContours(filled, contours, -1, 255, -1)
    filled[panel > 0] = 0
    filled[(near_skin > 0) & (gray < 195) & (sat > 16)] = 0
    skin_edge = ((sat > 16) & (gray > 90) & (gray < 230)).astype(np.uint8) * 255
    filled[skin_edge > 0] = 0
    return filled


def _sfx_letter_mask(crop: np.ndarray) -> np.ndarray:
    if crop is None or crop.size == 0 or crop.ndim != 3:
        return np.zeros((1, 1), np.uint8)
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    blue = _blue_sfx_mask(crop)
    warm = _warm_sfx_mask(crop)
    blue_n = int((blue > 0).sum())
    warm_n = int((warm > 0).sum())
    if warm_n >= 80 and float(gray.mean()) < 170 and warm_n >= blue_n:
        return warm
    if blue_n >= 80:
        return blue
    color = _sfx_color_mask(crop)
    if int((color > 0).sum()) >= 80:
        mx = crop.max(axis=2).astype(np.int16)
        mn = crop.min(axis=2).astype(np.int16)
        sat = float((mx - mn)[color > 0].mean()) if np.any(color) else 0.0
        if sat >= 40:
            near = cv2.dilate(color, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
            outlined = _outlined_sfx_mask(gray)
            merged = cv2.bitwise_or(color, cv2.bitwise_and(outlined, near))
            cleaned = _clean_sfx_mask(merged)
            if int((cleaned > 0).sum()) >= int((color > 0).sum()) * 0.6 and int((cleaned > 0).sum()) <= crop.shape[0] * crop.shape[1] * 0.42:
                return cv2.dilate(cleaned, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
            if int((color > 0).sum()) <= crop.shape[0] * crop.shape[1] * 0.42:
                return cv2.dilate(color, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    if float(gray.mean()) < 176:
        bright = (gray > max(200, int(gray.mean()) + 42)).astype(np.uint8) * 255
        dark = (gray < 90).astype(np.uint8) * 255
        near_dark = cv2.dilate(dark, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        bright = cv2.bitwise_and(bright, near_dark)
        cleaned = _clean_sfx_mask(bright, drop_large=True)
        if int((cleaned > 0).sum()) >= 40:
            return cv2.dilate(cleaned, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    outlined = _outlined_sfx_mask(gray)
    if int((outlined > 0).sum()) >= 40:
        return outlined
    return _clean_sfx_mask(_sfx_ink_mask(crop))


def _clean_sfx_mask(mask: np.ndarray, drop_large: bool = False) -> np.ndarray:
    if mask is None or mask.size == 0:
        return np.zeros((1, 1), np.uint8)
    box_h, box_w = mask.shape[:2]
    cleaned = mask.copy()
    min_run = max(28, int(box_w * 0.42))
    for y in range(box_h):
        x = 0
        while x < box_w:
            if cleaned[y, x] == 0:
                x += 1
                continue
            start = x
            while x < box_w and cleaned[y, x] > 0:
                x += 1
            if x - start >= min_run:
                cleaned[y, start:x] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cleaned, 8)
    keep = np.zeros_like(cleaned)
    kept = 0
    limit = 0.42 if drop_large else 0.55
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 10 or area > box_w * box_h * max(limit, 0.72):
            continue
        if w > box_w * 0.96 and h < 12:
            continue
        if drop_large and (w > box_w * 0.7 or h > box_h * 0.7):
            continue
        touches = x <= 1 or y <= 1 or x + w >= box_w - 1 or y + h >= box_h - 1
        if touches and area < box_w * box_h * 0.08:
            continue
        keep[labels == index] = 255
        kept += area
    if kept < 24:
        return np.zeros_like(cleaned)
    return keep


def _warm_sfx_mask(crop: np.ndarray) -> np.ndarray:
    if crop is None or crop.size == 0 or crop.ndim != 3:
        return np.zeros((1, 1), np.uint8)
    red = crop[:, :, 0].astype(np.int16)
    blue = crop[:, :, 2].astype(np.int16)
    mx = crop.max(axis=2).astype(np.int16)
    mn = crop.min(axis=2).astype(np.int16)
    seed = ((red > blue + 28) & (red > 120) & ((mx - mn) > 36)).astype(np.uint8) * 255
    if int((seed > 0).sum()) < 80:
        return np.zeros(crop.shape[:2], np.uint8)
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    near = cv2.dilate(seed, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    outline = ((gray > 185) & (near > 0)).astype(np.uint8) * 255
    letters = cv2.bitwise_or(seed, outline)
    letters = cv2.morphologyEx(letters, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(letters, 8)
    keep = np.zeros_like(letters)
    box_h, box_w = letters.shape
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 40 or area > box_w * box_h * 0.45:
            continue
        if w > box_w * 0.96 and h < 18:
            continue
        keep[labels == index] = 255
    kept = int((keep > 0).sum())
    if kept < 80 or kept > box_w * box_h * 0.5:
        return np.zeros_like(letters)
    return keep


def _blue_sfx_mask(crop: np.ndarray) -> np.ndarray:
    if crop is None or crop.size == 0 or crop.ndim != 3:
        return np.zeros((1, 1), np.uint8)
    red = crop[:, :, 0].astype(np.int16)
    green = crop[:, :, 1].astype(np.int16)
    blue = crop[:, :, 2].astype(np.int16)
    mx = crop.max(axis=2).astype(np.int16)
    mn = crop.min(axis=2).astype(np.int16)
    seed = ((blue > red + 18) & (blue > green + 6) & ((mx - mn) > 28) & (mx > 60)).astype(np.uint8) * 255
    seed_count = int((seed > 0).sum())
    if seed_count < 80 or seed_count > crop.shape[0] * crop.shape[1] * 0.28:
        return np.zeros(crop.shape[:2], np.uint8)
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    near = cv2.dilate(seed, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    outline = ((gray > 175) & (near > 0)).astype(np.uint8) * 255
    body = ((gray < 170) & (near > 0) & (blue > red + 10) & (blue > green + 2)).astype(np.uint8) * 255
    letters = cv2.bitwise_or(seed, cv2.bitwise_or(outline, body))
    letters = cv2.morphologyEx(letters, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(letters, 8)
    keep = np.zeros_like(letters)
    box_h, box_w = letters.shape
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 18 or area > box_w * box_h * 0.42:
            continue
        if w > box_w * 0.92 or h > box_h * 0.92:
            continue
        keep[labels == index] = 255
    kept = int((keep > 0).sum())
    if kept < 80 or kept > box_w * box_h * 0.45:
        return np.zeros_like(letters)
    if float((blue - red)[keep > 0].mean()) < 12:
        return np.zeros_like(letters)
    ys, xs = np.where(keep > 0)
    if int(xs.max() - xs.min()) < box_w * 0.42 or int(ys.max() - ys.min()) < box_h * 0.28:
        return np.zeros_like(letters)
    return cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))


def _outlined_sfx_mask(gray: np.ndarray) -> np.ndarray:
    box_h, box_w = gray.shape[:2]
    dark = (gray < 145).astype(np.uint8) * 255
    horiz = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (55, 1)))
    vert = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 55)))
    letters = dark.copy()
    letters[(horiz > 0) | (vert > 0)] = 0
    filled = cv2.morphologyEx(letters, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    opened = cv2.morphologyEx(filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(opened, 8)
    keep = np.zeros_like(opened)
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 80 or w > box_w * 0.92 or h > box_h * 0.92:
            continue
        if w > box_w * 0.7 and h < 16:
            continue
        keep[labels == index] = 255
    if int((keep > 0).sum()) < 40:
        return np.zeros_like(dark)
    near = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    mask = cv2.bitwise_and(letters, near)
    return cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))


def _bubble_outline_mask(gray: np.ndarray) -> np.ndarray:
    dark = (gray < 110).astype(np.uint8)
    light = (gray > 205).astype(np.float32)
    light_frac = cv2.boxFilter(light, -1, (11, 11))
    near_light = cv2.dilate((gray > 205).astype(np.uint8), np.ones((5, 5), np.uint8))
    outside = (light_frac < 0.42).astype(np.uint8)
    near_outside = cv2.dilate(outside, np.ones((9, 9), np.uint8))
    outline = ((dark > 0) & (near_light > 0) & (near_outside > 0) & (light_frac < 0.78)).astype(np.uint8) * 255
    return outline


def _sfx_claimed(blocks: List[TextBlock], x1: int, y1: int, x2: int, y2: int) -> bool:
    area = max(1, (x2 - x1) * (y2 - y1))
    for block in blocks:
        bx1, by1, bx2, by2 = [int(v) for v in block.xyxy]
        ix1, iy1 = max(x1, bx1), max(y1, by1)
        ix2, iy2 = min(x2, bx2), min(y2, by2)
        if ix2 <= ix1 or iy2 <= iy1:
            continue
        overlap = (ix2 - ix1) * (iy2 - iy1) / area
        block_area = max(1, (bx2 - bx1) * (by2 - by1))
        if block_area > area * 1.8:
            continue
        if overlap >= 0.28:
            return True
    return False


def _sfx_letters(block: TextBlock) -> str:
    from ballontranslator.utils.translation_polish import _SFX
    letters = re.sub(r"[^A-Za-z]", "", block.get_text() or "").upper()
    return letters if letters in _SFX else ""


def _rebuild_sfx_background(original: np.ndarray, inpainted: np.ndarray, blocks: List[TextBlock]) -> np.ndarray:
    if original is None or inpainted is None or not blocks:
        return inpainted
    result = inpainted.copy()
    im_h, im_w = original.shape[:2]
    for block in blocks:
        word = _sfx_letters(block)
        if word not in {"YELL", "UPSET", "EAGER", "TREMBLE", "TIREMBLE", "SHAKE"}:
            continue
        x1, y1, x2, y2 = [int(v) for v in block.xyxy]
        pad = 18
        x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
        x2, y2 = min(im_w, x2 + pad), min(im_h, y2 + pad)
        crop = original[y1:y2, x1:x2]
        if crop.size == 0 or crop.ndim != 3:
            continue
        letters = _sfx_word_mask(crop, word)
        if int((letters > 0).sum()) < 24:
            continue
        letters = cv2.dilate(letters, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        if word not in {"EAGER", "TREMBLE", "TIREMBLE", "SHAKE"}:
            letters = _protect_sfx_art(crop, letters, word)
        if int((letters > 0).sum()) < 24:
            continue
        if word in {"EAGER", "TREMBLE", "TIREMBLE", "SHAKE"}:
            filled = _fill_masked_from_neighbors(crop, letters)
        else:
            bgr = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
            filled = cv2.inpaint(bgr, letters, 7, cv2.INPAINT_TELEA)
            filled = cv2.cvtColor(filled, cv2.COLOR_BGR2RGB)
        current = result[y1:y2, x1:x2]
        current[letters > 0] = filled[letters > 0]
        untouched = letters == 0
        already_clean = np.abs(current.astype(np.int16) - crop.astype(np.int16)).sum(axis=2) > 36
        current[untouched & ~already_clean] = crop[untouched & ~already_clean]
        if word in {"TREMBLE", "TIREMBLE", "SHAKE", "EAGER"}:
            gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
            dark = (gray < 75).astype(np.uint8) * 255
            lines = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (18, 1)))
            lines = cv2.bitwise_or(lines, cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 18))))
            current[lines > 0] = crop[lines > 0]
            if word != "EAGER":
                sat = crop.max(axis=2).astype(np.int16) - crop.min(axis=2).astype(np.int16)
                skin = (sat > 20) & (gray > 100) & (gray < 230) & (letters == 0)
                current[skin] = crop[skin]
        result[y1:y2, x1:x2] = current
    return result


def _fill_masked_from_neighbors(crop: np.ndarray, mask: np.ndarray) -> np.ndarray:
    filled = crop.copy()
    known = mask == 0
    if not np.any(known) or not np.any(mask):
        return filled
    weight = known.astype(np.float32)
    for channel in range(crop.shape[2]):
        values = crop[:, :, channel].astype(np.float32) * weight
        for radius in (9, 17, 29):
            blurred = cv2.blur(values, (radius, radius))
            cover = cv2.blur(weight, (radius, radius))
            usable = (mask > 0) & (cover > 0.08)
            filled[:, :, channel][usable] = np.clip(blurred[usable] / cover[usable], 0, 255).astype(np.uint8)
            values = filled[:, :, channel].astype(np.float32) * np.maximum(weight, usable.astype(np.float32))
            weight = np.maximum(weight, usable.astype(np.float32))
    return filled


def _fill_masked_from_sides(crop: np.ndarray, mask: np.ndarray) -> np.ndarray:
    filled = crop.copy()
    height, width = mask.shape[:2]
    for y in range(height):
        x = 0
        while x < width:
            if mask[y, x] == 0:
                x += 1
                continue
            start = x
            while x < width and mask[y, x] > 0:
                x += 1
            left = start - 1
            right = x
            if left >= 0 and right < width:
                left_color = crop[y, left].astype(np.int16)
                right_color = crop[y, right].astype(np.int16)
                for xx in range(start, x):
                    filled[y, xx] = left_color if (xx - left) <= (right - xx) else right_color
            elif left >= 0:
                filled[y, start:x] = crop[y, left]
            elif right < width:
                filled[y, start:x] = crop[y, right]
    return filled


def _erase_sfx_remnants(original: np.ndarray, inpainted: np.ndarray, blocks: List[TextBlock]) -> np.ndarray:
    if original is None or inpainted is None or not blocks:
        return inpainted
    result = inpainted.copy()
    im_h, im_w = original.shape[:2]
    gray_o = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    for block in blocks:
        if not _sfx_letters(block):
            continue
        x1, y1, x2, y2 = [int(v) for v in block.xyxy]
        pad = 22 if _sfx_letters(block) in {"YELL", "EAGER", "TREMBLE", "TIREMBLE"} else 8
        x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
        x2, y2 = min(im_w, x2 + pad), min(im_h, y2 + pad)
        if x2 - x1 < 8 or y2 - y1 < 8:
            continue
        crop_o = original[y1:y2, x1:x2]
        crop_i = result[y1:y2, x1:x2]
        if crop_o.size == 0 or crop_o.ndim != 3:
            continue
        letters = _sfx_word_mask(crop_o, _sfx_letters(block))
        if int((letters > 0).sum()) < 20:
            continue
        gray_i = cv2.cvtColor(crop_i, cv2.COLOR_RGB2GRAY) if crop_i.ndim == 3 else crop_i
        gray_o = cv2.cvtColor(crop_o, cv2.COLOR_RGB2GRAY) if crop_o.ndim == 3 else crop_o
        same = np.abs(gray_i.astype(np.int16) - gray_o.astype(np.int16)) < 36
        leftover = ((letters > 0) & same).astype(np.uint8) * 255
        grow = 3 if _sfx_letters(block) in {"YELL", "EAGER", "TREMBLE", "TIREMBLE"} else 9
        leftover = cv2.dilate(leftover, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow, grow)))
        leftover = cv2.bitwise_or(leftover, letters)
        if crop_i.ndim == 3:
            local = cv2.medianBlur(gray_i, 11)
            pale = ((letters > 0) & (gray_i > 168) & (gray_i.astype(np.int16) > local.astype(np.int16) + 10)).astype(np.uint8) * 255
            leftover = cv2.bitwise_or(leftover, pale)
        leftover = _protect_sfx_art(crop_o, leftover, _sfx_letters(block))
        if int((leftover > 0).sum()) < 16:
            continue
        if float((gray_o > 200).mean()) >= 0.55:
            crop_i[leftover > 0] = (255, 255, 255)
            result[y1:y2, x1:x2] = crop_i
            continue
        bgr = cv2.cvtColor(crop_i, cv2.COLOR_RGB2BGR) if crop_i.ndim == 3 else crop_i
        filled = cv2.inpaint(bgr, leftover, 11, cv2.INPAINT_NS)
        if filled.ndim == 3:
            filled = cv2.cvtColor(filled, cv2.COLOR_BGR2RGB)
        gray_f = cv2.cvtColor(filled, cv2.COLOR_RGB2GRAY) if filled.ndim == 3 else filled
        local = cv2.medianBlur(gray_f, 9)
        ghost = ((letters > 0) & (np.abs(gray_f.astype(np.int16) - local.astype(np.int16)) > 22)).astype(np.uint8) * 255
        still_warm = np.zeros(letters.shape, np.uint8)
        if crop_o.ndim == 3 and filled.ndim == 3:
            warm = (crop_o[:, :, 0].astype(np.int16) > crop_o[:, :, 2].astype(np.int16) + 24) & (crop_o[:, :, 0] > 120)
            close = np.abs(filled.astype(np.int16) - crop_o.astype(np.int16)).sum(axis=2) < 48
            still_warm = ((letters > 0) & warm & close).astype(np.uint8) * 255
        ghost = cv2.bitwise_or(ghost, still_warm)
        if int((ghost > 0).sum()) >= 12:
            ghost = cv2.dilate(ghost, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
            ghost[letters == 0] = 0
            ghost = _protect_sfx_art(crop_o, ghost, _sfx_letters(block))
            bgr = cv2.cvtColor(filled, cv2.COLOR_RGB2BGR) if filled.ndim == 3 else filled
            filled = cv2.inpaint(bgr, ghost, 9, cv2.INPAINT_NS)
            if filled.ndim == 3:
                filled = cv2.cvtColor(filled, cv2.COLOR_BGR2RGB)
        result[y1:y2, x1:x2] = filled
        _restore_sfx_art(crop_o, result[y1:y2, x1:x2], letters)
    return result


def _protect_sfx_art(crop: np.ndarray, mask: np.ndarray, word: str) -> np.ndarray:
    if crop is None or mask is None or crop.size == 0 or mask.size == 0:
        return mask
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) if crop.ndim == 3 else crop
    protected = mask.copy()
    word = (word or "").upper()
    if word in {"EAGER"}:
        protected[gray < 48] = 0
    if word in {"TREMBLE", "TIREMBLE", "SHAKE"}:
        sat = crop.max(axis=2).astype(np.int16) - crop.min(axis=2).astype(np.int16) if crop.ndim == 3 else np.zeros_like(gray)
        dark_line = (gray < 80).astype(np.uint8) * 255
        panel = cv2.morphologyEx(dark_line, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (16, 1)))
        panel = cv2.bitwise_or(panel, cv2.morphologyEx(dark_line, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 16))))
        panel = cv2.dilate(panel, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        protected[(panel > 0) & (gray < 175)] = 0
        core = cv2.erode(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        skin = (sat > 14) & (gray > 70) & (gray < 240)
        protected[skin & (gray < 190) & (core == 0)] = 0
    return protected


def _restore_sfx_art(original_crop: np.ndarray, current_crop: np.ndarray, letter_mask=None) -> None:
    if original_crop is None or current_crop is None or original_crop.shape != current_crop.shape:
        return
    gray = cv2.cvtColor(original_crop, cv2.COLOR_RGB2GRAY) if original_crop.ndim == 3 else original_crop
    sat = original_crop.max(axis=2).astype(np.int16) - original_crop.min(axis=2).astype(np.int16) if original_crop.ndim == 3 else np.zeros_like(gray)
    blocked = np.zeros(gray.shape, dtype=bool)
    if letter_mask is not None and getattr(letter_mask, "shape", None) == gray.shape:
        blocked = cv2.dilate((letter_mask > 0).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))) > 0
    skin = (sat > 28) & (gray > 80) & (gray < 235) & ~blocked
    current_crop[skin] = original_crop[skin]
    dark = (gray < 75).astype(np.uint8) * 255
    lines = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (16, 1)))
    lines = cv2.bitwise_or(lines, cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 16))))
    lines = cv2.dilate(lines, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    lines[blocked] = 0
    current_crop[lines > 0] = original_crop[lines > 0]
    if letter_mask is not None and getattr(letter_mask, "shape", None) == gray.shape:
        current_crop[~blocked] = original_crop[~blocked]


def _erase_empty_letter_marks(original: np.ndarray, inpainted: np.ndarray, blocks: List[TextBlock]) -> np.ndarray:
    if original is None or inpainted is None or not blocks:
        return inpainted
    result = inpainted.copy()
    gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY) if original.ndim == 3 else original
    im_h, im_w = gray.shape[:2]
    for blk in blocks:
        if (blk.translation or "").strip():
            continue
        letters = "".join(ch for ch in (blk.get_text() or "") if ch.isalpha())
        if len(letters) > 2:
            continue
        x1, y1, x2, y2 = [int(v) for v in blk.xyxy]
        if (x2 - x1) * (y2 - y1) > 6000 or x2 - x1 > 90 or y2 - y1 > 80:
            continue
        x1, y1 = max(0, x1 - 4), max(0, y1 - 4)
        x2, y2 = min(im_w, x2 + 4), min(im_h, y2 + 4)
        region = gray[y1:y2, x1:x2]
        if region.size == 0 or float((region > 175).mean()) < 0.45:
            continue
        crop = original[y1:y2, x1:x2]
        sat = crop.max(axis=2).astype(np.int16) - crop.min(axis=2).astype(np.int16) if crop.ndim == 3 else np.zeros_like(region)
        skin = (sat > 24) & (region > 70) & (region < 235)
        near_skin = cv2.dilate(skin.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))) > 0
        median = cv2.medianBlur(region, 11)
        delta = median.astype(np.int16) - region.astype(np.int16)
        light = cv2.boxFilter((region > 175).astype(np.float32), -1, (9, 9))
        marks = ((delta > 16) & (region < 188) & (region > 60) & (sat < 36) & (light > 0.34) & ~near_skin).astype(np.uint8) * 255
        marks = cv2.morphologyEx(marks, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(marks, 8)
        drop = np.zeros_like(marks)
        for index in range(1, count):
            x, y, w, h, area = [int(v) for v in stats[index]]
            if area < 10 or area > 500 or w > 36 or h > 46:
                continue
            if (w >= 22 and h <= 5) or (h >= 22 and w <= 5):
                continue
            component = labels == index
            if float(near_skin[component].mean()) > 0.25:
                continue
            drop[component] = 255
        if int((drop > 0).sum()) < 8:
            continue
        drop = cv2.dilate(drop, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        current = result[y1:y2, x1:x2]
        if float((region > 200).mean()) >= 0.55:
            current[drop > 0] = (255, 255, 255)
        else:
            bgr = cv2.cvtColor(current, cv2.COLOR_RGB2BGR) if current.ndim == 3 else current
            filled = cv2.inpaint(bgr, drop, 3, cv2.INPAINT_TELEA)
            if filled.ndim == 3:
                filled = cv2.cvtColor(filled, cv2.COLOR_BGR2RGB)
            current[:] = filled
        result[y1:y2, x1:x2] = current
    return result


def _missed_sfx_boxes(img: np.ndarray, blocks: List[TextBlock]) -> list[tuple[int, int, int, int]]:
    if img is None or img.ndim != 3:
        return []
    im_h, im_w = img.shape[:2]
    mx = img.max(axis=2).astype(np.int16)
    mn = img.min(axis=2).astype(np.int16)
    sat = (((mx - mn) > 42) & (mx > 80)).astype(np.uint8) * 255
    sat = cv2.morphologyEx(sat, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    count, _, stats, _ = cv2.connectedComponentsWithStats(sat, 8)
    boxes = []
    for index in range(1, count):
        x, y, w, h, area = [int(v) for v in stats[index]]
        if area < 700 or w < 42 or h < 28 or w > 420 or h > 240:
            continue
        x1, y1 = max(0, x - 10), max(0, y - 10)
        x2, y2 = min(im_w, x + w + 10), min(im_h, y + h + 10)
        if _sfx_claimed(blocks, x1, y1, x2, y2):
            continue
        boxes.append((x1, y1, x2, y2))
    return boxes


def _box_covered(blocks: List[TextBlock], x1: int, y1: int, x2: int, y2: int) -> bool:
    area = max(1, (x2 - x1) * (y2 - y1))
    for block in blocks:
        bx1, by1, bx2, by2 = [int(v) for v in block.xyxy]
        ix1, iy1 = max(x1, bx1), max(y1, by1)
        ix2, iy2 = min(x2, bx2), min(y2, by2)
        if ix2 <= ix1 or iy2 <= iy1:
            continue
        if (ix2 - ix1) * (iy2 - iy1) / area >= 0.28:
            return True
    return False


def _paint_sfx_mask(img: np.ndarray, mask, block: TextBlock):
    if img is None:
        return mask
    im_h, im_w = img.shape[:2]
    if mask is None:
        mask = np.zeros((im_h, im_w), np.uint8)
    x1, y1, x2, y2 = [int(v) for v in block.xyxy]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(im_w, x2), min(im_h, y2)
    crop = img[y1:y2, x1:x2]
    if crop.size == 0:
        return mask
    ink = _sfx_word_mask(crop, _sfx_letters(block))
    if int((ink > 0).sum()) < 24:
        ink = _sfx_color_mask(crop)
        if int((ink > 0).sum()) < 24:
            ink = _sfx_ink_mask(crop)
    if int((ink > 0).sum()) < 24:
        return mask
    grow = 3 if _sfx_letters(block) in {"TREMBLE", "TIREMBLE", "EAGER"} else 5
    ink = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow, grow)))
    ink = _protect_sfx_art(crop, ink, _sfx_letters(block))
    region = mask[y1:y2, x1:x2]
    region[:] = 0
    region[ink > 0] = 255
    mask[y1:y2, x1:x2] = region
    return mask

