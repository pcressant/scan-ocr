"""The validated new-page sequence: caret placement, focus, and PageReady."""

import contextlib
import io
import unittest

from scanocr.pipeline import PipelineError, ScanCancelled
from tests.gtk_harness import GtkTestCase, drain, resolved, scan_options, wait_for


class NewPageTests(GtkTestCase):
    def setUp(self):
        super().setUp()
        self.present()
        self.assume_editor_focus()

    def shorten_retries(self, attempts: int = 3) -> None:
        """Keep a deliberately failing emission from waiting a whole second."""

        from scanocr import app

        original = app._NEW_PAGE_READY_ATTEMPTS
        app._NEW_PAGE_READY_ATTEMPTS = attempts
        self.addCleanup(setattr, app, "_NEW_PAGE_READY_ATTEMPTS", original)

    def test_a_first_page_is_announced_at_offset_zero(self):
        page = self.add_pages(1)[0]
        self.assertTrue(wait_for(lambda: self.page_ready.events))
        self.assertEqual(self.page_ready.events, [(page.id, 0)])
        self.assertEqual(page.caret_offset, 0)
        self.assertEqual(self.window._page_start_offset(page.id), 0)

    def test_a_later_page_starts_on_its_heading_not_on_the_separator(self):
        pages = self.add_pages(2)
        spans = self.window._page_spans()
        start = self.window._page_start_offset(pages[1].id)
        # The newline ending page one belongs to page one's last line.
        self.assertEqual(start, spans[1].heading_start + 1)
        text = self.window.text_view.get_buffer().get_property("text")
        self.assertTrue(text[start:].startswith("Page 2"))

    def test_a_later_page_is_announced_at_its_own_start(self):
        self.scan_page()
        second = self.scan_page()
        self.assertEqual(len(self.page_ready.events), 2)
        page_id, offset = self.page_ready.events[1]
        self.assertEqual(page_id, second.id)
        self.assertEqual(offset, self.window._page_start_offset(second.id))
        self.assertGreater(offset, 0)

    def test_pages_appended_back_to_back_announce_only_the_last(self):
        pages = self.add_pages(3)
        self.assertTrue(wait_for(lambda: self.page_ready.events))
        self.assertEqual(
            self.page_ready.events,
            [(pages[2].id, self.window._page_start_offset(pages[2].id))],
        )

    def test_an_unfocused_editor_is_never_announced(self):
        self.shorten_retries()
        self.window._editor_has_focus = lambda: False  # noqa: overrides assume_editor_focus
        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            page = self.add_pages(1)[0]
            self.assertFalse(wait_for(lambda: self.page_ready.events, 1.0))
        self.assertEqual(self.page_ready.events, [])
        self.assertIn(page.id, report.getvalue())

    def test_the_page_is_announced_once_focus_becomes_stable(self):
        readings = []

        def focus_settles():
            readings.append(len(readings))
            return len(readings) > 2

        self.window._editor_has_focus = focus_settles
        page = self.add_pages(1)[0]
        self.assertTrue(wait_for(lambda: self.page_ready.events))
        self.assertEqual(self.page_ready.events, [(page.id, 0)])

    def test_a_page_deselected_before_the_check_is_not_announced(self):
        first = self.scan_page()
        second = self.scan_page()
        self.page_ready.events.clear()

        self.window.document.select(first.id)
        self.window._reset_new_page_caret(first.id, 3)
        self.window.document.select(second.id)
        self.assertFalse(wait_for(lambda: self.page_ready.events, 0.5))

    def test_a_page_removed_before_the_check_is_not_announced(self):
        page = self.scan_page()
        self.page_ready.events.clear()

        self.window._reset_new_page_caret(page.id, 3)
        self.window.document.remove_selected()
        self.window._rebuild_text()
        self.assertFalse(wait_for(lambda: self.page_ready.events, 0.5))

    def test_a_failed_scan_adds_no_page_and_announces_nothing(self):
        self.window._on_scan_finished(
            resolved(PipelineError("ocr", "Tesseract OCR failed")), scan_options()
        )
        drain()
        self.assertEqual(self.window.document.pages, [])
        self.assertFalse(wait_for(lambda: self.page_ready.events, 0.3))

    def test_a_cancelled_scan_adds_no_page(self):
        self.window._on_scan_finished(resolved(ScanCancelled()), scan_options())
        drain()
        self.assertEqual(self.window.document.pages, [])


