from pathlib import Path
import tempfile
import unittest

from scanocr.user_guide import (
    DOC_ENVIRONMENT_VARIABLE,
    DOC_DIR,
    guide_language,
    resolve_doc_dir,
    user_guide_path,
)


class UserGuideTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.docs = Path(self.directory.name)

    def tearDown(self):
        self.directory.cleanup()

    def touch(self, name):
        (self.docs / name).write_text("guide")

    def test_guide_language_follows_interface_language(self):
        for language, expected in (
            ("fr", "fr"), ("fr_FR", "fr"), ("fr-CA", "fr"), ("en", "en"),
            ("de", "en"), ("", "en"),
        ):
            with self.subTest(language=language):
                self.assertEqual(guide_language(language), expected)

    def test_html_guide_in_interface_language_is_preferred(self):
        for name in ("user-guide.en.html", "user-guide.fr.html", "user-guide.fr.md"):
            self.touch(name)
        self.assertEqual(user_guide_path("fr", self.docs).name, "user-guide.fr.html")
        self.assertEqual(user_guide_path("en", self.docs).name, "user-guide.en.html")
        self.assertEqual(user_guide_path("it", self.docs).name, "user-guide.en.html")

    def test_fallbacks(self):
        self.touch("user-guide.en.html")
        self.assertEqual(user_guide_path("fr", self.docs).name, "user-guide.en.html")
        (self.docs / "user-guide.en.html").unlink()
        self.touch("user-guide.fr.md")
        self.assertEqual(user_guide_path("fr", self.docs).name, "user-guide.fr.md")
        (self.docs / "user-guide.fr.md").unlink()
        self.assertIsNone(user_guide_path("fr", self.docs))

    def test_repository_guides_exist(self):
        repository_docs = Path(__file__).resolve().parent.parent / "docs"
        for language in ("en", "fr"):
            self.assertTrue((repository_docs / f"user-guide.{language}.md").is_file())
        self.assertTrue(DOC_DIR.is_dir())


class DocDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def make(self, *parts: str) -> Path:
        path = self.root.joinpath(*parts)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def test_an_explicit_directory_wins_even_when_it_is_missing(self):
        self.make("package", "..", "docs")
        wanted = self.root / "nowhere"
        self.assertEqual(
            resolve_doc_dir(
                {DOC_ENVIRONMENT_VARIABLE: str(wanted)},
                self.root / "package" / "scanocr",
                (str(self.root / "prefix"),),
            ),
            wanted,
        )

    def test_a_source_checkout_is_preferred_over_the_prefix(self):
        package = self.make("checkout", "scanocr")
        self.make("checkout", "docs")
        self.make("prefix", "share", "doc", "scanocr")
        self.assertEqual(
            resolve_doc_dir({}, package, (str(self.root / "prefix"),)),
            self.root / "checkout" / "docs",
        )

    def test_an_installed_copy_uses_the_interpreter_prefix(self):
        package = self.make("site-packages", "scanocr")
        installed = self.make("prefix", "share", "doc", "scanocr")
        self.assertEqual(resolve_doc_dir({}, package, (str(self.root / "prefix"),)), installed)

    def test_the_first_existing_prefix_wins(self):
        package = self.make("site-packages", "scanocr")
        second = self.make("base", "share", "doc", "scanocr")
        self.assertEqual(
            resolve_doc_dir(
                {}, package, (str(self.root / "missing"), str(self.root / "base"))
            ),
            second,
        )

    def test_nothing_found_still_returns_the_checkout_path(self):
        package = self.root / "site-packages" / "scanocr"
        self.assertEqual(
            resolve_doc_dir({}, package, (str(self.root / "missing"),)),
            self.root / "site-packages" / "docs",
        )


if __name__ == "__main__":
    unittest.main()
