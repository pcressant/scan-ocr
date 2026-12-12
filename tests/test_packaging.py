"""The packaging metadata must keep describing the application it installs."""

import ast
import configparser
from pathlib import Path
import re
import shutil
import subprocess
import tomllib
import unittest
import xml.etree.ElementTree as ElementTree

import scanocr
from scanocr import APPLICATION_ID
from scanocr.settings import WHITE_POINTS, AppSettings, SCHEMA_ID

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "scanocr" / "data" / "io.github.pcressant.ScanOCR.gschema.xml"
DESKTOP = ROOT / "scanocr" / "data" / f"{APPLICATION_ID}.desktop"
ICONS = ROOT / "scanocr" / "data" / "icons"
METAINFO = ROOT / "scanocr" / "data" / f"{APPLICATION_ID}.metainfo.xml"


def pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


class VersionTests(unittest.TestCase):
    def test_the_package_states_a_release_version(self):
        self.assertRegex(scanocr.__version__, r"^\d+\.\d+\.\d+$")

    def test_packaging_reads_that_same_version(self):
        self.assertEqual(
            pyproject()["tool"]["setuptools"]["dynamic"]["version"]["attr"],
            "scanocr.__version__",
        )
        self.assertIn("version", pyproject()["project"]["dynamic"])

    def test_the_version_is_readable_without_importing_the_package(self):
        # setuptools reads the attribute statically while the module has no
        # side effect; falling back to importing it would require GTK.
        source = (ROOT / "scanocr" / "__init__.py").read_text(encoding="utf-8")
        statements = ast.parse(source).body
        self.assertFalse(
            [node for node in statements if isinstance(node, (ast.Import, ast.ImportFrom))]
        )
        match = re.search(r'^__version__ = "([^"]+)"$', source, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), scanocr.__version__)

    def test_the_nix_package_reads_the_version_from_the_package(self):
        derivation = (ROOT / "package.nix").read_text(encoding="utf-8")
        self.assertIn("./scanocr/__init__.py", derivation)
        self.assertNotIn(f'version = "{scanocr.__version__}"', derivation)


class ProjectMetadataTests(unittest.TestCase):
    def setUp(self):
        self.project = pyproject()["project"]
        self.setuptools = pyproject()["tool"]["setuptools"]

    def test_the_console_script_starts_the_application(self):
        self.assertEqual(self.project["scripts"], {"scanocr": "scanocr.app:main"})

    def test_the_licence_is_declared_and_shipped(self):
        self.assertEqual(self.project["license"], "GPL-3.0-or-later")
        self.assertEqual(self.project["license-files"], ["LICENSE"])
        self.assertTrue((ROOT / "LICENSE").is_file())

    def test_only_the_application_package_is_installed(self):
        self.assertEqual(self.setuptools["packages"], ["scanocr"])

    def test_the_settings_schema_is_installed_with_the_package(self):
        patterns = self.setuptools["package-data"]["scanocr"]
        self.assertIn("data/*.gschema.xml", patterns)
        self.assertIn("data/*.desktop", patterns)

    def test_python_and_pygobject_requirements_are_stated(self):
        self.assertTrue(self.project["requires-python"].startswith(">="))
        self.assertTrue(
            any(name.lower().startswith("pygobject") for name in self.project["dependencies"])
        )


class SchemaTests(unittest.TestCase):
    def schema_keys(self) -> list[str]:
        schema = ElementTree.parse(SCHEMA).getroot().find("schema")
        self.assertEqual(schema.get("id"), SCHEMA_ID)
        return [key.get("name") for key in schema.findall("key")]

    def test_the_dconf_path_survives_the_application_id_change(self):
        # Preferences saved before the io.github id live under this path.
        schema = ElementTree.parse(SCHEMA).getroot().find("schema")
        self.assertEqual(schema.get("path"), "/org/scanocr/ScanOCR/")

    def test_every_schema_key_is_reachable_through_the_settings(self):
        for key in self.schema_keys():
            with self.subTest(key=key):
                self.assertIsInstance(
                    getattr(AppSettings, key.replace("-", "_"), None), property
                )

    def test_the_whitening_levels_are_declared_in_the_schema(self):
        # A typo in a choice would otherwise make the write fail silently.
        schema = ElementTree.parse(SCHEMA).getroot().find("schema")
        key = next(
            item for item in schema.findall("key")
            if item.get("name") == "background-whitening"
        )
        choices = [choice.get("value") for choice in key.find("choices")]
        self.assertEqual(choices, ["off", "light", "strong"])
        self.assertEqual(key.find("default").text, "'off'")
        self.assertEqual(sorted(choices), sorted(WHITE_POINTS))

    def test_every_settings_property_is_backed_by_a_schema_key(self):
        keys = {key.replace("-", "_") for key in self.schema_keys()}
        properties = {
            name
            for name, value in vars(AppSettings).items()
            if isinstance(value, property)
        }
        self.assertEqual(properties - keys, set())


