"""Heading protection, write-back, and caret/list synchronization."""

import unittest

from scanocr.text_layout import body_text
from tests.gtk_harness import GtkTestCase, drain


class HeadingProtectionTests(GtkTestCase):
    def setUp(self):
        super().setUp()
        self.pages = self.add_pages(3)
        self.buffer = self.window.text_view.get_buffer()
        self.spans = self.window._page_spans()

    def text(self) -> str:
        return self.buffer.get_property("text")

    def insert_at(self, offset: int, value: str = "x") -> None:
        self.buffer.insert(self.buffer.get_iter_at_offset(offset), value)

    def delete_between(self, start: int, end: int) -> None:
        self.buffer.delete(
            self.buffer.get_iter_at_offset(start), self.buffer.get_iter_at_offset(end)
        )

    def test_typing_inside_a_heading_is_refused(self):
        before = self.text()
        for index, span in enumerate(self.spans):
            with self.subTest(page=index + 1):
                self.insert_at(span.heading_start + 1)
                self.assertEqual(self.text(), before)

    def test_typing_at_the_first_body_character_is_allowed(self):
        span = self.spans[1]
        self.insert_at(span.body_start, "ok")
        self.assertTrue(self.text()[span.body_start:].startswith("ok"))
        self.assertEqual(self.window.document.pages[1].text[:2], "ok")

    def test_deleting_across_a_heading_is_refused(self):
        before = self.text()
        self.delete_between(self.spans[0].body_end - 1, self.spans[1].body_start + 1)
        self.assertEqual(self.text(), before)

    def test_deleting_inside_one_body_is_allowed(self):
        span = self.spans[1]
        before = len(self.text())
        self.delete_between(span.body_start, span.body_start + 4)
        self.assertEqual(len(self.text()), before - 4)
        self.assertTrue(self.window.document.pages[1].text.startswith(" of page 2."))

    def test_an_empty_range_changes_nothing(self):
        before = self.text()
        self.delete_between(self.spans[1].heading_start, self.spans[1].heading_start)
        self.assertEqual(self.text(), before)

    def test_a_single_page_has_no_protected_heading(self):
        for page in self.window.document.pages[1:]:
            self.window.document.select(page.id)
            self.window.document.remove_selected()
        self.window._rebuild_page_list()
        self.window._rebuild_text()
        buffer = self.window.text_view.get_buffer()
        buffer.insert(buffer.get_iter_at_offset(0), "Edited ")
        self.assertTrue(buffer.get_property("text").startswith("Edited "))
        self.assertTrue(self.window.document.pages[0].text.startswith("Edited "))

    def test_edits_reach_only_their_own_page(self):
        # Writing the buffer back drops the trailing newline the layout strips.
        originals = [body_text(page.text) for page in self.window.document.pages]
        self.insert_at(self.spans[2].body_start, "New. ")
        pages = self.window.document.pages
        self.assertEqual(pages[0].text, originals[0])
        self.assertEqual(pages[1].text, originals[1])
        self.assertEqual(pages[2].text, "New. " + originals[2])


class CaretSynchronizationTests(GtkTestCase):
    def setUp(self):
        super().setUp()
        self.pages = self.add_pages(3)
        self.buffer = self.window.text_view.get_buffer()

    def selected_row_page(self):
        row = self.window.page_list.get_selected_row()
        return None if row is None else row.page_id

    def test_moving_the_caret_selects_the_matching_page(self):
        spans = self.window._page_spans()
        for index, span in enumerate(spans):
            with self.subTest(page=index + 1):
                self.window._place_caret_at_offset(span.body_start + 2, scroll=False)
                drain()
                self.assertEqual(self.window.document.selected_page_id, span.page_id)
                self.assertEqual(self.selected_row_page(), span.page_id)
                self.assertEqual(self.window.document.selected_page.caret_offset, 2)

    def test_the_newline_before_a_heading_still_belongs_to_the_previous_page(self):
        spans = self.window._page_spans()
        self.window._place_caret_at_offset(spans[1].heading_start, scroll=False)
        drain()
        self.assertEqual(self.window.document.selected_page_id, spans[0].page_id)

    def test_choosing_a_page_restores_its_remembered_caret(self):
        spans = self.window._page_spans()
        self.window._place_caret_at_offset(spans[2].body_start + 5, scroll=False)
        drain()
        self.window._place_caret_at_offset(spans[0].body_start, scroll=False)
        drain()

        row = self.window.page_list.get_first_child()
        while row.page_id != self.pages[2].id:
            row = row.get_next_sibling()
        self.window.page_list.select_row(row)
        drain()
        caret = self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_offset()
        self.assertEqual(caret, self.window._page_spans()[2].body_start + 5)

    def test_page_navigation_lands_on_each_page_start(self):
        spans = self.window._page_spans()
        self.window._place_caret_at_offset(spans[0].body_start, scroll=False)
        drain()
        for index in (1, 2):
            with self.subTest(target=index + 1):
                self.window._go_to_adjacent_page(1)
                drain()
                caret = self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_offset()
                self.assertEqual(
                    caret, self.window._page_start_offset(self.pages[index].id)
                )
        for index in (1, 0):
            with self.subTest(target=index + 1):
                self.window._go_to_adjacent_page(-1)
                drain()
                caret = self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_offset()
                self.assertEqual(
                    caret, self.window._page_start_offset(self.pages[index].id)
                )

    def test_navigation_stops_at_both_ends(self):
        spans = self.window._page_spans()
        self.window._place_caret_at_offset(spans[0].body_start, scroll=False)
        drain()
        self.window._go_to_adjacent_page(-1)
        drain()
        self.assertEqual(self.window.document.selected_page_id, self.pages[0].id)

        self.window._place_caret_at_offset(spans[2].body_start, scroll=False)
        drain()
        self.window._go_to_adjacent_page(1)
        drain()
        self.assertEqual(self.window.document.selected_page_id, self.pages[2].id)


class DegradedLayoutTests(GtkTestCase):
    def test_spans_are_empty_until_the_text_is_rebuilt(self):
        self.add_pages(2)
        self.assertEqual(len(self.window._page_spans()), 2)
        self.window.document.add_page(self.pipeline.page("Not shown yet.\n"))
        self.assertEqual(self.window._page_spans(), ())
        self.assertIsNone(self.window._caret_location())
        self.assertEqual(self.window._page_start_offset("page-fake-1"), 0)

    def test_an_empty_document_leaves_the_editor_insensitive(self):
        self.window._rebuild_text()
        self.assertFalse(self.window.text_view.get_sensitive())
        self.assertEqual(self.window.text_view.get_buffer().get_char_count(), 0)


if __name__ == "__main__":
    unittest.main()
