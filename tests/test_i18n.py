import unittest

from scanocr import i18n


class InternationalizationTests(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.set_interface_language(None)

    def test_english_is_always_available(self) -> None:
        self.assertIn("en", i18n.available_interface_languages())

    def test_missing_catalog_falls_back_to_source_english(self) -> None:
        i18n.set_interface_language("language-with-no-catalog")

        self.assertEqual(i18n._("Scan"), "Scan")
        self.assertEqual(i18n.ngettext("page", "pages", 2), "pages")


if __name__ == "__main__":
    unittest.main()
