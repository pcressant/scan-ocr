from pathlib import Path
import subprocess
import tempfile
import unittest

from scanocr.dependencies import check_runtime_dependencies
from scanocr.pipeline import (
    PDF_IMPORT_RESOLUTION,
    PipelineError,
    ScanCancelled,
    ScanOptions,
    ScanPipeline,
    parse_pdf_page_count,
)

PGM_FIXTURE = b"P5\n2 2\n255\n\x01\x02\x03\x04"


class PdfImportPipelineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.commands = []
        self.pdfinfo_output = "Title: scan\nPages:          3\nEncrypted: no\n"
        self.fail_render = False
        self.cancel_on = None
        self.pipeline = ScanPipeline(
            discover=lambda: (),
            acquire=lambda *_args: None,
            run=self.run_command,
            work_directory=self.directory.name,
        )
        # Scanner settings must not change how PDF pages are rendered.
        self.options = ScanOptions("", 1200, "Color", "fra", True, True)

    def tearDown(self):
        self.directory.cleanup()

    def run_command(self, args, _timeout):
        self.commands.append(args)
        if self.cancel_on is not None and args[0] == self.cancel_on:
            self.pipeline.cancel()
            return subprocess.CompletedProcess(args, -15, "", "terminated")
        if args[0] == "pdfinfo":
            return subprocess.CompletedProcess(args, 0, self.pdfinfo_output, "")
        if args[0] == "pdftoppm":
            if self.fail_render:
                return subprocess.CompletedProcess(args, 1, "", "Incorrect password")
            Path(args[-1] + ".pgm").write_bytes(PGM_FIXTURE)
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "unpaper":
            Path(args[-1]).write_bytes(Path(args[-2]).read_bytes())
            return subprocess.CompletedProcess(args, 0, "", "")
        if "--psm" in args:
            return subprocess.CompletedProcess(args, 0, "Rotate: 0\nOrientation confidence: 9\n", "")
        return subprocess.CompletedProcess(args, 0, "PDF text\n", "")

    def files(self):
        return sorted(path.name for path in Path(self.directory.name).iterdir())

    def test_page_count(self):
        self.assertEqual(self.pipeline.pdf_page_count("/documents/letter.pdf"), 3)
        self.assertEqual(self.commands, [["pdfinfo", "/documents/letter.pdf"]])

    def test_page_count_failures(self):
        self.pdfinfo_output = "Title: empty\n"
        with self.assertRaises(PipelineError) as raised:
            self.pipeline.pdf_page_count("empty.pdf")
        self.assertEqual(raised.exception.stage, "import")

    def test_page_is_rendered_in_gray_at_300_dpi_and_recognized(self):
        page = self.pipeline.import_pdf_page("/documents/letter.pdf", 2, self.options)

        render = self.commands[0]
        self.assertEqual(render[0], "pdftoppm")
        self.assertEqual(render[1:9], ["-r", "300", "-gray", "-f", "2", "-l", "2", "-singlefile"])
        self.assertEqual(render[9], "/documents/letter.pdf")
        self.assertEqual(page.text, "PDF text\n")
        self.assertEqual(page.resolution, PDF_IMPORT_RESOLUTION)
        self.assertEqual(Path(page.original_image_path).read_bytes(), PGM_FIXTURE)
        ocr = self.commands[-1]
        self.assertEqual(ocr[ocr.index("--dpi") + 1], "300")
        self.assertEqual(ocr[ocr.index("-l") + 1], "fra")
        self.assertNotIn(f"{page.id}-render.pgm", self.files())

    def test_render_failure_is_an_import_error_without_files(self):
        self.fail_render = True
        with self.assertRaises(PipelineError) as raised:
            self.pipeline.import_pdf_page("locked.pdf", 1, self.options)
        self.assertEqual(raised.exception.stage, "import")
        self.assertEqual(raised.exception.detail, "Incorrect password")
        self.assertEqual(self.files(), [])

    def test_cancellation_during_render_or_ocr_removes_files(self):
        for command in ("pdftoppm", "tesseract"):
            with self.subTest(command=command):
                self.pipeline.reset_cancellation()
                self.cancel_on = command
                with self.assertRaises(ScanCancelled):
                    self.pipeline.import_pdf_page("letter.pdf", 1, self.options)
                self.assertEqual(self.files(), [])

    def test_discard_page_files(self):
        page = self.pipeline.import_pdf_page("letter.pdf", 1, self.options)
        self.assertTrue(self.files())
        self.pipeline.discard_page_files(page.id)
        self.assertEqual(self.files(), [])

    def test_parse_pdf_page_count(self):
        self.assertEqual(parse_pdf_page_count("Pages: 12\n"), 12)
        self.assertEqual(parse_pdf_page_count("Pages: many\n"), 0)
        self.assertEqual(parse_pdf_page_count(""), 0)


class PdfImportDependencyTests(unittest.TestCase):
    def check(self, missing=()):
        def which(command):
            return None if command in missing else f"/usr/bin/{command}"

        def run(args, **_kwargs):
            if "--list-langs" in args:
                return subprocess.CompletedProcess(args, 0, "eng\n", "")
            return subprocess.CompletedProcess(args, 0, "version", "")

        return check_runtime_dependencies(which=which, run=run)

    def test_pdf_import_is_optional(self):
        self.assertTrue(self.check().pdf_import_available)
        for command in ("pdfinfo", "pdftoppm"):
            with self.subTest(command=command):
                result = self.check(missing=(command,))
                self.assertFalse(result.pdf_import_available)
                self.assertTrue(result.ready)


if __name__ == "__main__":
    unittest.main()