class DesktopEntryTests(unittest.TestCase):
    def setUp(self):
        # Values legitimately contain ";", so inline comments stay disabled.
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read(DESKTOP, encoding="utf-8")
        self.entry = parser["Desktop Entry"]

    def test_the_file_is_named_after_the_application_id(self):
        # GNOME Shell matches the Wayland app id against this file name.
        self.assertTrue(DESKTOP.is_file())
        self.assertEqual(DESKTOP.stem, APPLICATION_ID)

    def test_it_launches_the_installed_console_script_with_a_file(self):
        self.assertEqual(self.entry["Type"], "Application")
        self.assertEqual(self.entry["Exec"], "scanocr %f")
        self.assertEqual(self.entry["Terminal"], "false")
        self.assertEqual(self.entry["Name"], "ScanOCR")

    def test_it_offers_itself_for_pdf_documents(self):
        self.assertIn("application/pdf", self.entry["MimeType"].split(";"))

    def test_list_values_are_terminated_by_a_semicolon(self):
        for key in ("Categories", "MimeType", "Keywords", "Keywords[fr]"):
            with self.subTest(key=key):
                self.assertTrue(self.entry[key].endswith(";"))

    def test_the_additional_category_is_paired_with_a_main_one(self):
        categories = self.entry["Categories"].split(";")
        self.assertIn("Scanning", categories)
        self.assertIn("Graphics", categories)

    def test_the_window_class_matches_the_program_name(self):
        from scanocr import APPLICATION_NAME

        self.assertEqual(self.entry["StartupWMClass"], APPLICATION_NAME)

    def test_the_entry_is_translated_into_french(self):
        for key in ("Comment", "GenericName", "Keywords"):
            with self.subTest(key=key):
                self.assertIn(f"{key}[fr]", self.entry)
                self.assertNotEqual(self.entry[f"{key}[fr]"], self.entry[key])

    def test_it_names_the_icon_after_the_application_id(self):
        self.assertEqual(self.entry["Icon"], APPLICATION_ID)

    def test_the_named_icons_are_valid_svg_files(self):
        for name in (APPLICATION_ID, f"{APPLICATION_ID}-symbolic"):
            with self.subTest(icon=name):
                root = ElementTree.parse(ICONS / f"{name}.svg").getroot()
                self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")

    def test_the_packages_install_both_icons(self):
        for recipe in ("package.nix", "packaging/arch/PKGBUILD"):
            text = (ROOT / recipe).read_text(encoding="utf-8")
            with self.subTest(recipe=recipe):
                self.assertIn("hicolor/scalable/apps", text)
                self.assertIn("hicolor/symbolic/apps", text)

    def test_the_entry_passes_the_freedesktop_validator(self):
        validator = shutil.which("desktop-file-validate")
        if validator is None:
            self.skipTest("desktop-file-validate is not installed")
        result = subprocess.run(
            [validator, str(DESKTOP)], capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()


class MetainfoTests(unittest.TestCase):
    def setUp(self):
        self.root = ElementTree.parse(METAINFO).getroot()

    def test_it_describes_the_application_id_and_its_desktop_entry(self):
        self.assertEqual(self.root.findtext("id"), APPLICATION_ID)
        self.assertEqual(self.root.findtext("launchable"), DESKTOP.name)

    def test_its_license_matches_the_project(self):
        self.assertEqual(
            self.root.findtext("project_license"), pyproject()["project"]["license"]
        )

    def test_the_latest_release_is_not_newer_than_the_package(self):
        def as_tuple(text: str) -> tuple[int, ...]:
            return tuple(int(part) for part in text.split("."))

        latest = self.root.find("releases/release").get("version")
        self.assertLessEqual(as_tuple(latest), as_tuple(scanocr.__version__))

    def test_every_screenshot_exists_in_the_repository(self):
        prefix = "https://raw.githubusercontent.com/pcressant/scan-ocr/main/"
        images = self.root.findall("screenshots/screenshot/image")
        self.assertTrue(images)
        for image in images:
            with self.subTest(image=image.text):
                self.assertTrue(image.text.startswith(prefix))
                self.assertTrue((ROOT / image.text.removeprefix(prefix)).is_file())

    def test_the_packages_install_it(self):
        for recipe in ("package.nix", "packaging/arch/PKGBUILD"):
            with self.subTest(recipe=recipe):
                self.assertIn("share/metainfo", (ROOT / recipe).read_text(encoding="utf-8"))

    def test_it_passes_the_appstream_validator(self):
        validator = shutil.which("appstreamcli")
        if validator is None:
            self.skipTest("appstreamcli is not installed")
        result = subprocess.run(
            [validator, "validate", "--no-net", str(METAINFO)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class CairoBindingTests(unittest.TestCase):
    """Printing loads the Python cairo binding through gi.require_foreign."""

    def test_every_package_declares_the_python_cairo_binding(self):
        self.assertIn('gi.require_foreign("cairo")',
                      (ROOT / "scanocr" / "printing.py").read_text(encoding="utf-8"))
        self.assertIn("pycairo", " ".join(pyproject()["project"]["dependencies"]))
        self.assertIn("'python-cairo'",
                      (ROOT / "packaging" / "arch" / "PKGBUILD").read_text(encoding="utf-8"))
        self.assertIn("pythonPackages.pycairo",
                      (ROOT / "package.nix").read_text(encoding="utf-8"))
