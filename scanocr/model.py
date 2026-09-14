"""GTK- and Orca-independent document model."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Page:
    """One scanned page and its editable OCR text."""

    id: str
    image_fixture: str | None
    text: str
    original_image_path: str | None = None
    orientation: int = 0
    caret_offset: int = 0
    resolution: int | None = None

    def rotate_left(self) -> None:
        self.orientation = (self.orientation - 90) % 360

    def rotate_right(self) -> None:
        self.orientation = (self.orientation + 90) % 360


@dataclass
class Document:
    """An ordered collection of pages with one logical selection."""

    pages: list[Page] = field(default_factory=list)
    selected_page_id: str | None = None

    @property
    def selected_page(self) -> Page | None:
        return next((page for page in self.pages if page.id == self.selected_page_id), None)

    @property
    def selected_index(self) -> int | None:
        return next(
            (index for index, page in enumerate(self.pages) if page.id == self.selected_page_id),
            None,
        )

    def select(self, page_id: str) -> Page:
        page = next((page for page in self.pages if page.id == page_id), None)
        if page is None:
            raise ValueError(f"Unknown page id: {page_id}")
        self.selected_page_id = page_id
        return page

    def add_page(self, page: Page) -> None:
        if any(existing.id == page.id for existing in self.pages):
            raise ValueError(f"Duplicate page id: {page.id}")
        self.pages.append(page)
        self.selected_page_id = page.id

    def remove_selected(self) -> Page | None:
        index = self.selected_index
        if index is None:
            return None

        removed = self.pages.pop(index)
        if self.pages:
            successor_index = min(index, len(self.pages) - 1)
            self.selected_page_id = self.pages[successor_index].id
        else:
            self.selected_page_id = None
        return removed

    def remove_last(self) -> Page | None:
        if not self.pages:
            return None

        removed = self.pages.pop()
        if removed.id == self.selected_page_id:
            self.selected_page_id = self.pages[-1].id if self.pages else None
        return removed

    def clear(self) -> None:
        self.pages.clear()
        self.selected_page_id = None

    def move_selected(self, offset: int) -> bool:
        index = self.selected_index
        if index is None:
            return False
        destination = index + offset
        if destination < 0 or destination >= len(self.pages):
            return False
        self.pages[index], self.pages[destination] = self.pages[destination], self.pages[index]
        return True

    def rotate_selected_left(self) -> bool:
        if self.selected_page is None:
            return False
        self.selected_page.rotate_left()
        return True

    def rotate_selected_right(self) -> bool:
        if self.selected_page is None:
            return False
        self.selected_page.rotate_right()
        return True

    def set_selected_orientation(self, degrees: int) -> bool:
        if degrees not in (0, 90, 180, 270):
            raise ValueError(f"Unsupported orientation: {degrees}")
        page = self.selected_page
        if page is None or page.orientation == degrees:
            return False
        page.orientation = degrees
        return True
