from pathlib import Path
import tempfile
import unittest

from scanocr.user_guide import DOC_DIR, guide_language, user_guide_path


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


if __name__ == "__main__":
    unittest.main()
