"""Locate the user guide matching the interface language."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

GUIDE_LANGUAGES: Final = ("en", "fr")
DEFAULT_GUIDE_LANGUAGE: Final = "en"
# Packaging sets SCANOCR_DOC_DIR to generated HTML guides; a source checkout
# falls back to the Markdown guides in the repository.
DOC_DIR: Final = Path(
    os.environ.get("SCANOCR_DOC_DIR", Path(__file__).resolve().parent.parent / "docs")
)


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
