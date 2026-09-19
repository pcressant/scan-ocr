import hashlib
from pathlib import Path
import re
import struct
import tempfile
import unittest
import zlib

from scanocr.export import (
    ExportError,
    document_text,
    oriented_image,
    page_png,
    pdf_chunks,
    printable_pages,
)
from scanocr.model import Page
from scanocr.pnm import PnmImage, encode_png, read_pnm, rotate_image, rotate_pnm


def reference_rotation(image: PnmImage, degrees: int) -> PnmImage:
    """Slow pixel-by-pixel clockwise rotation used as the expected result."""

    size = image.pixel_size
    width, height = image.width, image.height
    pixel = lambda x, y: image.pixels[(y * width + x) * size : (y * width + x + 1) * size]
    if degrees == 0:
        rows = [[pixel(x, y) for x in range(width)] for y in range(height)]
    elif degrees == 90:
        rows = [[pixel(y, height - 1 - x) for x in range(height)] for y in range(width)]
    elif degrees == 180:
        rows = [
            [pixel(width - 1 - x, height - 1 - y) for x in range(width)]
            for y in range(height)
        ]
    else:
        rows = [[pixel(width - 1 - y, x) for x in range(height)] for y in range(width)]
    pixels = b"".join(b"".join(row) for row in rows)
    return PnmImage(
        image.magic, len(rows[0]), len(rows), image.max_value, size, pixels
    )


def decode_png(data: bytes):
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    index = 8
    chunks = []
    while index < len(data):
        (length,) = struct.unpack(">I", data[index : index + 4])
        kind = data[index + 4 : index + 8]
        body = data[index + 8 : index + 8 + length]
        (crc,) = struct.unpack(">I", data[index + 8 + length : index + 12 + length])
        assert crc == zlib.crc32(kind + body) & 0xFFFFFFFF
        chunks.append((kind, body))
        index += 12 + length
    width, height, depth, color_type = struct.unpack(">IIBB", chunks[0][1][:10])
    raw = zlib.decompress(b"".join(body for kind, body in chunks if kind == b"IDAT"))
    channels = 3 if color_type == 2 else 1
    row_size = width * channels * depth // 8
    rows = []
    for y in range(height):
        start = y * (row_size + 1)
        assert raw[start] == 0
        rows.append(raw[start + 1 : start + 1 + row_size])
    return [kind for kind, _body in chunks], (width, height, depth, color_type), b"".join(rows)


class RotationTests(unittest.TestCase):
    def test_fast_rotation_matches_reference_for_all_formats(self):
        images = (
            PnmImage(b"P5", 3, 2, 255, 1, bytes(range(1, 7))),
            PnmImage(b"P6", 2, 3, 255, 3, bytes(range(18))),
            PnmImage(b"P5", 3, 2, 65535, 2, bytes(range(12))),
            PnmImage(b"P6", 3, 2, 65535, 6, bytes(range(36))),
            PnmImage(b"P4", 4, 1, None, 1, bytes((1, 0, 0, 1))),
        )
        for image in images:
            for degrees in (0, 90, 180, 270):
                with self.subTest(magic=image.magic, size=image.pixel_size, degrees=degrees):
                    self.assertEqual(
                        rotate_image(image, degrees), reference_rotation(image, degrees)
                    )

    def test_pbm_reading_and_rotation_file_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pbm"
            source.write_bytes(b"P4\n10 2\n" + bytes((0b10100000, 0b01000000, 0xFF, 0xC0)))
            image = read_pnm(source)
            self.assertEqual(
                image.pixels, bytes((1, 0, 1, 0, 0, 0, 0, 0, 0, 1)) + bytes((1,) * 10)
            )
            destination = Path(directory) / "rotated.pbm"
            rotate_pnm(source, destination, 180)
            self.assertEqual(read_pnm(destination), reference_rotation(image, 180))


class DocumentTextTests(unittest.TestCase):
    def test_pages_are_separated_by_one_form_feed(self):
        pages = [
            Page("a", None, "First page\n\f"),
            Page("b", None, "Second page"),
            Page("c", None, "Third page\n"),
        ]
        self.assertEqual(
            document_text(pages), "First page\n\fSecond page\n\fThird page\n"
        )

    def test_edited_text_and_empty_pages_are_kept_in_order(self):
        pages = [Page("a", None, "OCR"), Page("b", None, ""), Page("c", None, "End")]
        pages[0].text = "Corrected"
        self.assertEqual(document_text(pages), "Corrected\n\f\fEnd\n")


