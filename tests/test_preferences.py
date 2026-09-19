"""The preferences surface, driven without a scanner, a printer, or a bus."""

from concurrent.futures import Future
import unittest

# The harness settles the display; GTK must not be imported before it does.
from tests.gtk_harness import drain, require_gtk
from tests.test_settings import MemoryBackend

from scanocr.i18n import set_interface_language
from scanocr.sane import ScannerCapabilities, ScannerDevice
from scanocr.settings import AppSettings


def setUpModule() -> None:
    require_gtk()


class ScriptedExecutor:
    """Answers each submission from a script, never running the callable.

    Preferences submit the real ``discover_scanners`` and
    ``scanner_capabilities``; running them would reach SANE.
    """

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def submit(self, function, *args, **_kwargs) -> Future:
        self.calls.append((function.__name__, args))
        future: Future = Future()
        future.set_running_or_notify_cancel()
        value = self.results.pop(0) if self.results else ()
        if isinstance(value, BaseException):
            future.set_exception(value)
        else:
            future.set_result(value)
        return future

    def shutdown(self, **_kwargs) -> None:
        pass


DEVICES = (
    ScannerDevice("plustek:libusb:001:004", "A scanner"),
    ScannerDevice("net:host:backend:0", "Another scanner"),
)


def model_strings(row) -> list[str]:
    model = row.get_model()
    return [model.get_string(index) for index in range(model.get_n_items())]


class PreferencesTestCase(unittest.TestCase):
    SETTINGS: dict = {}

    def setUp(self):
        from scanocr.app import PreferencesDialog

        set_interface_language("en")
        self.addCleanup(set_interface_language, None)
        self.backend = MemoryBackend(self.SETTINGS)
        self.settings = AppSettings(self.backend)
        self.executor = ScriptedExecutor(*self.results())
        self.dialog = PreferencesDialog(self.settings, self.capabilities(), self.executor)
        # Printer discovery would otherwise keep a three-second timer pending.
        self.dialog._printer_discovery.stop()
        self.addCleanup(self.dialog.force_close)
        drain()

    def results(self):
        return (DEVICES,)

    def capabilities(self):
        from tests.gtk_harness import capabilities

        return capabilities()


class ScannerRowTests(PreferencesTestCase):
    def test_the_list_offers_no_preference_and_every_device(self):
        self.assertEqual(
            model_strings(self.dialog.scanner_row),
            ["No preferred scanner", "A scanner", "Another scanner"],
        )
        self.assertEqual(self.dialog.scanner_row.get_selected(), 0)
        self.assertTrue(self.dialog.scanner_row.get_sensitive())

    def test_choosing_a_scanner_stores_it_and_reads_its_options(self):
        self.executor.results.append(ScannerCapabilities((150, 300), ("Color", "Gray")))
        self.dialog.scanner_row.set_selected(2)
        drain()
        self.assertEqual(self.settings.scanner_device, "net:host:backend:0")
        self.assertEqual(self.executor.calls[-1][0], "scanner_capabilities")
        self.assertEqual(model_strings(self.dialog.resolution_row), ["150 dpi", "300 dpi"])
        self.assertEqual(model_strings(self.dialog.mode_row), ["Color", "Gray"])


class ConfiguredScannerTests(PreferencesTestCase):
    SETTINGS = {"scanner-device": "net:host:backend:0"}

    def results(self):
        return (DEVICES, ScannerCapabilities((300, 600), ("Color",)))

    def test_the_configured_scanner_is_preselected_and_queried(self):
        self.assertEqual(self.dialog.scanner_row.get_selected(), 2)
        self.assertEqual(self.dialog.scanner_row.get_subtitle(), "")
        self.assertIn("scanner_capabilities", [name for name, _args in self.executor.calls])


class MissingScannerTests(PreferencesTestCase):
    SETTINGS = {"scanner-device": "gone:0"}

    def test_an_absent_configured_scanner_is_still_offered_and_marked(self):
        self.assertEqual(
            model_strings(self.dialog.scanner_row)[-1], "Unavailable scanner: gone:0"
        )
        self.assertEqual(self.dialog.scanner_row.get_selected(), 3)
        # The preference is kept: nothing was written back.
        self.assertEqual(self.backend.values["scanner-device"], "gone:0")


