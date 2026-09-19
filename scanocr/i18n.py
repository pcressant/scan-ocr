"""gettext setup shared by the application UI."""

from __future__ import annotations

import gettext
import os
from pathlib import Path
import sys
from typing import Final, Mapping, Sequence

GETTEXT_DOMAIN: Final = "scanocr"
SOURCE_LANGUAGE: Final = "en"
LOCALE_ENVIRONMENT_VARIABLE: Final = "SCANOCR_LOCALE_DIR"


def resolve_locale_dir(
    environment: Mapping[str, str] | None = None,
    package_dir: Path | None = None,
    prefixes: Sequence[str] | None = None,
) -> Path:
    """Return the first usable catalog directory.

    Packaging may name one explicitly. A source checkout keeps its compiled
    catalogs beside the package. An installed copy finds them under the
    interpreter's own prefix, which is where gettext would look as well; the
    directory is resolved rather than left implicit because the interface
    language list is built by scanning it.
    """

    environment = os.environ if environment is None else environment
    package_dir = Path(__file__).resolve().parent if package_dir is None else package_dir
    prefixes = (sys.prefix, sys.base_prefix) if prefixes is None else prefixes

    explicit = environment.get(LOCALE_ENVIRONMENT_VARIABLE, "")
    if explicit:
        return Path(explicit)

    checkout = package_dir.parent / "locale"
    if checkout.is_dir():
        return checkout
    for prefix in prefixes:
        installed = Path(prefix) / "share" / "locale"
        if installed.is_dir():
            return installed
    return checkout


LOCALE_DIR: Final = resolve_locale_dir()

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


def available_interface_languages(locale_dir: Path = LOCALE_DIR) -> tuple[str, ...]:
    """Return English plus languages having an installed compiled catalog."""

    available = {SOURCE_LANGUAGE}
    if locale_dir.is_dir():
        for directory in locale_dir.iterdir():
            catalog = directory / "LC_MESSAGES" / f"{GETTEXT_DOMAIN}.mo"
            if directory.is_dir() and catalog.is_file():
                available.add(directory.name)
    return tuple(sorted(available))


def _(message: str) -> str:
    return _translation.gettext(message)


def ngettext(singular: str, plural: str, number: int) -> str:
    return _translation.ngettext(singular, plural, number)
