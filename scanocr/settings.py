"""Persistent application preferences backed by GSettings."""

from __future__ import annotations

import locale
import os
from typing import Iterable, Protocol

SCHEMA_ID = "io.github.pcressant.ScanOCR"

# The schema range; a value outside it is refused silently by GSettings.
MINIMUM_WINDOW_SIZE = 360
MAXIMUM_WINDOW_SIZE = 32767
DEFAULT_WINDOW_SIZE = (1200, 620)

# Sample value, as a fraction of white, at and above which paper becomes white.
# A flatbed reads white office paper around 0.88 to 0.96, so a lighter point
# than these would leave the background visibly grey.
WHITE_POINTS = {"off": 1.0, "light": 0.90, "strong": 0.82}


class SettingsBackend(Protocol):
    def get_string(self, key: str) -> str: ...
    def set_string(self, key: str, value: str) -> bool: ...
    def get_int(self, key: str) -> int: ...
    def set_int(self, key: str, value: int) -> bool: ...
    def get_boolean(self, key: str) -> bool: ...
    def set_boolean(self, key: str, value: bool) -> bool: ...
    def sync(self) -> None: ...


class AppSettings:
    def __init__(self, backend: SettingsBackend | None = None) -> None:
        if backend is None:
            from gi.repository import Gio

            backend = Gio.Settings.new(SCHEMA_ID)
        self._settings = backend

    @property
    def interface_language(self) -> str:
        return self._settings.get_string("interface-language")

    @interface_language.setter
    def interface_language(self, value: str) -> None:
        self._settings.set_string("interface-language", value)

    @property
    def scanner_device(self) -> str:
        return self._settings.get_string("scanner-device")

    @scanner_device.setter
    def scanner_device(self, value: str) -> None:
        self._settings.set_string("scanner-device", value)

    @property
    def scan_resolution(self) -> int:
        return self._settings.get_int("scan-resolution")

    @scan_resolution.setter
    def scan_resolution(self, value: int) -> None:
        self._settings.set_int("scan-resolution", value)

    @property
    def scan_mode(self) -> str:
        return self._settings.get_string("scan-mode")

    @scan_mode.setter
    def scan_mode(self, value: str) -> None:
        self._settings.set_string("scan-mode", value)

    @property
    def ocr_language(self) -> str:
        return self._settings.get_string("ocr-language")

    @ocr_language.setter
    def ocr_language(self, value: str) -> None:
        self._settings.set_string("ocr-language", value)

    @property
    def preprocess(self) -> bool:
        return self._settings.get_boolean("preprocess")

    @preprocess.setter
    def preprocess(self, value: bool) -> None:
        self._settings.set_boolean("preprocess", value)

    @property
    def auto_orientation(self) -> bool:
        return self._settings.get_boolean("auto-orientation")

    @auto_orientation.setter
    def auto_orientation(self, value: bool) -> None:
        self._settings.set_boolean("auto-orientation", value)

    @property
    def printer(self) -> str:
        return self._settings.get_string("printer")

    @printer.setter
    def printer(self, value: str) -> None:
        self._settings.set_string("printer", value)

    @property
    def background_whitening(self) -> str:
        return self._settings.get_string("background-whitening")

    @background_whitening.setter
    def background_whitening(self, value: str) -> None:
        self._settings.set_string("background-whitening", value)

    @property
    def window_width(self) -> int:
        return self._settings.get_int("window-width")

    @window_width.setter
    def window_width(self, value: int) -> None:
        self._settings.set_int("window-width", value)

    @property
    def window_height(self) -> int:
        return self._settings.get_int("window-height")

    @window_height.setter
    def window_height(self, value: int) -> None:
        self._settings.set_int("window-height", value)

    @property
    def window_maximized(self) -> bool:
        return self._settings.get_boolean("window-maximized")

    @window_maximized.setter
    def window_maximized(self, value: bool) -> None:
        self._settings.set_boolean("window-maximized", value)

    def flush(self) -> None:
        """Make the last writes durable; GSettings otherwise defers them."""

        sync = getattr(self._settings, "sync", None)
        if sync is not None:
            sync()

    def effective_ocr_language(self, available: Iterable[str]) -> str:
        available_set = set(available)
        configured = self.ocr_language
        return configured if configured in available_set else "eng"


def white_point(level: str) -> float:
    """Return the white point of a whitening level; anything unknown is off.

    A value written by another version must degrade to no whitening rather than
    raise inside a worker thread.
    """

    return WHITE_POINTS.get(level, 1.0)


def clamped_window_size(width: int, height: int) -> tuple[int, int]:
    """Keep a stored geometry inside the schema range, ignoring absurd values."""

    def usable(value: int, default: int) -> int:
        if value <= 0:
            return default
        return max(MINIMUM_WINDOW_SIZE, min(value, MAXIMUM_WINDOW_SIZE))

    default_width, default_height = DEFAULT_WINDOW_SIZE
    return usable(width, default_width), usable(height, default_height)


def effective_printer(configured: str, available: Iterable[str]) -> tuple[str, bool]:
    """Return the printer to preselect and whether the configured one is missing."""

    if not configured:
        return "", False
    if configured in set(available):
        return configured, False
    return "", True


def system_language_candidates() -> tuple[str, ...]:
    values = []
    language_env = os.environ.get("LANGUAGE", "")
    values.extend(item for item in language_env.split(":") if item)
    current, _encoding = locale.getlocale()
    if current:
        values.append(current)
    normalized = []
    for value in values:
        normalized.append(value)
        normalized.append(value.split("_", 1)[0].split("-", 1)[0])
    return tuple(dict.fromkeys(normalized))


def effective_interface_language(
    configured: str,
    available: Iterable[str],
    system_languages: Iterable[str] | None = None,
) -> str:
    """Return a usable explicit language code; English is always the fallback."""

    available_set = set(available)
    if configured:
        return configured if configured in available_set else "en"
    candidates = system_language_candidates() if system_languages is None else system_languages
    for candidate in candidates:
        if candidate in available_set:
            return candidate
        base = candidate.split("_", 1)[0].split("-", 1)[0]
        if base in available_set:
            return base
    return "en"