class NoScannerTests(PreferencesTestCase):
    def results(self):
        return ((),)

    def test_an_empty_discovery_is_explained(self):
        self.assertEqual(
            self.dialog.scanner_row.get_subtitle(), "No scanners were found by SANE"
        )
        self.assertEqual(model_strings(self.dialog.scanner_row), ["No preferred scanner"])


class FailedDiscoveryTests(PreferencesTestCase):
    def results(self):
        return (RuntimeError("scanimage could not list scanners"),)

    def test_a_failure_is_reported_and_leaves_the_row_usable(self):
        self.assertEqual(
            self.dialog.scanner_row.get_subtitle(),
            "Scanner discovery failed: scanimage could not list scanners",
        )
        self.assertTrue(self.dialog.scanner_row.get_sensitive())


class ScannerOptionTests(PreferencesTestCase):
    SETTINGS = {"scan-resolution": 1200, "scan-mode": "Lineart"}

    def test_an_offered_value_is_kept(self):
        self.dialog._set_resolution_values((300, 1200))
        self.assertEqual(self.dialog.resolution_row.get_selected(), 1)
        self.assertEqual(self.settings.scan_resolution, 1200)

    def test_a_value_the_scanner_does_not_offer_is_rewritten(self):
        self.dialog._set_resolution_values((150, 300))
        self.assertEqual(self.settings.scan_resolution, 150)
        self.dialog._set_mode_values(("Color", "Gray"))
        self.assertEqual(self.settings.scan_mode, "Color")

    def test_modes_are_shown_with_readable_names(self):
        self.dialog._set_mode_values(("Color", "Grayscale", "Lineart"))
        self.assertEqual(
            model_strings(self.dialog.mode_row), ["Color", "Gray", "Black and White"]
        )

    def test_selecting_a_row_stores_the_underlying_value(self):
        self.dialog._set_resolution_values((150, 300, 600))
        self.dialog.resolution_row.set_selected(2)
        self.assertEqual(self.settings.scan_resolution, 600)
        self.dialog._set_mode_values(("Color", "Gray"))
        self.dialog.mode_row.set_selected(1)
        self.assertEqual(self.settings.scan_mode, "Gray")


class OcrLanguageTests(PreferencesTestCase):
    SETTINGS = {"ocr-language": "fra"}

    def test_the_configured_language_is_preselected_by_name(self):
        self.assertEqual(model_strings(self.dialog.ocr_row), ["English", "French", "osd"])
        self.assertEqual(self.dialog.ocr_row.get_selected(), 1)

    def test_choosing_a_language_stores_its_code(self):
        self.dialog.ocr_row.set_selected(0)
        self.assertEqual(self.settings.ocr_language, "eng")


class UnavailableOcrLanguageTests(PreferencesTestCase):
    SETTINGS = {"ocr-language": "deu"}

    def capabilities(self):
        from tests.gtk_harness import capabilities

        return capabilities(tesseract_languages=("eng", "fra"))

    def test_a_missing_language_falls_back_to_english(self):
        self.assertEqual(self.dialog.ocr_row.get_selected(), 0)


class PrinterRowTests(PreferencesTestCase):
    def test_only_the_system_default_is_offered_before_discovery(self):
        self.assertEqual(model_strings(self.dialog.printer_row), ["System Default"])
        self.assertEqual(self.dialog.printer_row.get_subtitle(), "Searching for printers…")

    def test_discovered_printers_are_added_and_selectable(self):
        self.dialog._on_printer_found("Office", "Office, ground floor")
        self.dialog._on_printer_found("Hall", "Hall")
        self.assertEqual(
            model_strings(self.dialog.printer_row),
            ["System Default", "Office, ground floor", "Hall"],
        )
        self.dialog.printer_row.set_selected(2)
        self.assertEqual(self.settings.printer, "Hall")

    def test_finding_nothing_is_stated(self):
        self.dialog._on_printers_discovered()
        self.assertEqual(self.dialog.printer_row.get_subtitle(), "No printers were found")


