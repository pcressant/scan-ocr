from pathlib import Path
import tempfile
import unittest

from scanocr import i18n
from scanocr.i18n import LOCALE_ENVIRONMENT_VARIABLE, resolve_locale_dir


class InternationalizationTests(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.set_interface_language(None)

    def test_english_is_always_available(self) -> None:
        self.assertIn("en", i18n.available_interface_languages())

    def test_missing_catalog_falls_back_to_source_english(self) -> None:
        i18n.set_interface_language("language-with-no-catalog")

        self.assertEqual(i18n._("Scan"), "Scan")
        self.assertEqual(i18n.ngettext("page", "pages", 2), "pages")


class LocaleDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def make(self, *parts: str) -> Path:
        path = self.root.joinpath(*parts)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def test_an_explicit_directory_wins_even_when_it_is_missing(self):
        self.make("checkout", "locale")
        wanted = self.root / "nowhere"
        self.assertEqual(
            resolve_locale_dir(
                {LOCALE_ENVIRONMENT_VARIABLE: str(wanted)},
                self.root / "checkout" / "scanocr",
                (str(self.root / "prefix"),),
            ),
            wanted,
        )

    def test_a_source_checkout_is_preferred_over_the_prefix(self):
        package = self.make("checkout", "scanocr")
        self.make("checkout", "locale")
        self.make("prefix", "share", "locale")
        self.assertEqual(
            resolve_locale_dir({}, package, (str(self.root / "prefix"),)),
            self.root / "checkout" / "locale",
        )

    def test_an_installed_copy_uses_the_interpreter_prefix(self):
        package = self.make("site-packages", "scanocr")
        installed = self.make("prefix", "share", "locale")
        self.assertEqual(
            resolve_locale_dir({}, package, (str(self.root / "prefix"),)), installed
        )

    def test_nothing_found_still_returns_the_checkout_path(self):
        package = self.root / "site-packages" / "scanocr"
        self.assertEqual(
            resolve_locale_dir({}, package, (str(self.root / "missing"),)),
            self.root / "site-packages" / "locale",
        )


class AvailableLanguageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.locales = Path(self.directory.name)

    def catalog(self, language: str) -> None:
        messages = self.locales / language / "LC_MESSAGES"
        messages.mkdir(parents=True)
        (messages / "scanocr.mo").write_bytes(b"")

    def test_an_installed_catalog_is_offered_beside_english(self):
        self.catalog("fr")
        self.assertEqual(i18n.available_interface_languages(self.locales), ("en", "fr"))

    def test_a_language_without_a_catalog_is_ignored(self):
        (self.locales / "de" / "LC_MESSAGES").mkdir(parents=True)
        (self.locales / "stray.mo").write_bytes(b"")
        self.assertEqual(i18n.available_interface_languages(self.locales), ("en",))

    def test_a_missing_directory_still_offers_english(self):
        self.assertEqual(
            i18n.available_interface_languages(self.locales / "absent"), ("en",)
        )


if __name__ == "__main__":
    unittest.main()
