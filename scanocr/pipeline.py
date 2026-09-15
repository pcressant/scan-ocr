"""Real ScanOCR acquisition, orientation, preprocessing, and OCR pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from pathlib import Path
import subprocess
import tempfile
import threading
import uuid
from typing import Any, Callable

from .model import Page
from .pnm import rotate_pnm
from .sane import ScannerDevice, acquire_page, discover_scanners, select_scanner


class PipelineError(RuntimeError):
    def __init__(self, stage: str, detail: str) -> None:
        super().__init__(detail)
        self.stage = stage
        self.detail = detail


class ScanCancelled(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The scan was cancelled")


class ScannerSelectionRequired(RuntimeError):
    def __init__(self, devices: tuple[ScannerDevice, ...]) -> None:
        super().__init__("A scanner must be selected")
        self.devices = devices


@dataclass(frozen=True)
class ScanOptions:
    preferred_device: str
    resolution: int
    mode: str
    ocr_language: str
    preprocess: bool
    auto_orientation: bool


def parse_orientation(output: str, minimum_confidence: float = 1.0) -> int:
    """Return Tesseract's clockwise correction, or zero when it is unreliable."""

    rotation = None
    confidence = None
    for line in output.splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            continue
        if key.strip() == "Rotate":
            try:
                rotation = int(value.strip())
            except ValueError:
                pass
        elif key.strip() == "Orientation confidence":
            try:
                confidence = float(value.strip())
            except ValueError:
                pass
    if rotation not in (0, 90, 180, 270):
        return 0
    if confidence is None or confidence < minimum_confidence:
        return 0
    return rotation


