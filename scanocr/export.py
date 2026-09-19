"""GTK-independent export of page text and oriented page images."""

from __future__ import annotations

from typing import Iterable, Iterator
import zlib

from .model import Page
from .pnm import PnmImage, encode_png, read_pnm, rotate_image, to_display_samples, whitened

DEFAULT_RESOLUTION = 300


class ExportError(RuntimeError):
    pass


def document_text(pages: Iterable[Page]) -> str:
    """Join page texts with one form feed between consecutive pages."""

    texts = []
    for page in pages:
        text = page.text.rstrip("\f")
        if text and not text.endswith("\n"):
            text += "\n"
        texts.append(text)
    return "\f".join(texts)


def printable_pages(pages: Iterable[Page]) -> tuple[Page, ...]:
    return tuple(page for page in pages if page.original_image_path)


def page_resolution(page: Page) -> int:
    return page.resolution if page.resolution and page.resolution > 0 else DEFAULT_RESOLUTION


def oriented_image(page: Page, white_point: float = 1.0) -> PnmImage:
    """Render the untouched original with the page's orientation and background.

    Whitening first halves a deep image, so the rotation has half the planes to
    walk; the two transforms commute, so the result is the same either way.
    """

    if not page.original_image_path:
        raise ExportError("The page has no scanned image")
    try:
        image = read_pnm(page.original_image_path)
    except (OSError, ValueError) as error:
        raise ExportError(str(error)) from error
    return rotate_image(whitened(image, white_point), page.orientation)


def page_png(page: Page, white_point: float = 1.0) -> bytes:
    return encode_png(oriented_image(page, white_point))


def pdf_chunks(pages: Iterable[Page], white_point: float = 1.0) -> Iterator[bytes]:
    """Yield a PDF with one full-page image per page, at its scanned physical size."""

    pages = printable_pages(pages)
    if not pages:
        raise ExportError("No page has a scanned image")
    # Objects: 1 catalog, 2 page tree, then page, content, image for each page.
    page_numbers = [3 + index * 3 for index in range(len(pages))]
    offsets: dict[int, int] = {}
    position = 0

    def emit(data: bytes) -> bytes:
        nonlocal position
        position += len(data)
        return data

    def obj(number: int, body: bytes, stream: bytes | None = None) -> bytes:
        offsets[number] = position
        if stream is None:
            return emit(b"%d 0 obj\n%s\nendobj\n" % (number, body))
        return emit(
            b"%d 0 obj\n%s\nstream\n%s\nendstream\nendobj\n" % (number, body, stream)
        )

    yield emit(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
    yield obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = b" ".join(b"%d 0 R" % number for number in page_numbers)
    yield obj(2, b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages)))

    for page, number in zip(pages, page_numbers):
        image = oriented_image(page, white_point)
        scale = 72 / page_resolution(page)
        width = _pdf_number(image.width * scale)
        height = _pdf_number(image.height * scale)
        color_space = b"/DeviceRGB" if image.magic == b"P6" else b"/DeviceGray"
        if image.max_value in (255, 65535):
            pixels, depth = image.pixels, 16 if image.max_value == 65535 else 8
        else:
            pixels, depth = to_display_samples(image)[1], 8
        yield obj(
            number,
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %s %s] "
            b"/Resources << /XObject << /Im0 %d 0 R >> >> /Contents %d 0 R >>"
            % (width, height, number + 2, number + 1),
        )
        content = b"q %s 0 0 %s 0 0 cm /Im0 Do Q" % (width, height)
        yield obj(number + 1, b"<< /Length %d >>" % len(content), content)
        compressed = zlib.compress(pixels, 6)
        yield obj(
            number + 2,
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
            b"/ColorSpace %s /BitsPerComponent %d /Filter /FlateDecode /Length %d >>"
            % (image.width, image.height, color_space, depth, len(compressed)),
            compressed,
        )

    count = 3 + len(pages) * 3
    xref_position = position
    lines = [b"xref\n0 %d\n" % count, b"0000000000 65535 f \n"]
    lines.extend(b"%010d 00000 n \n" % offsets[number] for number in range(1, count))
    yield emit(b"".join(lines))
    yield emit(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (count, xref_position)
    )


def _pdf_number(value: float) -> bytes:
    return (b"%.3f" % value).rstrip(b"0").rstrip(b".")
