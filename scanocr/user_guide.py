"""Locate the user guide matching the interface language."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Final, Mapping, Sequence

GUIDE_LANGUAGES: Final = ("en", "fr")
DEFAULT_GUIDE_LANGUAGE: Final = "en"
DOC_ENVIRONMENT_VARIABLE: Final = "SCANOCR_DOC_DIR"


def resolve_doc_dir(
    environment: Mapping[str, str] | None = None,
    package_dir: Path | None = None,
    prefixes: Sequence[str] | None = None,
) -> Path:
    """Return the first usable guide directory.

    Packaging sets the environment variable to generated HTML guides. A source
    checkout falls back to the Markdown guides in the repository, and an
    installed copy to the documentation directory of the interpreter prefix.
    """

    environment = os.environ if environment is None else environment
    package_dir = Path(__file__).resolve().parent if package_dir is None else package_dir
    prefixes = (sys.prefix, sys.base_prefix) if prefixes is None else prefixes

    explicit = environment.get(DOC_ENVIRONMENT_VARIABLE, "")
    if explicit:
        return Path(explicit)

    checkout = package_dir.parent / "docs"
    if checkout.is_dir():
        return checkout
    for prefix in prefixes:
        installed = Path(prefix) / "share" / "doc" / "scanocr"
        if installed.is_dir():
            return installed
    return checkout


DOC_DIR: Final = resolve_doc_dir()


def guide_language(interface_language: str) -> str:
    base = interface_language.split("_", 1)[0].split("-", 1)[0].split(".", 1)[0].lower()
    return base if base in GUIDE_LANGUAGES else DEFAULT_GUIDE_LANGUAGE


def user_guide_path(interface_language: str, doc_dir: Path = DOC_DIR) -> Path | None:
    """Prefer the HTML guide in the interface language, then English, then Markdown."""

    languages = dict.fromkeys((guide_language(interface_language), DEFAULT_GUIDE_LANGUAGE))
    for extension in ("html", "md"):
        for language in languages:
            candidate = doc_dir / f"user-guide.{language}.{extension}"
            if candidate.is_file():
                return candidate
    return None
