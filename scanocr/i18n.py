"""gettext setup shared by the application UI."""

from __future__ import annotations

import gettext
import os
from pathlib import Path
from typing import Final

GETTEXT_DOMAIN: Final = "scanocr"
SOURCE_LANGUAGE: Final = "en"
LOCALE_DIR: Final = Path(
    os.environ.get(
        "SCANOCR_LOCALE_DIR",
        Path(__file__).resolve().parent.parent / "locale",
    )
)

gettext.bindtextdomain(GETTEXT_DOMAIN, LOCALE_DIR)
gettext.textdomain(GETTEXT_DOMAIN)

_translation: gettext.NullTranslations = gettext.translation(
    GETTEXT_DOMAIN,
    localedir=LOCALE_DIR,
    fallback=True,
)


def set_interface_language(language: str | None) -> None:
    """Select a UI language, or use the process locale when language is None."""

    global _translation
    languages = None if language is None else [language]
    _translation = gettext.translation(
        GETTEXT_DOMAIN,
        localedir=LOCALE_DIR,
        languages=languages,
        fallback=True,
    )


def available_interface_languages() -> tuple[str, ...]:
    """Return English plus languages having an installed compiled catalog."""

    available = {SOURCE_LANGUAGE}
    if LOCALE_DIR.is_dir():
        for directory in LOCALE_DIR.iterdir():
            catalog = directory / "LC_MESSAGES" / f"{GETTEXT_DOMAIN}.mo"
            if directory.is_dir() and catalog.is_file():
                available.add(directory.name)
    return tuple(sorted(available))


def _(message: str) -> str:
    return _translation.gettext(message)


def ngettext(singular: str, plural: str, number: int) -> str:
    return _translation.ngettext(singular, plural, number)
