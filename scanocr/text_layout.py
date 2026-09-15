"""GTK-independent layout of all page texts as one continuous document."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Sequence

from .model import Page


@dataclass(frozen=True)
class PageSpan:
    """Character offsets of one page; the heading is empty for a single page."""

    page_id: str
    heading_start: int
    body_start: int
    body_end: int


def body_text(page_text: str) -> str:
    """Drop Tesseract's trailing page break and final newlines."""

    return page_text.rstrip("\f\n")


def build_layout(
    pages: Sequence[Page],
    heading: Callable[[int], str],
    notes: Mapping[str, str] | None = None,
) -> tuple[str, tuple[PageSpan, ...]]:
    """Return the document text and each page's span.

    With several pages, every page body is preceded by its own heading line and
    consecutive pages are separated by exactly one newline. A note attached to a
    page is appended to its heading line, and gives a single page a heading.
    """

    notes = notes or {}
    several = len(pages) > 1
    parts: list[str] = []
    spans: list[PageSpan] = []
    offset = 0
    for position, page in enumerate(pages, start=1):
        title = ". ".join(
            part for part in (heading(position) if several else "", notes.get(page.id, "")) if part
        )
        prefix = (("" if position == 1 else "\n") + title + "\n") if title else ""
        body = body_text(page.text)
        heading_start = offset
        body_start = offset + len(prefix)
        body_end = body_start + len(body)
        parts.extend((prefix, body))
        spans.append(PageSpan(page.id, heading_start, body_start, body_end))
        offset = body_end
    return "".join(parts), tuple(spans)


def page_index_at(spans: Sequence[PageSpan], offset: int) -> int | None:
    """Return the page owning an offset.

    A page heading starts with the newline ending the previous page, so the
    offset of that newline still belongs to the previous page's last line.
    """

    if not spans:
        return None
    for index in range(len(spans) - 1, 0, -1):
        if offset > spans[index].heading_start:
            return index
    return 0