class PngTests(unittest.TestCase):
    def test_png_formats(self):
        cases = (
            (PnmImage(b"P5", 2, 2, 255, 1, bytes((0, 64, 128, 255))), (2, 2, 8, 0), bytes((0, 64, 128, 255))),
            (PnmImage(b"P6", 1, 2, 255, 3, bytes(range(6))), (1, 2, 8, 2), bytes(range(6))),
            (PnmImage(b"P5", 2, 1, 65535, 2, bytes((1, 2, 3, 4))), (2, 1, 16, 0), bytes((1, 2, 3, 4))),
            (PnmImage(b"P4", 3, 1, None, 1, bytes((1, 0, 1))), (3, 1, 8, 0), bytes((0, 255, 0))),
            (PnmImage(b"P5", 2, 1, 15, 1, bytes((0, 15))), (2, 1, 8, 0), bytes((0, 255))),
        )
        for image, header, pixels in cases:
            with self.subTest(magic=image.magic, max_value=image.max_value):
                kinds, decoded_header, decoded = decode_png(encode_png(image))
                self.assertEqual(kinds, [b"IHDR", b"IDAT", b"IEND"])
                self.assertEqual(decoded_header, header)
                self.assertEqual(decoded, pixels)


class PageImageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.original = Path(self.directory.name) / "original.pgm"
        self.original_bytes = b"P5\n2 3\n255\n\x01\x02\x03\x04\x05\x06"
        self.original.write_bytes(self.original_bytes)

    def tearDown(self):
        self.directory.cleanup()

    def page(self, orientation=0, resolution=300):
        return Page(
            "page",
            None,
            "",
            original_image_path=str(self.original),
            orientation=orientation,
            resolution=resolution,
        )

    def test_png_uses_current_orientation_and_keeps_original(self):
        _kinds, header, pixels = decode_png(page_png(self.page(orientation=90)))
        self.assertEqual(header[:2], (3, 2))
        self.assertEqual(pixels, bytes((5, 3, 1, 6, 4, 2)))
        _kinds, header, pixels = decode_png(page_png(self.page(orientation=180)))
        self.assertEqual(header[:2], (2, 3))
        self.assertEqual(pixels, bytes((6, 5, 4, 3, 2, 1)))
        self.assertEqual(self.original.read_bytes(), self.original_bytes)

    def test_page_without_image_is_rejected(self):
        with self.assertRaises(ExportError):
            oriented_image(Page("page", None, "text"))
        self.assertEqual(printable_pages([Page("page", None, "text")]), ())
        with self.assertRaises(ExportError):
            b"".join(pdf_chunks([Page("page", None, "text")]))

    def test_pdf_structure_size_and_pixels(self):
        pages = [self.page(orientation=90, resolution=72), self.page(resolution=150)]
        pages.insert(1, Page("text-only", None, "no image"))
        pdf = b"".join(pdf_chunks(pages))

        self.assertTrue(pdf.startswith(b"%PDF-1.5\n"))
        self.assertTrue(pdf.endswith(b"%%EOF\n"))
        self.assertIn(b"/Count 2", pdf)
        self.assertEqual(
            re.findall(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf),
            [(b"3", b"2"), (b"0.96", b"1.44")],
        )

        start_xref = int(re.search(rb"startxref\n(\d+)\n", pdf).group(1))
        self.assertTrue(pdf[start_xref:].startswith(b"xref\n0 9\n"))
        entries = re.findall(rb"(\d{10}) 00000 n ", pdf[start_xref:])
        self.assertEqual(len(entries), 8)
        for number, offset in enumerate(entries, start=1):
            self.assertTrue(pdf[int(offset) :].startswith(b"%d 0 obj" % number))

        streams = re.findall(rb"/FlateDecode /Length (\d+) >>\nstream\n", pdf)
        first = pdf.index(b"/FlateDecode /Length %s >>\nstream\n" % streams[0])
        start = pdf.index(b"stream\n", first) + len(b"stream\n")
        data = pdf[start : start + int(streams[0])]
        self.assertEqual(zlib.decompress(data), bytes((5, 3, 1, 6, 4, 2)))
        self.assertIn(b"/Width 3 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8", pdf)

    def test_identity_card_keeps_physical_size(self):
        card = Path(self.directory.name) / "card.pgm"
        card.write_bytes(b"P5\n1011 638\n255\n" + bytes(1011 * 638))
        page = Page("card", None, "", original_image_path=str(card), resolution=300)
        pdf = b"".join(pdf_chunks([page]))
        width, height = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf).groups()
        self.assertAlmostEqual(float(width) / 72 * 25.4, 85.6, delta=0.1)
        self.assertAlmostEqual(float(height) / 72 * 25.4, 54.0, delta=0.1)


