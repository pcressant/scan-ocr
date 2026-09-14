import unittest

from scanocr.settings import (
    AppSettings,
    SCHEMA_ID,
    effective_interface_language,
    effective_printer,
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
    }

    def __init__(self, values=None):
        self.values = dict(self.DEFAULTS)
        self.values.update(values or {})

    def get_string(self, key): return self.values[key]
    def set_string(self, key, value): self.values[key] = value; return True
    def get_int(self, key): return self.values[key]
    def set_int(self, key, value): self.values[key] = value; return True
    def get_boolean(self, key): return self.values[key]
    def set_boolean(self, key, value): self.values[key] = value; return True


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
        second = AppSettings(Gio.Settings.new_full(schema, backend, None))
        self.assertEqual(second.ocr_language, "fra")
        self.assertEqual(second.scan_resolution, 600)
        self.assertEqual(second.printer, "Office_Printer")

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


if __name__ == "__main__":
    unittest.main()
