"""The packaging metadata must keep describing the application it installs."""

import ast
from pathlib import Path
import re
import tomllib
import unittest
import xml.etree.ElementTree as ElementTree

import scanocr
from scanocr.settings import AppSettings, SCHEMA_ID

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "scanocr" / "data" / "org.scanocr.ScanOCR.gschema.xml"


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

    def test_the_flake_reads_the_version_from_the_package(self):
        flake = (ROOT / "flake.nix").read_text(encoding="utf-8")
        self.assertIn("./scanocr/__init__.py", flake)
        self.assertNotIn(f'version = "{scanocr.__version__}"', flake)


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

    def test_every_schema_key_is_reachable_through_the_settings(self):
        for key in self.schema_keys():
            with self.subTest(key=key):
                self.assertIsInstance(
                    getattr(AppSettings, key.replace("-", "_"), None), property
                )

    def test_every_settings_property_is_backed_by_a_schema_key(self):
        keys = {key.replace("-", "_") for key in self.schema_keys()}
        properties = {
            name
            for name, value in vars(AppSettings).items()
            if isinstance(value, property)
        }
        self.assertEqual(properties - keys, set())


if __name__ == "__main__":
    unittest.main()