class ImportTests(GtkTestCase):
    def setUp(self):
        super().setUp()
        self.present()
        self.assume_editor_focus()

    def import_pages(self, count: int, orientations=(), auto_orientation: bool = True):
        pages = [
            self.pipeline.page(
                f"Imported body {index + 1}.\n",
                orientation=orientations[index] if orientations else 0,
            )
            for index in range(count)
        ]
        self.window._on_import_finished(
            resolved(pages), "/tmp/report.pdf", auto_orientation
        )
        drain()
        return pages

    def test_the_first_imported_page_is_selected_and_announced(self):
        self.scan_page()
        self.page_ready.events.clear()

        imported = self.import_pages(3)
        self.assertEqual(len(self.window.document.pages), 4)
        self.assertEqual(self.window.document.selected_page_id, imported[0].id)
        self.assertTrue(wait_for(lambda: self.page_ready.events))
        self.assertEqual(
            self.page_ready.events,
            [(imported[0].id, self.window._page_start_offset(imported[0].id))],
        )

    def test_the_import_report_is_attached_to_the_first_imported_heading(self):
        imported = self.import_pages(2, orientations=(90, 0))
        self.assertEqual(list(self.window._heading_notes), [imported[0].id])
        text = self.window.text_view.get_buffer().get_property("text")
        self.assertIn("report.pdf", text)
        self.assertIn("1 (90 degrees)", text)

    def test_the_report_names_every_turned_page(self):
        pages = [self.pipeline.page(orientation=degrees) for degrees in (90, 0, 270)]
        self.assertEqual(
            self.window._import_report("book.pdf", pages, True),
            "Import of book.pdf: PDF pages turned upright: 1 (90 degrees), 3 (270 degrees)",
        )

    def test_the_report_states_when_nothing_was_turned(self):
        pages = [self.pipeline.page(orientation=0) for _index in range(2)]
        self.assertEqual(
            self.window._import_report("book.pdf", pages, True),
            "Import of book.pdf: no page needed turning",
        )

    def test_the_report_states_when_orientation_is_off(self):
        pages = [self.pipeline.page(orientation=90)]
        self.assertEqual(
            self.window._import_report("book.pdf", pages, False),
            "Import of book.pdf: automatic orientation is off",
        )

    def test_a_failed_import_keeps_the_document_unchanged(self):
        self.add_pages(1)
        self.window._on_import_finished(
            resolved(PipelineError("import", "pdftoppm failed")), "/tmp/a.pdf", True
        )
        drain()
        self.assertEqual(len(self.window.document.pages), 1)
        self.assertEqual(self.window._heading_notes, {})


class RealFocusTests(GtkTestCase):
    """The same sequence with no stub at all, when the display allows it."""

    def test_a_scanned_page_is_announced_with_real_keyboard_focus(self):
        self.present()
        page = self.add_pages(1)[0]
        if not wait_for(self.window.text_view.has_focus, 3.0):
            self.skipTest("the virtual display grants no keyboard focus")
        self.assertTrue(wait_for(lambda: self.page_ready.events, 3.0))
        self.assertEqual(self.page_ready.events, [(page.id, 0)])

        second = self.pipeline.page("Second body.\n")
        self.window._on_scan_finished(resolved(second), scan_options())
        self.assertTrue(wait_for(lambda: len(self.page_ready.events) == 2, 3.0))
        self.assertEqual(
            self.page_ready.events[1],
            (second.id, self.window._page_start_offset(second.id)),
        )
        self.assertGreater(self.page_ready.events[1][1], 0)


if __name__ == "__main__":
    unittest.main()
