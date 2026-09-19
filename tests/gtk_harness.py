"""Run interface tests against a virtual display, or skip them cleanly.

This module is a helper, not a test module: ``unittest`` discovery only
collects ``test*.py``. It is imported by every interface test and is the single
place that decides whether GTK can run at all.
"""

from __future__ import annotations

import atexit
from concurrent.futures import Future
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

from scanocr.dependencies import RuntimeCapabilities
from scanocr.i18n import set_interface_language
from scanocr.model import Page
from scanocr.pipeline import PipelineError, ScanOptions
from scanocr.settings import AppSettings
from tests.test_settings import MemoryBackend

_SCREEN = "1280x1024x24"
_STARTUP_SECONDS = 20

_state: dict[str, object] = {}
_workspace: tempfile.TemporaryDirectory | None = None

Adw = Gdk = Gio = GLib = Gtk = None  # Bound by require_gtk() once GTK is known to work.


def _workspace_directory() -> Path:
    """One temporary tree standing in for the session directories GTK expects."""

    global _workspace
    if _workspace is None:
        _workspace = tempfile.TemporaryDirectory(prefix="scanocr-gtk-tests-")
        atexit.register(_workspace.cleanup)
    return Path(_workspace.name)


def _start_virtual_display() -> str:
    """Start an Xvfb server and return its display, letting Xvfb pick the number.

    ``-displayfd`` makes the server choose a free display and write its number
    only once it accepts connections, which removes both the "display already
    taken" and the "connected before ready" races of a fixed number.
    """

    binary = shutil.which("Xvfb")
    if binary is None:
        raise unittest.SkipTest("no display is available and Xvfb is not installed")
    read_fd, write_fd = os.pipe()
    try:
        process = subprocess.Popen(
            [binary, "-displayfd", str(write_fd), "-screen", "0", _SCREEN, "-nolisten", "tcp"],
            pass_fds=(write_fd,),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as error:
        os.close(read_fd)
        raise unittest.SkipTest(f"Xvfb could not be started: {error}") from error
    finally:
        os.close(write_fd)

    atexit.register(_stop_virtual_display, process)
    with os.fdopen(read_fd) as pipe:
        deadline = time.monotonic() + _STARTUP_SECONDS
        number = ""
        while not number and time.monotonic() < deadline:
            number = pipe.readline().strip()
    if not number:
        raise unittest.SkipTest("Xvfb did not report a display number")
    return f":{number}"


def _stop_virtual_display(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()


def _prepare_environment() -> None:
    """Keep the tests off the session bus, off dconf, and out of the real HOME."""

    workspace = _workspace_directory()
    for name in ("HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
        directory = workspace / name.lower()
        directory.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault(name, str(directory))
    os.environ["GSETTINGS_BACKEND"] = "memory"
    os.environ["NO_AT_BRIDGE"] = "1"
    os.environ.setdefault("GDK_BACKEND", "x11")


def require_gtk() -> None:
    """Raise ``SkipTest`` with a specific reason unless GTK is usable here."""

    global Adw, Gdk, Gio, GLib, Gtk
    if "skip" in _state:
        raise unittest.SkipTest(str(_state["skip"]))
    if "ready" in _state:
        return

    def refuse(reason: str) -> None:
        _state["skip"] = reason
        raise unittest.SkipTest(reason)

    _prepare_environment()
    try:
        import gi
    except ImportError:
        refuse("PyGObject is not installed")
    try:
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
    except ValueError as error:
        refuse(f"the GTK or libadwaita typelib is unavailable: {error}")

    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        try:
            os.environ["DISPLAY"] = _start_virtual_display()
        except unittest.SkipTest as error:
            refuse(str(error))

    from gi.repository import Adw as _Adw, Gdk as _Gdk, Gio as _Gio
    from gi.repository import GLib as _GLib, Gtk as _Gtk

    if not _Gtk.init_check():
        refuse("GTK could not open the display")
    _Adw.init()
    Adw, Gdk, Gio, GLib, Gtk = _Adw, _Gdk, _Gio, _GLib, _Gtk
    _state["ready"] = True


def drain() -> None:
    """Dispatch every main-loop source that is ready right now."""

    context = GLib.MainContext.default()
    while context.iteration(False):
        pass


def wait_for(predicate, timeout: float = 2.0) -> bool:
    """Drain the main loop until a predicate holds, bounded by wall-clock time.

    The short sleep is what lets the application's 25 ms retry chains become
    ready; nothing here ever blocks on a nested main loop.
    """

    deadline = time.monotonic() + timeout
    while True:
        drain()
        if predicate():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.005)


class RecordingPageReady:
    """Stands in for PageReadyEmitter and records what was announced."""

    def __init__(self) -> None:
        self.events: list[tuple[str, int]] = []
        self.closed = False

    def emit(self, page_id: str, offset: int) -> bool:
        self.events.append((page_id, offset))
        return GLib.SOURCE_REMOVE

    def close(self) -> None:
        self.closed = True


class ImmediateExecutor:
    """Resolves each submission inline, so done callbacks fire before returning."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def submit(self, function, *args, **kwargs) -> Future:
        self.calls.append((function, args))
        future: Future = Future()
        future.set_running_or_notify_cancel()
        try:
            future.set_result(function(*args, **kwargs))
        except BaseException as error:  # Mirrors ThreadPoolExecutor's contract.
            future.set_exception(error)
        return future

    def shutdown(self, **_kwargs) -> None:
        pass


PNM_FIXTURE = b"P5\n2 2\n255\n\x10\x20\x30\x40"


class FakePipeline:
    """Scripted replacement for ScanPipeline; no external command ever runs."""

    def __init__(self, work_directory: Path) -> None:
        self.work_directory = Path(work_directory)
        self.work_directory.mkdir(parents=True, exist_ok=True)
        self.results: list = []
        self.pdf_pages = 1
        self.cancelled = False
        self.closed = False
        self.discarded: list[str] = []
        self._counter = 0

    def page(self, text: str = "Recognized text.\n", orientation: int = 0) -> Page:
        """Build a page whose original exists, so preview and export work."""

        self._counter += 1
        page_id = f"page-fake-{self._counter}"
        original = self.work_directory / f"{page_id}-original.pnm"
        original.write_bytes(PNM_FIXTURE)
        return Page(
            id=page_id,
            image_fixture=None,
            original_image_path=str(original),
            text=text,
            orientation=orientation,
            resolution=300,
        )

    def _next(self):
        result = self.results.pop(0) if self.results else self.page()
        if isinstance(result, BaseException):
            raise result
        return result

    def reset_cancellation(self) -> None:
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def close(self) -> None:
        self.closed = True

    def scan(self, _options: ScanOptions, _session_device: str = ""):
        return self._next()

    def pdf_page_count(self, _pdf_path: str) -> int:
        if isinstance(self.pdf_pages, BaseException):
            raise self.pdf_pages
        return self.pdf_pages

    def import_pdf_page(self, _pdf_path: str, _page_number: int, _options: ScanOptions):
        return self._next()

    def discard_page_files(self, page_id: str) -> None:
        self.discarded.append(page_id)


def capabilities(**overrides) -> RuntimeCapabilities:
    values = {
        "problems": (),
        "tesseract_languages": ("eng", "fra", "osd"),
        "cups_available": True,
        "pdf_import_available": True,
    }
    values.update(overrides)
    return RuntimeCapabilities(**values)


class GtkTestCase(unittest.TestCase):
    """Base class for tests that need a real GTK window."""

    @classmethod
    def setUpClass(cls) -> None:
        require_gtk()

    def setUp(self) -> None:
        from scanocr.app import ScanOCRWindow

        # Assert on the source strings, whatever locale the test machine uses.
        set_interface_language("en")
        self.addCleanup(set_interface_language, None)
        self._directory = tempfile.TemporaryDirectory(prefix="scanocr-window-")
        self.addCleanup(self._directory.cleanup)
        self.backend = MemoryBackend(getattr(self, "SETTINGS", None))
        self.settings = AppSettings(self.backend)
        self.page_ready = RecordingPageReady()
        self.executor = ImmediateExecutor()
        self.image_executor = ImmediateExecutor()
        self.pipeline = FakePipeline(Path(self._directory.name))
        self.application = Adw.Application(
            application_id="org.scanocr.ScanOCR.Tests",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.application.register(None)
        self.addCleanup(self._destroy)
        self.window = ScanOCRWindow(
            self.application,
            self.page_ready,
            self.settings,
            capabilities(),
            self.executor,
            self.image_executor,
            pipeline=self.pipeline,
        )

    def _destroy(self) -> None:
        window = getattr(self, "window", None)
        if window is not None:
            window.shutdown_work()
            window.destroy()
        drain()

    def present(self) -> None:
        """Map the window and skip when the display never makes it active."""

        self.window.present()
        if not wait_for(self.window.is_active, 5.0):
            self.skipTest("the virtual display never activated the window")

    def focus_editor(self) -> None:
        """Give the editor real GTK focus, or skip: no window manager is running."""

        self.present()
        self.window.text_view.set_sensitive(True)
        self.window.text_view.grab_focus()
        if not wait_for(self.window.text_view.has_focus, 5.0):
            self.skipTest("the virtual display grants no keyboard focus")

    def add_pages(self, count: int, texts=None) -> list[Page]:
        """Append recognized pages through the normal scan completion path."""

        pages = []
        for index in range(count):
            body = texts[index] if texts else f"Body of page {index + 1}.\n"
            page = self.pipeline.page(body)
            pages.append(page)
            self.window._on_scan_finished(resolved(page), scan_options())
            drain()
        return pages


def resolved(value) -> Future:
    future: Future = Future()
    future.set_running_or_notify_cancel()
    if isinstance(value, BaseException):
        future.set_exception(value)
    else:
        future.set_result(value)
    return future


def scan_options(**overrides) -> ScanOptions:
    values = {
        "preferred_device": "",
        "resolution": 300,
        "mode": "Color",
        "ocr_language": "eng",
        "preprocess": False,
        "auto_orientation": True,
    }
    values.update(overrides)
    return ScanOptions(**values)


__all__ = [
    "FakePipeline",
    "GtkTestCase",
    "ImmediateExecutor",
    "PipelineError",
    "RecordingPageReady",
    "capabilities",
    "drain",
    "require_gtk",
    "resolved",
    "scan_options",
    "wait_for",
]
