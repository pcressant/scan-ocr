"""Printing helpers, exercised against real GTK and cairo objects."""

from pathlib import Path
import tempfile
import unittest

from scanocr.model import Page
from tests.gtk_harness import drain, require_gtk, wait_for


def setUpModule() -> None:
    require_gtk()


class StubPrinter:
    """Duck-types the few Gtk.Printer calls PrinterDiscovery makes."""

    def __init__(self, name: str, description: str = "", virtual: bool = False) -> None:
        self._name = name
        self._description = description
        self._virtual = virtual

    def is_virtual(self) -> bool:
        return self._virtual

    def get_name(self) -> str:
        return self._name

    def get_description(self) -> str:
        return self._description


class CairoSurfaceTests(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.directory = Path(self._directory.name)

    def page(self, data: bytes, orientation: int = 0) -> Page:
        path = self.directory / "original.pnm"
        path.write_bytes(data)
        return Page(
            id="page-1",
            image_fixture=None,
            original_image_path=str(path),
            text="",
            orientation=orientation,
            resolution=300,
        )

    def test_grayscale_is_replicated_into_the_three_colour_channels(self):
        from scanocr.printing import cairo_rgb24

        page = self.page(b"P5\n3 2\n255\n\x00\x40\x80\xc0\xff\x10")
        data, width, height, stride = cairo_rgb24(page)
        self.assertEqual((width, height, stride), (3, 2, 12))
        self.assertEqual(len(data), stride * height)
        for index, value in enumerate((0x00, 0x40, 0x80, 0xC0, 0xFF, 0x10)):
            pixel = data[index * 4 : index * 4 + 4]
            self.assertEqual(set(pixel[:3]) | {value}, {value})

    def test_colour_samples_reach_their_own_channels(self):
        from scanocr.printing import cairo_rgb24
        from scanocr.printing import _BGR_OFFSETS

        page = self.page(b"P6\n2 1\n255\n\x11\x22\x33\x44\x55\x66")
        data, width, height, stride = cairo_rgb24(page)
        self.assertEqual((width, height, stride), (2, 1, 8))
        blue, green, red = _BGR_OFFSETS
        self.assertEqual((data[red], data[green], data[blue]), (0x11, 0x22, 0x33))
        self.assertEqual(
            (data[4 + red], data[4 + green], data[4 + blue]), (0x44, 0x55, 0x66)
        )

    def test_the_page_orientation_is_applied_to_the_printed_surface(self):
        from scanocr.printing import cairo_rgb24

        upright = b"P5\n3 2\n255\n\x01\x02\x03\x04\x05\x06"
        _data, width, height, _stride = cairo_rgb24(self.page(upright, orientation=90))
        self.assertEqual((width, height), (2, 3))

    def test_the_background_is_whitened_before_printing(self):
        from scanocr.printing import _BGR_OFFSETS, cairo_rgb24

        page = self.page(b"P5\n4 1\n255\n\x0a\x64\xe2\xe8")
        original = Path(page.original_image_path).read_bytes()
        data, _width, _height, _stride = cairo_rgb24(page, 0.82)
        blue = _BGR_OFFSETS[0]
        self.assertEqual(tuple(data[blue::4]), (12, 122, 255, 255))
        # The acquired original must come back untouched.
        self.assertEqual(Path(page.original_image_path).read_bytes(), original)

    def test_the_default_surface_is_unchanged(self):
        from scanocr.printing import cairo_rgb24

        page = self.page(b"P5\n4 1\n255\n\x0a\x64\xe2\xe8")
        self.assertEqual(cairo_rgb24(page)[0], cairo_rgb24(page, 1.0)[0])

    def test_a_page_without_an_image_is_rejected(self):
        from scanocr.export import ExportError
        from scanocr.printing import cairo_rgb24

        page = Page(id="page-1", image_fixture=None, text="")
        with self.assertRaises(ExportError):
            cairo_rgb24(page)


class PrinterDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.found = []
        self.finished = 0

    def record(self, name, label):
        self.found.append((name, label))
        return False

    def finish(self):
        self.finished += 1

    def test_discovery_reports_completion_once_when_it_times_out(self):
        from scanocr.printing import PrinterDiscovery

        discovery = PrinterDiscovery(self.record, self.finish, timeout_ms=10)
        self.assertTrue(wait_for(lambda: self.finished == 1))
        self.assertFalse(wait_for(lambda: self.finished > 1, 0.1))
        discovery.stop()

    def test_stopping_before_the_timeout_reports_nothing(self):
        from scanocr.printing import PrinterDiscovery

        discovery = PrinterDiscovery(self.record, self.finish, timeout_ms=10000)
        discovery.stop()
        self.assertFalse(wait_for(lambda: self.finished > 0, 0.1))
        discovery.stop()

    def test_virtual_printers_are_ignored(self):
        from scanocr.printing import PrinterDiscovery

        discovery = PrinterDiscovery(self.record, self.finish, timeout_ms=10000)
        self.assertFalse(discovery._on_printer(StubPrinter("PDF", virtual=True)))
        self.assertEqual(self.found, [])
        discovery.stop()

    def test_a_printer_without_a_description_is_named_after_itself(self):
        from scanocr.printing import PrinterDiscovery

        discovery = PrinterDiscovery(self.record, self.finish, timeout_ms=10000)
        discovery._on_printer(StubPrinter("Office"))
        discovery._on_printer(StubPrinter("Hall", "Hall, second floor"))
        self.assertEqual(
            self.found, [("Office", "Office"), ("Hall", "Hall, second floor")]
        )
        discovery.stop()

    def test_a_satisfied_caller_finishes_the_discovery_immediately(self):
        from scanocr.printing import PrinterDiscovery

        def enough(name, _label):
            self.found.append(name)
            return True

        discovery = PrinterDiscovery(enough, self.finish, timeout_ms=10000)
        self.assertTrue(discovery._on_printer(StubPrinter("Office")))
        self.assertEqual(self.finished, 1)
        # A later printer must not be reported once the discovery is over.
        self.assertTrue(discovery._on_printer(StubPrinter("Hall")))
        self.assertEqual(self.found, ["Office"])
        drain()
        self.assertEqual(self.finished, 1)


class PagePrinterTests(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        path = Path(self._directory.name) / "original.pnm"
        path.write_bytes(b"P5\n2 2\n255\n\x01\x02\x03\x04")
        self.pages = tuple(
            Page(
                id=f"page-{index}",
                image_fixture=None,
                original_image_path=str(path),
                text="",
                resolution=300,
            )
            for index in range(1, 3)
        )

    def printer(self, **overrides):
        from scanocr.printing import PagePrinter
        from tests.gtk_harness import ImmediateExecutor

        arguments = {
            "pages": self.pages,
            "executor": ImmediateExecutor(),
            "job_name": "ScanOCR document",
            "on_error": lambda _detail: None,
            "on_done": lambda _printer: None,
        }
        arguments.update(overrides)
        return PagePrinter(**arguments)

    def test_the_white_point_is_read_once_and_kept(self):
        # draw-page runs on the main loop and submits to a worker, so the value
        # must already be on the instance; it is never read per page.
        self.assertEqual(self.printer(white_point=0.82)._white_point, 0.82)
        self.assertEqual(self.printer()._white_point, 1.0)

    def test_the_operation_describes_the_whole_document(self):
        from gi.repository import Gtk

        operation = self.printer().operation
        self.assertEqual(operation.get_property("n-pages"), 2)
        self.assertEqual(operation.get_property("job-name"), "ScanOCR document")
        self.assertEqual(operation.get_property("unit"), Gtk.Unit.POINTS)
        self.assertTrue(operation.get_property("use-full-page"))
        self.assertTrue(operation.get_property("allow-async"))

    def test_no_printer_is_preselected_by_default(self):
        self.assertIsNone(self.printer().operation.get_print_settings())

    def test_a_named_printer_is_preselected(self):
        operation = self.printer(printer_name="Office").operation
        self.assertEqual(operation.get_print_settings().get_printer(), "Office")

    def test_completion_is_reported_exactly_once(self):
        from gi.repository import Gtk

        done = []
        printer = self.printer(on_done=done.append)
        printer._on_operation_done(printer.operation, Gtk.PrintOperationResult.CANCEL)
        printer._on_operation_done(printer.operation, Gtk.PrintOperationResult.APPLY)
        self.assertEqual(done, [printer])


if __name__ == "__main__":
    unittest.main()
