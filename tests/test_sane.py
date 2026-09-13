import subprocess
import unittest

from scanocr.sane import ScannerDevice, discover_scanners, scanner_capabilities, select_scanner


class SaneTests(unittest.TestCase):
    def test_discovers_dynamic_device_ids_and_names(self):
        def run(_args, timeout):
            return subprocess.CompletedProcess(
                [],
                0,
                "backend:transport:opaque-1\tUSB flatbed scanner\n"
                "network:opaque-2\tNetwork scanner\n",
                "",
            )
        self.assertEqual(
            discover_scanners(run),
            (
                ScannerDevice("backend:transport:opaque-1", "USB flatbed scanner"),
                ScannerDevice("network:opaque-2", "Network scanner"),
            ),
        )

    def test_preferred_or_only_scanner_selection(self):
        first = ScannerDevice("first", "First")
        second = ScannerDevice("second", "Second")
        self.assertEqual(select_scanner((first, second), "second"), second)
        self.assertEqual(select_scanner((first,), "missing"), first)
        self.assertIsNone(select_scanner((first, second), "missing"))

    def test_capabilities_use_sane_values(self):
        def run(_args, timeout):
            output = "  --resolution 75|150|300|600dpi [300]\n  --mode Color|Gray|Lineart [Color]\n"
            return subprocess.CompletedProcess([], 0, output, "")
        capabilities = scanner_capabilities("test", run)
        self.assertEqual(capabilities.resolutions, (75, 150, 300, 600))
        self.assertEqual(capabilities.modes, ("Color", "Gray", "Lineart"))

    def test_resolution_range_ignores_step_metadata(self):
        def run(_args, timeout):
            output = "  --resolution 75..1200dpi (in steps of 1) [300]\n  --mode Color|Gray\n"
            return subprocess.CompletedProcess([], 0, output, "")
        capabilities = scanner_capabilities("test", run)
        self.assertEqual(
            capabilities.resolutions, (75, 100, 150, 200, 300, 400, 600, 1200)
        )


if __name__ == "__main__":
    unittest.main()