class BackgroundWhiteningTests(unittest.TestCase):
    """Whitening reaches every exported image and never touches the original."""

    PAPER = 232
    STRONG = 0.82

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.original = Path(self.directory.name) / "original.pgm"
        # A dark stroke, a mid grey, and two shades of slightly grey paper.
        self.original.write_bytes(b"P5\n4 1\n255\n" + bytes((10, 100, 226, self.PAPER)))

    def page(self, orientation=0, path=None):
        return Page(
            "page",
            None,
            "",
            original_image_path=str(path or self.original),
            orientation=orientation,
            resolution=300,
        )

    def digest(self, path=None) -> str:
        return hashlib.sha256((path or self.original).read_bytes()).hexdigest()

    def test_the_default_output_is_unchanged_byte_for_byte(self):
        deep = Path(self.directory.name) / "deep.pgm"
        deep.write_bytes(b"P5\n2 1\n65535\n\x12\x34\xab\xcd")
        colour = Path(self.directory.name) / "colour.ppm"
        colour.write_bytes(b"P6\n2 1\n255\n\x01\x02\x03\x04\x05\x06")
        for source in (self.original, deep, colour):
            with self.subTest(source=source.name):
                page = self.page(path=source)
                self.assertEqual(page_png(page), page_png(page, 1.0))
                self.assertEqual(
                    b"".join(pdf_chunks([page])), b"".join(pdf_chunks([page], 1.0))
                )

    def test_the_paper_is_whitened_in_an_exported_png(self):
        _kinds, header, pixels = decode_png(page_png(self.page(), self.STRONG))
        self.assertEqual(header, (4, 1, 8, 0))
        self.assertEqual(pixels, bytes((12, 122, 255, 255)))

    def test_whitening_composes_with_the_page_orientation(self):
        _kinds, header, pixels = decode_png(
            page_png(self.page(orientation=180), self.STRONG)
        )
        self.assertEqual(header[:2], (4, 1))
        self.assertEqual(pixels, bytes((255, 255, 122, 12)))

    def test_the_paper_is_whitened_in_an_exported_pdf(self):
        pdf = b"".join(pdf_chunks([self.page()], self.STRONG))
        # The image XObject is the only Flate stream; the content stream is raw.
        image = re.search(rb"/FlateDecode /Length (\d+) >>\nstream\n", pdf)
        data = pdf[image.end() : image.end() + int(image.group(1))]
        self.assertEqual(zlib.decompress(data), bytes((12, 122, 255, 255)))
        self.assertIn(b"/BitsPerComponent 8", pdf)

    def test_a_deep_scan_is_exported_at_eight_bits_once_whitened(self):
        deep = Path(self.directory.name) / "deep.pgm"
        deep.write_bytes(b"P5\n2 1\n65535\n\x20\x00\xf0\x00")
        page = self.page(path=deep)
        # Sixteen bits are preserved while whitening is off, and only then.
        self.assertEqual(decode_png(page_png(page))[1][2], 16)
        self.assertIn(b"/BitsPerComponent 16", b"".join(pdf_chunks([page])))
        self.assertEqual(decode_png(page_png(page, self.STRONG))[1][2], 8)
        self.assertIn(b"/BitsPerComponent 8", b"".join(pdf_chunks([page], self.STRONG)))

    def test_a_bilevel_scan_is_left_alone(self):
        bilevel = Path(self.directory.name) / "bilevel.pbm"
        bilevel.write_bytes(b"P4\n8 1\n\xa5")
        page = self.page(path=bilevel)
        self.assertEqual(page_png(page, self.STRONG), page_png(page))

    def test_rendering_never_writes_to_the_acquired_original(self):
        before = self.digest()
        page_png(self.page(orientation=90), self.STRONG)
        b"".join(pdf_chunks([self.page()], self.STRONG))
        oriented_image(self.page(), self.STRONG)
        self.assertEqual(self.digest(), before)


if __name__ == "__main__":
    unittest.main()
