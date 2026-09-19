"""Direct coverage of the PNM reader, writer, and sample conversions."""

from pathlib import Path
import struct
import tempfile
import unittest

from scanocr.pnm import (
    PnmError,
    PnmImage,
    encode_png,
    read_pnm,
    rotate_image,
    rotate_pnm,
    to_display_samples,
    whitened,
    write_pnm,
)


class HeaderParsingTests(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.directory = Path(self._directory.name)

    def tearDown(self):
        self._directory.cleanup()

    def write(self, data: bytes) -> str:
        path = self.directory / "image.pnm"
        path.write_bytes(data)
        return str(path)

    def test_comments_and_spread_out_header_fields_are_accepted(self):
        source = self.write(
            b"P5\n# scanned by a test\n2\t2\n# another remark\n255\n\x01\x02\x03\x04"
        )
        image = read_pnm(source)
        self.assertEqual((image.magic, image.width, image.height), (b"P5", 2, 2))
        self.assertEqual((image.max_value, image.pixel_size), (255, 1))
        self.assertEqual(image.pixels, b"\x01\x02\x03\x04")

    def test_binary_formats_report_their_pixel_size(self):
        cases = (
            (b"P4\n8 1\n\xa5", b"P4", None, 1),
            (b"P5\n2 1\n255\n\x01\x02", b"P5", 255, 1),
            (b"P5\n2 1\n65535\n\x00\x01\x00\x02", b"P5", 65535, 2),
            (b"P6\n1 1\n255\n\x01\x02\x03", b"P6", 255, 3),
            (b"P6\n1 1\n65535\n" + bytes(6), b"P6", 65535, 6),
        )
        for data, magic, max_value, pixel_size in cases:
            with self.subTest(magic=magic, max_value=max_value):
                image = read_pnm(self.write(data))
                self.assertEqual(image.magic, magic)
                self.assertEqual(image.max_value, max_value)
                self.assertEqual(image.pixel_size, pixel_size)

    def test_pbm_rows_are_expanded_to_one_sample_per_pixel(self):
        # 0xA5 is 1010 0101; the row is five pixels wide, so three bits are padding.
        image = read_pnm(self.write(b"P4\n5 1\n\xa5"))
        self.assertEqual(image.pixels, bytes((1, 0, 1, 0, 0)))

    def test_unsupported_and_malformed_images_are_rejected(self):
        cases = {
            "ascii format": b"P2\n2 2\n255\n1 2 3 4\n",
            "not a pnm": b"GIF89a",
            "zero width": b"P5\n0 2\n255\n",
            "negative height": b"P5\n2 -2\n255\n\x01\x02",
            "short payload": b"P5\n2 2\n255\n\x01\x02",
            "long payload": b"P5\n2 2\n255\n" + bytes(5),
            "short pbm payload": b"P4\n8 2\n\xff",
            "missing pixel data": b"P5\n2 2\n255",
            "truncated header": b"P5\n2 ",
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(PnmError):
                    read_pnm(self.write(data))


class WriteTests(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.directory = Path(self._directory.name)

    def tearDown(self):
        self._directory.cleanup()

    def test_every_format_survives_a_write_and_read_round_trip(self):
        images = (
            PnmImage(b"P4", 5, 2, None, 1, bytes((1, 0, 1, 0, 0, 0, 1, 1, 0, 1))),
            PnmImage(b"P5", 3, 2, 255, 1, bytes(range(1, 7))),
            PnmImage(b"P5", 3, 2, 65535, 2, bytes(range(12))),
            PnmImage(b"P6", 2, 3, 255, 3, bytes(range(18))),
        )
        for image in images:
            with self.subTest(magic=image.magic, pixel_size=image.pixel_size):
                path = self.directory / "written.pnm"
                write_pnm(image, path)
                self.assertEqual(read_pnm(path), image)

    def test_pbm_padding_bits_are_written_as_zero(self):
        path = self.directory / "written.pbm"
        write_pnm(PnmImage(b"P4", 5, 1, None, 1, bytes((1, 0, 1, 0, 0))), path)
        self.assertEqual(path.read_bytes(), b"P4\n5 1\n\xa0")

    def test_unrotated_file_copy_is_byte_for_byte(self):
        source = self.directory / "source.pnm"
        # A header the writer would normalize, to prove the bytes are copied.
        source.write_bytes(b"P5\n# remark\n2  2\n255\n\x01\x02\x03\x04")
        destination = self.directory / "destination.pnm"
        rotate_pnm(source, destination, 0)
        self.assertEqual(destination.read_bytes(), source.read_bytes())

    def test_unsupported_angles_are_rejected(self):
        image = PnmImage(b"P5", 2, 2, 255, 1, bytes(4))
        for degrees in (-90, 45, 360, 1):
            with self.subTest(degrees=degrees):
                with self.assertRaises(ValueError):
                    rotate_image(image, degrees)
                with self.assertRaises(ValueError):
                    rotate_pnm(self.directory / "a.pnm", self.directory / "b.pnm", degrees)

    def test_four_quarter_turns_return_the_original(self):
        image = PnmImage(b"P6", 3, 2, 255, 3, bytes(range(18)))
        rotated = image
        for _step in range(4):
            rotated = rotate_image(rotated, 90)
        self.assertEqual(rotated, image)


class DisplaySampleTests(unittest.TestCase):
    def test_pbm_black_becomes_zero_and_white_becomes_full(self):
        channels, samples = to_display_samples(
            PnmImage(b"P4", 4, 1, None, 1, bytes((0, 1, 1, 0)))
        )
        self.assertEqual(channels, 1)
        self.assertEqual(samples, bytes((255, 0, 0, 255)))

    def test_eight_bit_samples_are_returned_unchanged(self):
        image = PnmImage(b"P6", 2, 1, 255, 3, bytes(range(6)))
        self.assertEqual(to_display_samples(image), (3, image.pixels))

    def test_sixteen_bit_samples_keep_their_high_byte(self):
        image = PnmImage(b"P5", 2, 1, 65535, 2, bytes((0x12, 0x34, 0xAB, 0xCD)))
        self.assertEqual(to_display_samples(image), (1, bytes((0x12, 0xAB))))

    def test_unusual_maximum_values_are_scaled_to_a_full_byte(self):
        narrow = PnmImage(b"P5", 3, 1, 15, 1, bytes((0, 8, 15)))
        self.assertEqual(to_display_samples(narrow), (1, bytes((0, 136, 255))))
        wide = PnmImage(b"P5", 2, 1, 1023, 2, bytes((0x00, 0x00, 0x03, 0xFF)))
        self.assertEqual(to_display_samples(wide), (1, bytes((0, 255))))

    def test_narrow_maximum_values_are_encoded_as_eight_bit_png(self):
        image = PnmImage(b"P5", 3, 1, 15, 1, bytes((0, 8, 15)))
        # The IHDR payload starts after the signature, the length, and the chunk type.
        width, height, depth, color_type = struct.unpack(">IIBB", encode_png(image)[16:26])
        self.assertEqual((width, height, depth, color_type), (3, 1, 8, 0))


class WhiteningTests(unittest.TestCase):
    GRAY = PnmImage(b"P5", 4, 1, 255, 1, bytes((0, 100, 209, 232)))

    def test_a_full_white_point_returns_the_very_same_image(self):
        images = (
            self.GRAY,
            PnmImage(b"P6", 2, 1, 255, 3, bytes(range(6))),
            PnmImage(b"P5", 2, 1, 65535, 2, bytes((0x12, 0x34, 0xAB, 0xCD))),
        )
        for image in images:
            with self.subTest(magic=image.magic, max_value=image.max_value):
                self.assertIs(whitened(image, 1.0), image)
                self.assertIs(whitened(image, 1.5), image)

    def test_a_bilevel_image_is_never_touched(self):
        # Its samples carry PBM polarity, which the display table would invert.
        bilevel = PnmImage(b"P4", 4, 1, None, 1, bytes((1, 0, 0, 1)))
        self.assertIs(whitened(bilevel, 0.82), bilevel)

    def test_the_paper_saturates_while_the_text_stays_dark(self):
        result = whitened(self.GRAY, 0.82)
        self.assertEqual(result.pixels, bytes((0, 122, 255, 255)))
        self.assertEqual(result.magic, b"P5")
        self.assertEqual((result.width, result.height), (4, 1))
        self.assertEqual((result.max_value, result.pixel_size), (255, 1))

    def test_the_transform_is_monotonic_and_anchored_at_black(self):
        for white_point in (0.9, 0.82, 0.5):
            with self.subTest(white_point=white_point):
                ramp = PnmImage(b"P5", 256, 1, 255, 1, bytes(range(256)))
                samples = whitened(ramp, white_point).pixels
                threshold = round(255 * white_point)
                self.assertEqual(samples[0], 0)
                self.assertEqual(samples[threshold], 255)
                self.assertEqual(samples[255], 255)
                self.assertTrue(all(b >= a for a, b in zip(samples, samples[1:])))

    def test_every_colour_channel_is_stretched(self):
        colour = PnmImage(b"P6", 2, 1, 255, 3, bytes((0, 209, 232, 255, 100, 50)))
        result = whitened(colour, 0.82)
        self.assertEqual(result.magic, b"P6")
        self.assertEqual(result.pixel_size, 3)
        self.assertEqual(result.pixels, bytes((0, 255, 255, 255, 122, 61)))

    def test_deep_samples_come_back_at_eight_bits(self):
        deep = PnmImage(b"P5", 2, 1, 65535, 2, bytes((0x20, 0x00, 0xF0, 0x00)))
        result = whitened(deep, 0.82)
        self.assertEqual((result.max_value, result.pixel_size), (255, 1))
        self.assertEqual(result.pixels, bytes((0x27, 255)))

    def test_an_unusual_maximum_is_normalized_first(self):
        narrow = PnmImage(b"P5", 3, 1, 15, 1, bytes((0, 8, 15)))
        result = whitened(narrow, 0.82)
        self.assertEqual(result.max_value, 255)
        self.assertEqual(result.pixels, bytes((0, 165, 255)))

    def test_the_result_stays_encodable_as_an_eight_bit_png(self):
        header = encode_png(whitened(self.GRAY, 0.82))[16:26]
        width, height, depth, color_type = struct.unpack(">IIBB", header)
        self.assertEqual((width, height, depth, color_type), (4, 1, 8, 0))


if __name__ == "__main__":
    unittest.main()
