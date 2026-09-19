"""Page list rows, action availability, and the page preview."""

import unittest

# The harness settles the display; GTK must not be imported before it does.
from tests.gtk_harness import GtkTestCase, capabilities, drain, require_gtk, wait_for

from scanocr.i18n import set_interface_language


def setUpModule() -> None:
    require_gtk()


def row_helpers():
    from scanocr.app import _page_row_description, _page_row_label

    return _page_row_label, _page_row_description


def row_labels(window) -> list[tuple[str, str]]:
    """The two visible labels of each row, which are also its accessible name."""

    labels = []
    row = window.page_list.get_first_child()
    while row is not None:
        box = row.get_child().get_last_child()
        title = box.get_first_child()
        labels.append((title.get_label(), title.get_next_sibling().get_label()))
        row = row.get_next_sibling()
    return labels


class RowLabelTests(unittest.TestCase):
    def setUp(self):
        set_interface_language("en")
        self.addCleanup(set_interface_language, None)

    def test_a_single_page_row_carries_no_number(self):
        label, _description = row_helpers()
        self.assertEqual(label(1, 1), "Page")
        self.assertEqual(label(1, 3), "Page 1")
        self.assertEqual(label(3, 3), "Page 3")

    def test_the_description_states_the_orientation(self):
        _label, description = row_helpers()
        self.assertEqual(description(0), "Orientation: 0 degrees")
        self.assertEqual(description(270), "Orientation: 270 degrees")


class PageListTests(GtkTestCase):
    def test_rows_are_numbered_and_describe_their_orientation(self):
        self.add_pages(3)
        self.window.document.pages[1].orientation = 90
        self.window._rebuild_page_list()
        self.assertEqual(
            row_labels(self.window),
            [
                ("Page 1", "Orientation: 0 degrees"),
                ("Page 2", "Orientation: 90 degrees"),
                ("Page 3", "Orientation: 0 degrees"),
            ],
        )

    def test_a_lone_page_row_is_named_without_a_number(self):
        self.add_pages(1)
        self.assertEqual(row_labels(self.window), [("Page", "Orientation: 0 degrees")])

    def test_rebuilding_does_not_accumulate_rows(self):
        pages = self.add_pages(2)
        for _repeat in range(3):
            self.window._rebuild_page_list()
        self.assertEqual(len(row_labels(self.window)), 2)
        self.assertEqual(
            self.window.page_list.get_selected_row().page_id, pages[1].id
        )

    def test_every_row_carries_its_page_identifier(self):
        pages = self.add_pages(3)
        identifiers = []
        row = self.window.page_list.get_first_child()
        while row is not None:
            identifiers.append(row.page_id)
            row = row.get_next_sibling()
        self.assertEqual(identifiers, [page.id for page in pages])


