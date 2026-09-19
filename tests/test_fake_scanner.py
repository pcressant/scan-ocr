"""The development fixture must stay varied, stable, and free of page breaks."""

import unittest

from scanocr.fake_scanner import FakeScanner


class FakeScannerTests(unittest.TestCase):
    def test_successive_scans_return_distinct_pages(self):
        scanner = FakeScanner()
        pages = [scanner.scan() for _index in range(5)]
        self.assertEqual(len({page.text for page in pages}), 5)
        self.assertEqual([page.id for page in pages], [f"fake-page-{n}" for n in range(1, 6)])
        self.assertEqual(
            [page.image_fixture for page in pages],
            [f"fixture-{n}" for n in range(1, 6)],
        )

    def test_the_sixth_scan_reuses_the_first_text_with_a_new_identity(self):
        scanner = FakeScanner()
        first = scanner.scan()
        for _index in range(4):
            scanner.scan()
        sixth = scanner.scan()
        self.assertEqual(sixth.text, first.text)
        self.assertEqual(sixth.image_fixture, first.image_fixture)
        self.assertEqual(sixth.id, "fake-page-6")

    def test_two_scanners_number_their_pages_independently(self):
        self.assertEqual(FakeScanner().scan().id, FakeScanner().scan().id)

    def test_fixtures_have_no_image_and_a_default_orientation(self):
        page = FakeScanner().scan()
        self.assertIsNone(page.original_image_path)
        self.assertEqual(page.orientation, 0)
        self.assertEqual(page.caret_offset, 0)

    def test_every_fixture_is_long_enough_to_exercise_continuous_reading(self):
        scanner = FakeScanner()
        for index in range(5):
            with self.subTest(fixture=index + 1):
                text = scanner.scan().text
                self.assertGreaterEqual(len(text.split("\n\n")), 2)
                # Tesseract's page break must not appear in a fixture: the layout
                # strips it from real pages, and a fixture should need no stripping.
                self.assertNotIn("\f", text)
                self.assertEqual(text, text.strip())


if __name__ == "__main__":
    unittest.main()
