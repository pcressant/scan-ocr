import unittest

from scanocr.model import Page
from scanocr.text_layout import PageSpan, body_text, build_layout, page_index_at


def heading(position: int) -> str:
    return f"Page {position}"


class TextLayoutTests(unittest.TestCase):
    def test_no_page(self):
        self.assertEqual(build_layout([], heading), ("", ()))
        self.assertIsNone(page_index_at((), 0))

    def test_single_page_has_no_heading(self):
        text, spans = build_layout([Page("a", None, "Only page\n\f")], heading)
        self.assertEqual(text, "Only page")
        self.assertEqual(spans, (PageSpan("a", 0, 0, 9),))

    def test_several_pages_have_headings_and_single_separators(self):
        pages = [
            Page("a", None, "First\n\f"),
            Page("b", None, ""),
            Page("c", None, "Third\nline"),
        ]
        text, spans = build_layout(pages, heading)
        self.assertEqual(text, "Page 1\nFirst\nPage 2\n\nPage 3\nThird\nline")
        for span, body in zip(spans, ("First", "", "Third\nline")):
            self.assertEqual(text[span.body_start : span.body_end], body)
        self.assertEqual(text[spans[1].heading_start : spans[1].body_start], "\nPage 2\n")
        self.assertEqual(spans[0].heading_start, 0)

    def test_notes_extend_headings_and_give_a_single_page_a_heading(self):
        text, spans = build_layout(
            [Page("a", None, "Only page")], heading, {"a": "Import note"}
        )
        self.assertEqual(text, "Import note\nOnly page")
        self.assertEqual(spans, (PageSpan("a", 0, 12, 21),))

        pages = [Page("a", None, "First"), Page("b", None, "Second")]
        text, spans = build_layout(pages, heading, {"b": "Import note"})
        self.assertEqual(text, "Page 1\nFirst\nPage 2. Import note\nSecond")
        self.assertEqual(text[spans[1].body_start : spans[1].body_end], "Second")

    def test_page_at_offset(self):
        pages = [Page("a", None, "First"), Page("b", None, "Second")]
        text, spans = build_layout(pages, heading)
        self.assertEqual(page_index_at(spans, 0), 0)
        self.assertEqual(page_index_at(spans, spans[0].body_end), 0)
        self.assertEqual(page_index_at(spans, spans[1].heading_start), 0)
        self.assertEqual(page_index_at(spans, spans[1].heading_start + 1), 1)
        self.assertEqual(page_index_at(spans, len(text)), 1)

    def test_body_text(self):
        self.assertEqual(body_text("Text\n\n\f"), "Text")
        self.assertEqual(body_text("  keep leading\n"), "  keep leading")


if __name__ == "__main__":
    unittest.main()