class ProcessCanceller:
    """Runs one external command at a time and can terminate it from another thread."""

    _TERMINATE_GRACE_SECONDS = 2

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._process: subprocess.Popen | None = None

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def reset(self) -> None:
        self._event.clear()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            process = self._process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(self._TERMINATE_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()

    def run(
        self,
        args: list[str],
        *,
        timeout: float | None = None,
        check: bool = False,
        capture_output: bool = False,
        **kwargs: Any,
    ) -> subprocess.CompletedProcess:
        """A cancellable equivalent of ``subprocess.run`` for ScanOCR's commands."""

        if capture_output:
            kwargs.setdefault("stdout", subprocess.PIPE)
            kwargs.setdefault("stderr", subprocess.PIPE)
        if self.cancelled:
            raise ScanCancelled()
        with subprocess.Popen(args, **kwargs) as process:
            with self._lock:
                self._process = process
            try:
                if self.cancelled:
                    process.terminate()
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            finally:
                with self._lock:
                    self._process = None
        result = subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
        if check:
            result.check_returncode()
        return result


class ScanPipeline:
    """A single, synchronous job API intended to run off GTK's main loop."""

    def __init__(
        self,
        *,
        discover: Callable[[], tuple[ScannerDevice, ...]] | None = None,
        acquire: Callable[[str, int, str, str], None] | None = None,
        run: Callable[[list[str], int], subprocess.CompletedProcess[str]] | None = None,
        rotate: Callable[[str, str, int], None] = rotate_pnm,
        work_directory: str | None = None,
    ) -> None:
        self._canceller = ProcessCanceller()
        canceller_run = self._canceller.run
        self._discover = discover or partial(
            discover_scanners,
            lambda args, timeout: canceller_run(
                args, capture_output=True, text=True, timeout=timeout
            ),
        )
        self._acquire = acquire or partial(acquire_page, run=canceller_run)
        self._run = run or (
            lambda args, timeout: canceller_run(
                args, capture_output=True, text=True, timeout=timeout
            )
        )
        self._rotate = rotate
        self._temporary_directory = None
        if work_directory is None:
            self._temporary_directory = tempfile.TemporaryDirectory(
                prefix="scanocr-", ignore_cleanup_errors=True
            )
            work_directory = self._temporary_directory.name
        self.work_directory = Path(work_directory)
        self.work_directory.mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        self.cancel()
        if self._temporary_directory is not None:
            self._temporary_directory.cleanup()
            self._temporary_directory = None

    def reset_cancellation(self) -> None:
        """Prepare the next scan; call before submitting it to the worker."""

        self._canceller.reset()

    def cancel(self) -> None:
        """Stop the running scan as soon as possible; safe from any thread."""

        self._canceller.cancel()

    def _check_cancelled(self, *paths: Path) -> None:
        if self._canceller.cancelled:
            for path in paths:
                path.unlink(missing_ok=True)
            raise ScanCancelled()

    def scan(self, options: ScanOptions, session_device: str = "") -> Page:
        try:
            return self._scan(options, session_device)
        except PipelineError as error:
            if self._canceller.cancelled:
                raise ScanCancelled() from error
            raise

    def _scan(self, options: ScanOptions, session_device: str) -> Page:
        self._check_cancelled()
        try:
            devices = self._discover()
        except ScanCancelled:
            raise
        except Exception as error:
            raise PipelineError("acquisition", str(error)) from error
        self._check_cancelled()
        if not devices:
            raise PipelineError("acquisition", "No scanner was found by SANE")

        requested_device = session_device or options.preferred_device
        device = select_scanner(devices, requested_device)
        if device is None:
            raise ScannerSelectionRequired(devices)

        page_id = f"page-{uuid.uuid4().hex}"
        original = self.work_directory / f"{page_id}-original.pnm"
        oriented = self.work_directory / f"{page_id}-oriented.pnm"
        processed = self.work_directory / f"{page_id}-processed.pnm"
        partial_files = (original, oriented, processed)
        try:
            self._acquire(device.device_id, options.resolution, options.mode, str(original))
        except ScanCancelled:
            self._check_cancelled(*partial_files)
            raise
        except Exception as error:
            self._check_cancelled(*partial_files)
            raise PipelineError("acquisition", str(error)) from error
        self._check_cancelled(*partial_files)
        if not original.is_file() or original.stat().st_size == 0:
            raise PipelineError("acquisition", "The scanner returned an empty image")

        orientation = (
            self._detect_orientation(original, options.resolution)
            if options.auto_orientation
            else 0
        )
        self._check_cancelled(*partial_files)
        try:
            self._rotate(str(original), str(oriented), orientation)
        except Exception as error:
            raise PipelineError("orientation", str(error)) from error

        self._check_cancelled(*partial_files)
        ocr_input = oriented
        if options.preprocess:
            try:
                result = self._run(
                    ["unpaper", "--overwrite", str(oriented), str(processed)],
                    180,
                )
            except ScanCancelled:
                self._check_cancelled(*partial_files)
                raise
            except (OSError, subprocess.SubprocessError) as error:
                self._check_cancelled(*partial_files)
                raise PipelineError("preprocessing", str(error)) from error
            self._check_cancelled(*partial_files)
            if result.returncode != 0 or not processed.is_file():
                raise PipelineError(
                    "preprocessing",
                    result.stderr.strip() or "unpaper failed",
                )
            ocr_input = processed

        self._check_cancelled(*partial_files)
        try:
            result = self._run(
                [
                    "tesseract",
                    str(ocr_input),
                    "stdout",
                    "--dpi",
                    str(options.resolution),
                    "-l",
                    options.ocr_language,
                ],
                180,
            )
        except ScanCancelled:
            self._check_cancelled(*partial_files)
            raise
        except (OSError, subprocess.SubprocessError) as error:
            self._check_cancelled(*partial_files)
            raise PipelineError("ocr", str(error)) from error
        self._check_cancelled(*partial_files)
        if result.returncode != 0:
            raise PipelineError("ocr", result.stderr.strip() or "Tesseract OCR failed")
        return Page(
            id=page_id,
            image_fixture=None,
            original_image_path=str(original),
            text=result.stdout,
            orientation=orientation,
            resolution=options.resolution,
        )

    def _detect_orientation(self, image: Path, resolution: int) -> int:
        """OSD failure is deliberately non-fatal and means orientation zero."""

        try:
            result = self._run(
                [
                    "tesseract",
                    str(image),
                    "stdout",
                    "--dpi",
                    str(resolution),
                    "-l",
                    "osd",
                    "--psm",
                    "0",
                ],
                60,
            )
        except ScanCancelled:
            raise
        except (OSError, subprocess.SubprocessError):
            return 0
        if result.returncode != 0:
            return 0
        return parse_orientation(f"{result.stdout}\n{result.stderr}")
