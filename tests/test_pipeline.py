from pathlib import Path
import subprocess
import tempfile
import unittest

from scanocr.pipeline import ScanOptions, ScanPipeline, parse_orientation
from scanocr.pnm import read_pnm, rotate_pnm
from scanocr.sane import ScannerDevice


PNM_FIXTURE = b"P5\n2 2\n255\n\x01\x02\x03\x04"


class OrientationTests(unittest.TestCase):
    def test_four_orientations(self):
        for angle in (0, 90, 180, 270):
            with self.subTest(angle=angle):
                output = f"Orientation in degrees: 0\nRotate: {angle}\nOrientation confidence: 20.0\n"
                self.assertEqual(parse_orientation(output), angle)

    def test_undetermined_or_low_confidence_orientation_is_zero(self):
        self.assertEqual(parse_orientation("Too little text"), 0)
        self.assertEqual(
            parse_orientation("Rotate: 90\nOrientation confidence: 0.2"), 0
        )
        self.assertEqual(
            parse_orientation("Rotate: 180\nOrientation confidence: 5.0"), 180
        )

    def test_pnm_working_copy_rotation_fixtures(self):
        expected = {
            0: (2, 3, bytes((1, 2, 3, 4, 5, 6))),
            90: (3, 2, bytes((5, 3, 1, 6, 4, 2))),
            180: (2, 3, bytes((6, 5, 4, 3, 2, 1))),
            270: (3, 2, bytes((2, 4, 6, 1, 3, 5))),
        }
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.pgm"
            source_bytes = b"P5\n2 3\n255\n\x01\x02\x03\x04\x05\x06"
            source.write_bytes(source_bytes)
            for angle, (width, height, pixels) in expected.items():
                with self.subTest(angle=angle):
                    destination = Path(directory) / f"rotated-{angle}.pgm"
                    rotate_pnm(source, destination, angle)
                    image = read_pnm(destination)
                    self.assertEqual((image.width, image.height), (width, height))
                    self.assertEqual(image.pixels, pixels)
            self.assertEqual(source.read_bytes(), source_bytes)


class PipelineTests(unittest.TestCase):
    def run_pipeline(self, *, preprocess=True, auto_orientation=True):
        temporary = tempfile.TemporaryDirectory()
        commands = []

        def acquire(_device, _resolution, _mode, destination):
            Path(destination).write_bytes(PNM_FIXTURE)

        def run(args, _timeout):
            commands.append(args)
            if args[0] == "unpaper":
                Path(args[-1]).write_bytes(Path(args[-2]).read_bytes())
                return subprocess.CompletedProcess(args, 0, "", "")
            if "--psm" in args:
                return subprocess.CompletedProcess(
                    args, 0, "Rotate: 90\nOrientation confidence: 20.0\n", ""
                )
            return subprocess.CompletedProcess(args, 0, "Recognized text\n", "")

        pipeline = ScanPipeline(
            discover=lambda: (ScannerDevice("test:0", "Test scanner"),),
            acquire=acquire,
            run=run,
            work_directory=temporary.name,
        )
        options = ScanOptions("", 300, "Color", "eng", preprocess, auto_orientation)
        page = pipeline.scan(options)
        return temporary, page, commands

    def test_full_pipeline_preserves_original(self):
        temporary, page, commands = self.run_pipeline()
        try:
            self.assertEqual(Path(page.original_image_path).read_bytes(), PNM_FIXTURE)
            self.assertEqual(page.orientation, 90)
            self.assertEqual(page.resolution, 300)
            self.assertEqual(page.text, "Recognized text\n")
            self.assertEqual([command[0] for command in commands], ["tesseract", "unpaper", "tesseract"])
            self.assertIn("osd", commands[0])
            self.assertIn("300", commands[0])
            self.assertIn("300", commands[-1])
            oriented = next(Path(temporary.name).glob("*-oriented.pnm"))
            self.assertNotEqual(oriented.read_bytes(), PNM_FIXTURE)
        finally:
            temporary.cleanup()

    def test_disabling_preprocessing_skips_only_unpaper(self):
        temporary, page, commands = self.run_pipeline(preprocess=False)
        try:
            self.assertEqual(page.orientation, 90)
            self.assertNotIn("unpaper", [command[0] for command in commands])
            self.assertEqual(len(commands), 2)
        finally:
            temporary.cleanup()

    def test_disabling_orientation_skips_osd_and_sets_zero(self):
        temporary, page, commands = self.run_pipeline(auto_orientation=False)
        try:
            self.assertEqual(page.orientation, 0)
            self.assertFalse(any("--psm" in command for command in commands))
            self.assertIn("unpaper", [command[0] for command in commands])
        finally:
            temporary.cleanup()


if __name__ == "__main__":
    unittest.main()
