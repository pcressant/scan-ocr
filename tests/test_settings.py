import unittest

from scanocr.settings import (
    AppSettings,
    DEFAULT_WINDOW_SIZE,
    WHITE_POINTS,
    MAXIMUM_WINDOW_SIZE,
    MINIMUM_WINDOW_SIZE,
    SCHEMA_ID,
    clamped_window_size,
    effective_interface_language,
    effective_printer,
    white_point,
)

try:
    from gi.repository import Gio
except ImportError:
    Gio = None


class MemoryBackend:
    DEFAULTS = {
        "interface-language": "",
        "scanner-device": "",
        "scan-resolution": 300,
        "scan-mode": "Color",
        "ocr-language": "eng",
        "preprocess": True,
        "auto-orientation": True,
        "printer": "",
        "background-whitening": "off",
        "window-width": 1200,
        "window-height": 620,
        "window-maximized": False,
    }

    def __init__(self, values=None):
        self.values = dict(self.DEFAULTS)
        self.values.update(values or {})
        self.syncs = 0

    def get_string(self, key): return self.values[key]
    def set_string(self, key, value): self.values[key] = value; return True
    def get_int(self, key): return self.values[key]
    def set_int(self, key, value): self.values[key] = value; return True
    def get_boolean(self, key): return self.values[key]
    def set_boolean(self, key, value): self.values[key] = value; return True
    def sync(self): self.syncs += 1


class SettingsTests(unittest.TestCase):
    def test_defaults(self):
        settings = AppSettings(MemoryBackend())
        self.assertEqual(settings.interface_language, "")
        self.assertEqual(settings.scanner_device, "")
        self.assertEqual(settings.scan_resolution, 300)
        self.assertEqual(settings.scan_mode, "Color")
        self.assertEqual(settings.ocr_language, "eng")
        self.assertTrue(settings.preprocess)
        self.assertTrue(settings.auto_orientation)

    def test_values_persist_in_backend(self):
        backend = MemoryBackend()
        first = AppSettings(backend)
        first.scanner_device = "test:scanner"
        first.preprocess = False
        first.auto_orientation = False
        second = AppSettings(backend)
        self.assertEqual(second.scanner_device, "test:scanner")
        self.assertFalse(second.preprocess)
        self.assertFalse(second.auto_orientation)

    @unittest.skipIf(Gio is None, "PyGObject is not installed")
    def test_values_persist_with_real_gsettings_memory_backend(self):
        schema = Gio.SettingsSchemaSource.get_default().lookup(SCHEMA_ID, True)
        if schema is None:
            self.skipTest("ScanOCR GSettings schema is not compiled in this environment")
        backend = Gio.memory_settings_backend_new()
        first = AppSettings(Gio.Settings.new_full(schema, backend, None))
        first.ocr_language = "fra"
        first.scan_resolution = 600
        self.assertEqual(first.printer, "")
        first.printer = "Office_Printer"
        first.window_width = 980
        first.window_height = 540
        first.window_maximized = True
        first.background_whitening = "strong"
        first.flush()
        second = AppSettings(Gio.Settings.new_full(schema, backend, None))
        self.assertEqual(second.ocr_language, "fra")
        self.assertEqual(second.scan_resolution, 600)
        self.assertEqual(second.printer, "Office_Printer")
        self.assertEqual((second.window_width, second.window_height), (980, 540))
        self.assertTrue(second.window_maximized)
        self.assertEqual(second.background_whitening, "strong")

    def test_printer_preference_persists(self):
        backend = MemoryBackend()
        self.assertEqual(AppSettings(backend).printer, "")
        AppSettings(backend).printer = "Office_Printer"
        self.assertEqual(AppSettings(backend).printer, "Office_Printer")

    def test_effective_printer(self):
        self.assertEqual(effective_printer("", ("A", "B")), ("", False))
        self.assertEqual(effective_printer("B", ("A", "B")), ("B", False))
        self.assertEqual(effective_printer("Gone", ("A", "B")), ("", True))

    def test_available_configured_ocr_language_is_used(self):
        settings = AppSettings(MemoryBackend({"ocr-language": "fra"}))
        self.assertEqual(settings.effective_ocr_language(("eng", "fra")), "fra")

    def test_unavailable_ocr_language_falls_back_to_english(self):
        settings = AppSettings(MemoryBackend({"ocr-language": "ita"}))
        self.assertEqual(settings.effective_ocr_language(("eng", "fra")), "eng")

    def test_unavailable_explicit_interface_language_falls_back_to_english(self):
        self.assertEqual(effective_interface_language("it", ("en", "fr")), "en")

    def test_system_interface_language_uses_translation_when_available(self):
        self.assertEqual(
            effective_interface_language("", ("en", "fr"), ("fr_FR",)), "fr"
        )

    def test_system_interface_language_falls_back_to_english(self):
        self.assertEqual(
            effective_interface_language("", ("en", "fr"), ("it_IT",)), "en"
        )


