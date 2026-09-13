import subprocess
import unittest

from scanocr.dependencies import check_runtime_dependencies


class DependencyTests(unittest.TestCase):
    def check(self, missing=(), languages="eng\nfra\n", failures=()):
        def which(command):
            return None if command in missing else f"/usr/bin/{command}"

        def run(args, **_kwargs):
            command = args[0].rsplit("/", 1)[-1]
            if command in failures:
                return subprocess.CompletedProcess(args, 1, "", "failed")
            if "--list-langs" in args:
                return subprocess.CompletedProcess(
                    args, 0, f"List of available languages (2):\n{languages}", ""
                )
            return subprocess.CompletedProcess(args, 0, "version", "")

        return check_runtime_dependencies(which=which, run=run)

    def test_all_required_capabilities_present(self):
        result = self.check()
        self.assertTrue(result.ready)
        self.assertEqual(result.tesseract_languages, ("eng", "fra"))

    def test_each_required_binary_can_be_reported_missing(self):
        for command in ("scanimage", "tesseract", "unpaper"):
            with self.subTest(command=command):
                result = self.check(missing=(command,))
                self.assertIn((command, "not-found"), [(p.component, p.reason) for p in result.problems])

    def test_multiple_missing_components_are_aggregated(self):
        result = self.check(missing=("scanimage", "unpaper"))
        self.assertEqual(
            [(p.component, p.reason) for p in result.problems],
            [("scanimage", "not-found"), ("unpaper", "not-found")],
        )

    def test_missing_english_language_is_fatal(self):
        result = self.check(languages="fra\ndeu\n")
        self.assertFalse(result.ready)
        self.assertIn(("eng", "not-available"), [(p.component, p.reason) for p in result.problems])

    def test_missing_optional_cups_does_not_fail_startup(self):
        result = self.check(missing=("lp",))
        self.assertTrue(result.ready)
        self.assertFalse(result.cups_available)


if __name__ == "__main__":
    unittest.main()