class ActionStateTests(GtkTestCase):
    def enabled(self, name: str) -> bool:
        return self.window._actions[name].get_enabled()

    def test_an_empty_document_disables_every_page_action(self):
        for name in (
            "export-text",
            "save-png",
            "print-page",
            "export-pdf",
            "print-document",
            "remove-selected",
            "remove-last",
            "clear-document",
            "rotate-left",
            "rotate-right",
            "open-image",
            "orientation",
            "next-page",
            "previous-page",
            "move-up",
            "move-down",
        ):
            with self.subTest(action=name):
                self.assertFalse(self.enabled(name))

    def test_one_page_enables_the_document_and_image_actions(self):
        self.add_pages(1)
        for name in ("export-text", "save-png", "print-page", "export-pdf", "orientation"):
            with self.subTest(action=name):
                self.assertTrue(self.enabled(name))
        for name in ("next-page", "previous-page", "move-up", "move-down"):
            with self.subTest(action=name):
                self.assertFalse(self.enabled(name))

    def test_a_page_without_an_image_disables_only_the_image_actions(self):
        self.add_pages(1)
        self.window.document.pages[0].original_image_path = None
        self.window._update_action_states()
        self.assertTrue(self.enabled("export-text"))
        self.assertTrue(self.enabled("remove-selected"))
        for name in ("save-png", "print-page", "export-pdf", "print-document", "open-image"):
            with self.subTest(action=name):
                self.assertFalse(self.enabled(name))

    def test_moving_is_bounded_by_the_selected_position(self):
        pages = self.add_pages(3)
        expected = {0: (False, True), 1: (True, True), 2: (True, False)}
        for index, (up, down) in expected.items():
            with self.subTest(position=index + 1):
                self.window.document.select(pages[index].id)
                self.window._update_action_states()
                self.assertEqual(self.enabled("move-up"), up)
                self.assertEqual(self.enabled("move-down"), down)
                self.assertTrue(self.enabled("next-page"))

    def test_the_orientation_state_follows_the_selected_page(self):
        pages = self.add_pages(2)
        self.window.document.pages[1].orientation = 180
        self.window.document.select(pages[1].id)
        self.window._update_action_states()
        self.assertEqual(self.window._actions["orientation"].get_state().get_int32(), 180)
        self.window.document.select(pages[0].id)
        self.window._update_action_states()
        self.assertEqual(self.window._actions["orientation"].get_state().get_int32(), 0)

    def test_importing_needs_poppler_and_an_idle_pipeline(self):
        self.assertTrue(self.enabled("import-pdf"))
        self.window._set_scan_busy(True)
        self.assertFalse(self.enabled("import-pdf"))
        self.assertTrue(self.enabled("cancel-scan"))
        self.assertFalse(self.enabled("scan"))
        self.window._set_scan_busy(False)
        self.assertTrue(self.enabled("import-pdf"))

        self.window.capabilities = capabilities(pdf_import_available=False)
        self.window._update_action_states()
        self.assertFalse(self.enabled("import-pdf"))

    def test_the_scan_button_becomes_a_cancel_button(self):
        self.assertEqual(self.window.scan_button.get_label(), "Scan")
        self.assertEqual(self.window.scan_button.get_action_name(), "win.scan")
        self.window._set_scan_busy(True)
        self.assertEqual(self.window.scan_button.get_label(), "Cancel Scan")
        self.assertEqual(self.window.scan_button.get_action_name(), "win.cancel-scan")
        self.window._set_scan_busy(True, importing=True)
        self.assertEqual(self.window.scan_button.get_label(), "Cancel Import")
        self.window._set_scan_busy(False)
        self.assertEqual(self.window.scan_button.get_label(), "Scan")


class PreviewTests(GtkTestCase):
    def test_a_lone_page_preview_is_described_without_a_number(self):
        self.add_pages(1)
        drain()
        self.assertEqual(
            self.window.preview.get_alternative_text(),
            "Image of the page, orientation 0 degrees",
        )
        self.assertIsNotNone(self.window.preview.get_paintable())

    def test_a_numbered_preview_states_its_position_and_orientation(self):
        pages = self.add_pages(3)
        self.window.document.pages[1].orientation = 270
        self.window.document.select(pages[1].id)
        self.window._update_preview()
        drain()
        self.assertEqual(
            self.window.preview.get_alternative_text(),
            "Image of page 2, orientation 270 degrees",
        )

    def test_an_unchanged_page_is_not_rendered_again(self):
        self.add_pages(1)
        drain()
        before = len(self.image_executor.calls)
        self.window._update_preview()
        self.assertEqual(len(self.image_executor.calls), before)
        self.window.document.pages[0].orientation = 90
        self.window._update_preview()
        self.assertEqual(len(self.image_executor.calls), before + 1)

    def test_a_page_without_an_image_clears_the_preview(self):
        self.add_pages(1)
        drain()
        self.window.document.pages[0].original_image_path = None
        self.window._update_preview()
        self.assertIsNone(self.window.preview.get_paintable())
        self.assertIsNone(self.window.preview.get_alternative_text())


