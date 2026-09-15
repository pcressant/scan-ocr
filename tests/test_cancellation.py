from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from scanocr.pipeline import ProcessCanceller, ScanCancelled, ScanOptions, ScanPipeline
from scanocr.sane import ScannerDevice, acquire_page

PNM_FIXTURE = b"P5\n2 2\n255\n\x01\x02\x03\x04"


class PipelineCancellationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.commands = []
        self.cancel_during = None
        self.pipeline = ScanPipeline(
            discover=self.discover,
            acquire=self.acquire,
            run=self.run_command,
            work_directory=self.directory.name,
        )
        self.options = ScanOptions("", 300, "Color", "eng", True, True)

    def tearDown(self):
        self.directory.cleanup()

    def discover(self):
        self.commands.append(["discover"])
        return (ScannerDevice("test:0", "Test scanner"),)

    def acquire(self, _device, _resolution, _mode, destination):
        Path(destination).write_bytes(PNM_FIXTURE)

    def run_command(self, args, _timeout):
        self.commands.append(args)
        if self.cancel_during is not None and self.cancel_during in args:
            self.pipeline.cancel()
            return subprocess.CompletedProcess(args, -15, "", "terminated")
        if args[0] == "unpaper":
            Path(args[-1]).write_bytes(Path(args[-2]).read_bytes())
        if "--psm" in args:
            return subprocess.CompletedProcess(args, 0, "Rotate: 0\nOrientation confidence: 9\n", "")
        return subprocess.CompletedProcess(args, 0, "Recognized text\n", "")

    def test_cancel_during_orientation_stops_before_ocr_and_removes_files(self):
        self.cancel_during = "--psm"
        with self.assertRaises(ScanCancelled):
            self.pipeline.scan(self.options)
        self.assertNotIn("unpaper", [command[0] for command in self.commands])
        self.assertEqual(len([c for c in self.commands if c[0] == "tesseract"]), 1)
        self.assertEqual(list(Path(self.directory.name).iterdir()), [])

    def test_failed_command_while_cancelled_is_a_cancellation(self):
        self.cancel_during = "unpaper"
        with self.assertRaises(ScanCancelled):
            self.pipeline.scan(self.options)
        self.assertEqual(list(Path(self.directory.name).iterdir()), [])

    def test_cancel_before_start_skips_discovery_and_reset_allows_scanning(self):
        self.pipeline.cancel()
        with self.assertRaises(ScanCancelled):
            self.pipeline.scan(self.options)
        self.assertEqual(self.commands, [])

        self.pipeline.reset_cancellation()
        page = self.pipeline.scan(self.options)
        self.assertEqual(page.text, "Recognized text\n")


class ProcessCancellerTests(unittest.TestCase):
    def test_normal_command_returns_output(self):
        result = ProcessCanceller().run(
            [sys.executable, "-c", "print('ok')"], capture_output=True, text=True, timeout=10
        )
        self.assertEqual((result.returncode, result.stdout), (0, "ok\n"))

    def test_cancel_terminates_running_process(self):
        canceller = ProcessCanceller()
        threading.Timer(0.3, canceller.cancel).start()
        started = time.monotonic()
        result = canceller.run(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            capture_output=True,
            timeout=30,
        )
        self.assertLess(time.monotonic() - started, 5)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(canceller.cancelled)
        with self.assertRaises(ScanCancelled):
            canceller.run([sys.executable, "-c", "pass"], timeout=10)
        canceller.reset()
        self.assertEqual(canceller.run([sys.executable, "-c", "pass"], timeout=10).returncode, 0)

    def test_acquire_page_uses_injected_runner(self):
        calls = []

        def run(args, **kwargs):
            calls.append((args, kwargs))
            kwargs["stdout"].write(PNM_FIXTURE)
            return subprocess.CompletedProcess(args, 0, None, b"")

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "page.pnm"
            acquire_page("opaque:device", 150, "Gray", str(destination), run=run)
            self.assertEqual(destination.read_bytes(), PNM_FIXTURE)
        args, kwargs = calls[0]
        self.assertEqual(
            args,
            ["scanimage", "--device-name", "opaque:device", "--resolution", "150",
             "--mode", "Gray", "--format", "pnm"],
        )
        self.assertEqual(kwargs["timeout"], 300)


if __name__ == "__main__":
    unittest.main()
