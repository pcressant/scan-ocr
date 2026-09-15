"""GTK-independent layout of all page texts as one continuous document."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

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
    pages: Sequence[Page], heading: Callable[[int], str]
) -> tuple[str, tuple[PageSpan, ...]]:
    """Return the document text and each page's span.

    With several pages, every page body is preceded by its own heading line and
    consecutive pages are separated by exactly one newline.
    """

    if len(pages) == 1:
        body = body_text(pages[0].text)
        return body, (PageSpan(pages[0].id, 0, 0, len(body)),)

    parts: list[str] = []
    spans: list[PageSpan] = []
    offset = 0
    for position, page in enumerate(pages, start=1):
        prefix = ("" if position == 1 else "\n") + heading(position) + "\n"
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