class GeometryTests(GtkTestCase):
    SETTINGS = {"window-width": 900, "window-height": 500}

    def test_the_stored_size_is_applied_when_the_window_is_built(self):
        self.assertEqual(tuple(self.window.get_default_size()), (900, 500))
        self.assertFalse(self.window.is_maximized())

    def test_the_current_size_is_written_and_made_durable(self):
        self.window.set_default_size(1024, 700)
        self.window.save_window_state()
        self.assertEqual(self.backend.values["window-width"], 1024)
        self.assertEqual(self.backend.values["window-height"], 700)
        self.assertFalse(self.backend.values["window-maximized"])
        self.assertEqual(self.backend.syncs, 1)

    def test_closing_the_window_records_the_geometry(self):
        self.present()
        self.window.set_default_size(1024, 700)
        self.window.close()
        drain()
        self.assertEqual(self.backend.values["window-width"], 1024)
        self.assertEqual(self.backend.values["window-height"], 700)

    def test_the_geometry_is_recorded_only_once(self):
        self.window.save_window_state()
        self.backend.values["window-width"] = 111
        self.window.set_default_size(1024, 700)
        self.window.save_window_state()
        self.assertEqual(self.backend.values["window-width"], 111)

    def test_a_maximized_window_keeps_its_restored_size(self):
        self.window.is_maximized = lambda: True
        self.window.set_default_size(1024, 700)
        self.window.save_window_state()
        self.assertEqual(self.backend.values["window-width"], 900)
        self.assertEqual(self.backend.values["window-height"], 500)
        self.assertTrue(self.backend.values["window-maximized"])

    def test_a_fullscreen_window_never_records_its_size(self):
        self.window.is_fullscreen = lambda: True
        self.window.set_default_size(1920, 1080)
        self.window.save_window_state()
        self.assertEqual(self.backend.values["window-width"], 900)
        self.assertFalse(self.backend.values["window-maximized"])


class AbsurdGeometryTests(GtkTestCase):
    SETTINGS = {"window-width": 4, "window-height": 0}

    def test_an_unusable_stored_size_does_not_reach_the_window(self):
        width, height = self.window.get_default_size()
        self.assertEqual(width, 360)
        self.assertEqual(height, 620)


class MaximizedGeometryTests(GtkTestCase):
    SETTINGS = {"window-maximized": True}

    def test_a_maximized_window_reopens_maximized(self):
        self.present()
        if not wait_for(self.window.is_maximized, 3.0):
            self.skipTest("the virtual display does not honour maximization")
        self.window.close()
        drain()
        self.assertTrue(self.backend.values["window-maximized"])


class BackgroundWhiteningTests(GtkTestCase):
    def white_points(self) -> list[float]:
        return [args[1] for _function, args in self.image_executor.calls]

    def test_no_whitening_is_requested_by_default(self):
        self.add_pages(1)
        drain()
        self.assertEqual(self.white_points(), [1.0])
        self.assertEqual(
            self.window.preview.get_alternative_text(),
            "Image of the page, orientation 0 degrees",
        )

    def test_changing_only_the_preference_renders_the_preview_again(self):
        self.add_pages(1)
        drain()
        before = len(self.image_executor.calls)

        self.backend.values["background-whitening"] = "strong"
        self.window.refresh_preview()
        drain()
        self.assertEqual(len(self.image_executor.calls), before + 1)
        self.assertLess(self.white_points()[-1], 1.0)

    def test_the_preview_is_not_rendered_again_when_nothing_changed(self):
        self.backend.values["background-whitening"] = "light"
        self.add_pages(1)
        drain()
        before = len(self.image_executor.calls)
        self.window._update_preview()
        self.assertEqual(len(self.image_executor.calls), before)


class WhitenedPreviewTests(GtkTestCase):
    SETTINGS = {"background-whitening": "strong"}

    def test_the_description_names_the_active_level(self):
        self.add_pages(1)
        drain()
        self.assertEqual(
            self.window.preview.get_alternative_text(),
            "Image of the page, orientation 0 degrees, background whitened (Strong)",
        )

    def test_a_numbered_page_description_names_it_too(self):
        pages = self.add_pages(2)
        self.window.document.pages[1].orientation = 90
        self.window.document.select(pages[1].id)
        self.window._update_preview()
        drain()
        self.assertEqual(
            self.window.preview.get_alternative_text(),
            "Image of page 2, orientation 90 degrees, background whitened (Strong)",
        )

    def test_the_white_point_reaches_the_renderer(self):
        self.add_pages(1)
        drain()
        self.assertEqual(
            [args[1] for _function, args in self.image_executor.calls], [0.82]
        )


if __name__ == "__main__":
    unittest.main()