class WindowGeometryTests(unittest.TestCase):
    def test_defaults_reproduce_the_previous_fixed_size(self):
        settings = AppSettings(MemoryBackend())
        self.assertEqual(
            (settings.window_width, settings.window_height), DEFAULT_WINDOW_SIZE
        )
        self.assertFalse(settings.window_maximized)

    def test_geometry_persists_in_the_backend(self):
        backend = MemoryBackend()
        first = AppSettings(backend)
        first.window_width = 900
        first.window_height = 500
        first.window_maximized = True
        second = AppSettings(backend)
        self.assertEqual((second.window_width, second.window_height), (900, 500))
        self.assertTrue(second.window_maximized)

    def test_flush_reaches_the_backend(self):
        backend = MemoryBackend()
        AppSettings(backend).flush()
        self.assertEqual(backend.syncs, 1)

    def test_flush_tolerates_a_backend_without_one(self):
        class Bare(MemoryBackend):
            sync = None

        AppSettings(Bare()).flush()

    def test_a_usable_size_is_kept(self):
        self.assertEqual(clamped_window_size(900, 500), (900, 500))
        self.assertEqual(
            clamped_window_size(MINIMUM_WINDOW_SIZE, MAXIMUM_WINDOW_SIZE),
            (MINIMUM_WINDOW_SIZE, MAXIMUM_WINDOW_SIZE),
        )

    def test_an_out_of_range_size_is_brought_back_inside_the_schema(self):
        self.assertEqual(clamped_window_size(10, 99999), (MINIMUM_WINDOW_SIZE, MAXIMUM_WINDOW_SIZE))

    def test_a_degenerate_size_falls_back_to_the_default(self):
        self.assertEqual(clamped_window_size(0, -5), DEFAULT_WINDOW_SIZE)
        self.assertEqual(clamped_window_size(0, 500), (DEFAULT_WINDOW_SIZE[0], 500))


class BackgroundWhiteningTests(unittest.TestCase):
    def test_whitening_is_off_by_default(self):
        self.assertEqual(AppSettings(MemoryBackend()).background_whitening, "off")

    def test_the_level_persists_in_the_backend(self):
        backend = MemoryBackend()
        AppSettings(backend).background_whitening = "strong"
        self.assertEqual(AppSettings(backend).background_whitening, "strong")

    def test_each_level_has_a_white_point(self):
        self.assertEqual(white_point("off"), 1.0)
        self.assertLess(white_point("light"), 1.0)
        self.assertLess(white_point("strong"), white_point("light"))
        self.assertEqual(set(WHITE_POINTS), {"off", "light", "strong"})

    def test_an_unknown_level_means_no_whitening(self):
        for level in ("", "auto", "STRONG", "0.5"):
            with self.subTest(level=level):
                self.assertEqual(white_point(level), 1.0)


if __name__ == "__main__":
    unittest.main()