class ConfiguredPrinterTests(PreferencesTestCase):
    SETTINGS = {"printer": "Office"}

    def test_the_configured_printer_is_preselected_and_relabelled(self):
        self.assertEqual(model_strings(self.dialog.printer_row), ["System Default", "Office"])
        self.assertEqual(self.dialog.printer_row.get_selected(), 1)
        self.dialog._on_printer_found("Office", "Office, ground floor")
        self.dialog._on_printers_discovered()
        self.assertEqual(
            model_strings(self.dialog.printer_row), ["System Default", "Office, ground floor"]
        )
        self.assertEqual(self.dialog.printer_row.get_selected(), 1)
        self.assertEqual(self.settings.printer, "Office")

    def test_an_absent_configured_printer_is_marked_and_kept(self):
        self.dialog._on_printers_discovered()
        self.assertEqual(
            model_strings(self.dialog.printer_row),
            ["System Default", "Unavailable printer: Office"],
        )
        self.assertEqual(
            self.dialog.printer_row.get_subtitle(), "The default printer is not available"
        )
        self.assertEqual(self.backend.values["printer"], "Office")


class BackgroundWhiteningRowTests(PreferencesTestCase):
    def test_the_three_levels_are_offered_and_off_is_preselected(self):
        self.assertEqual(
            model_strings(self.dialog.background_row), ["Off", "Light", "Strong"]
        )
        self.assertEqual(self.dialog.background_row.get_selected(), 0)

    def test_the_row_states_what_it_applies_to(self):
        self.assertEqual(
            self.dialog.background_row.get_subtitle(),
            "Applies to the preview, saved images, PDF export, and printing",
        )

    def test_choosing_a_level_stores_it(self):
        self.dialog.background_row.set_selected(2)
        self.assertEqual(self.settings.background_whitening, "strong")
        self.dialog.background_row.set_selected(1)
        self.assertEqual(self.settings.background_whitening, "light")


class ConfiguredWhiteningTests(PreferencesTestCase):
    SETTINGS = {"background-whitening": "light"}

    def test_the_configured_level_is_preselected(self):
        self.assertEqual(self.dialog.background_row.get_selected(), 1)


class UnknownWhiteningTests(PreferencesTestCase):
    SETTINGS = {"background-whitening": "extreme"}

    def test_an_unknown_level_falls_back_to_the_off_row_without_writing(self):
        self.assertEqual(self.dialog.background_row.get_selected(), 0)
        self.assertEqual(self.backend.values["background-whitening"], "extreme")


class WhiteningCallbackTests(PreferencesTestCase):
    def setUp(self):
        self.refreshes = []
        super().setUp()

    def test_the_caller_is_told_once_per_change(self):
        from scanocr.app import PreferencesDialog

        dialog = PreferencesDialog(
            self.settings,
            self.capabilities(),
            ScriptedExecutor(DEVICES),
            lambda: self.refreshes.append(True),
        )
        dialog._printer_discovery.stop()
        self.addCleanup(dialog.force_close)
        drain()
        dialog.background_row.set_selected(2)
        self.assertEqual(len(self.refreshes), 1)
        dialog.background_row.set_selected(0)
        self.assertEqual(len(self.refreshes), 2)


class InterfaceLanguageTests(PreferencesTestCase):
    def test_the_list_starts_with_the_system_default_and_english(self):
        self.assertEqual(self.dialog._interface_languages[:2], ("", "en"))
        self.assertEqual(self.dialog._interface_languages.count("en"), 1)


class UnknownInterfaceLanguageTests(PreferencesTestCase):
    SETTINGS = {"interface-language": "xx"}

    def test_an_unknown_language_falls_back_to_the_english_row(self):
        row = self.dialog._interface_languages
        self.assertEqual(row.index("en"), 1)
        self.assertEqual(self.backend.values["interface-language"], "xx")


class LanguageNameTests(unittest.TestCase):
    def setUp(self):
        set_interface_language("en")
        self.addCleanup(set_interface_language, None)

    def test_known_codes_are_named_and_unknown_codes_pass_through(self):
        from scanocr.app import _language_name

        self.assertEqual(_language_name("fra"), "French")
        self.assertEqual(_language_name("fr"), "French")
        self.assertEqual(_language_name("osd"), "osd")


if __name__ == "__main__":
    unittest.main()
