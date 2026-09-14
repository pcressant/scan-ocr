import unittest

from scanocr.model import Document, Page


def make_page(number: int, text: str | None = None) -> Page:
    return Page(
        id=f"page-{number}",
        image_fixture=None,
        text=text if text is not None else f"Text for page {number}",
    )


class DocumentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.document = Document()
        for number in range(1, 4):
            self.document.add_page(make_page(number))

    def test_add_page_appends_and_selects_it(self) -> None:
        new_page = make_page(4)
        self.document.add_page(new_page)

        self.assertEqual(
            [page.id for page in self.document.pages],
            ["page-1", "page-2", "page-3", "page-4"],
        )
        self.assertIs(self.document.selected_page, new_page)

    def test_new_page_caret_does_not_inherit_previous_page_offset(self) -> None:
        self.document.selected_page.caret_offset = 42

        new_page = make_page(4)
        self.document.add_page(new_page)

        self.assertEqual(new_page.caret_offset, 0)

    def test_duplicate_id_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.document.add_page(make_page(2))

    def test_remove_selected_chooses_successor(self) -> None:
        self.document.select("page-2")

        removed = self.document.remove_selected()

        self.assertEqual(removed.id, "page-2")
        self.assertEqual(self.document.selected_page_id, "page-3")

    def test_remove_selected_last_chooses_new_last(self) -> None:
        removed = self.document.remove_selected()

        self.assertEqual(removed.id, "page-3")
        self.assertEqual(self.document.selected_page_id, "page-2")

    def test_remove_selected_only_page_empties_document(self) -> None:
        document = Document()
        document.add_page(make_page(1))

        document.remove_selected()

        self.assertEqual(document.pages, [])
        self.assertIsNone(document.selected_page_id)

    def test_remove_last_preserves_another_selection(self) -> None:
        self.document.select("page-1")

        removed = self.document.remove_last()

        self.assertEqual(removed.id, "page-3")
        self.assertEqual(self.document.selected_page_id, "page-1")

    def test_remove_last_updates_selection_when_needed(self) -> None:
        self.document.remove_last()

        self.assertEqual(self.document.selected_page_id, "page-2")

    def test_clear(self) -> None:
        self.document.clear()

        self.assertEqual(self.document.pages, [])
        self.assertIsNone(self.document.selected_page)

    def test_reorder_keeps_selected_page(self) -> None:
        self.document.select("page-3")

        self.assertTrue(self.document.move_selected(-1))

        self.assertEqual(
            [page.id for page in self.document.pages],
            ["page-1", "page-3", "page-2"],
        )
        self.assertEqual(self.document.selected_page_id, "page-3")

    def test_reorder_stops_at_boundaries(self) -> None:
        self.document.select("page-1")
        self.assertFalse(self.document.move_selected(-1))
        self.document.select("page-3")
        self.assertFalse(self.document.move_selected(1))

    def test_orientation_wraps(self) -> None:
        self.assertTrue(self.document.rotate_selected_right())
        self.assertEqual(self.document.selected_page.orientation, 90)
        self.assertTrue(self.document.rotate_selected_left())
        self.assertEqual(self.document.selected_page.orientation, 0)
        self.assertTrue(self.document.rotate_selected_left())
        self.assertEqual(self.document.selected_page.orientation, 270)

    def test_set_selected_orientation(self) -> None:
        for degrees in (90, 180, 270, 0):
            with self.subTest(degrees=degrees):
                self.assertTrue(self.document.set_selected_orientation(degrees))
                self.assertEqual(self.document.selected_page.orientation, degrees)
        self.assertFalse(self.document.set_selected_orientation(0))
        for invalid in (45, 360, -90):
            with self.assertRaises(ValueError):
                self.document.set_selected_orientation(invalid)
        self.assertFalse(Document().set_selected_orientation(90))

    def test_edited_text_stays_with_page(self) -> None:
        edited_page = self.document.select("page-2")
        edited_page.text = "Corrected OCR text"
        self.document.select("page-3")

        restored_page = self.document.select("page-2")

        self.assertEqual(restored_page.text, "Corrected OCR text")


if __name__ == "__main__":
    unittest.main()
