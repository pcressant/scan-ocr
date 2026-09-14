"""Real ScanOCR acquisition, orientation, preprocessing, and OCR pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess
import tempfile
import uuid
from typing import Callable

from .model import Page
from .pnm import rotate_pnm
from .sane import ScannerDevice, acquire_page, discover_scanners, select_scanner


class PipelineError(RuntimeError):
    def __init__(self, stage: str, detail: str) -> None:
        super().__init__(detail)
        self.stage = stage
        self.detail = detail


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


def _run_text(args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


class ScanPipeline:
    """A single, synchronous job API intended to run off GTK's main loop."""

    def __init__(
        self,
        *,
        discover: Callable[[], tuple[ScannerDevice, ...]] = discover_scanners,
        acquire: Callable[[str, int, str, str], None] = acquire_page,
        run: Callable[[list[str], int], subprocess.CompletedProcess[str]] = _run_text,
        rotate: Callable[[str, str, int], None] = rotate_pnm,
        work_directory: str | None = None,
    ) -> None:
        self._discover = discover
        self._acquire = acquire
        self._run = run
        self._rotate = rotate
        self._temporary_directory = None
        if work_directory is None:
            self._temporary_directory = tempfile.TemporaryDirectory(prefix="scanocr-")
            work_directory = self._temporary_directory.name
        self.work_directory = Path(work_directory)
        self.work_directory.mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        if self._temporary_directory is not None:
            self._temporary_directory.cleanup()
            self._temporary_directory = None

    def scan(self, options: ScanOptions, session_device: str = "") -> Page:
        try:
            devices = self._discover()
        except Exception as error:
            raise PipelineError("acquisition", str(error)) from error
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
        try:
            self._acquire(device.device_id, options.resolution, options.mode, str(original))
        except Exception as error:
            raise PipelineError("acquisition", str(error)) from error
        if not original.is_file() or original.stat().st_size == 0:
            raise PipelineError("acquisition", "The scanner returned an empty image")

        orientation = (
            self._detect_orientation(original, options.resolution)
            if options.auto_orientation
            else 0
        )
        try:
            self._rotate(str(original), str(oriented), orientation)
        except Exception as error:
            raise PipelineError("orientation", str(error)) from error

        ocr_input = oriented
        if options.preprocess:
            try:
                result = self._run(
                    ["unpaper", "--overwrite", str(oriented), str(processed)],
                    180,
                )
            except (OSError, subprocess.SubprocessError) as error:
                raise PipelineError("preprocessing", str(error)) from error
            if result.returncode != 0 or not processed.is_file():
                raise PipelineError(
                    "preprocessing",
                    result.stderr.strip() or "unpaper failed",
                )
            ocr_input = processed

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
        except (OSError, subprocess.SubprocessError) as error:
            raise PipelineError("ocr", str(error)) from error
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
        except (OSError, subprocess.SubprocessError):
            return 0
        if result.returncode != 0:
            return 0
        return parse_orientation(f"{result.stdout}\n{result.stderr}")
