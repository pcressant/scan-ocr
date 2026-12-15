"""The optional Orca extension must be installable without the repository."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

import scanocr

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "scripts" / "install-orca-extension.sh"
EXTENSION = ROOT / "orca-extension" / "scanocr"


def archive_builder():
    path = ROOT / "scripts" / "build-orca-extension-archive.py"
    spec = importlib.util.spec_from_file_location("build_orca_extension_archive", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InstallerRunner:
    """Runs the installer with a stand-in orca and a private data directory."""

    def __init__(self, test: unittest.TestCase, work: Path):
        bash = shutil.which("bash")
        shell = shutil.which("sh")
        if bash is None or shell is None:
            test.skipTest("bash is not installed")
        self.bash = bash
        self.data_home = work / "data"
        self.calls = work / "orca-calls"
        stand_ins = work / "stand-ins"
        stand_ins.mkdir()
        orca = stand_ins / "orca"
        orca.write_text(f'#!{shell}\necho "$@" >> "{self.calls}"\n', encoding="utf-8")
        orca.chmod(0o755)
        self.environment = {
            **os.environ,
            "PATH": f"{stand_ins}{os.pathsep}{os.environ.get('PATH', '')}",
            "XDG_DATA_HOME": str(self.data_home),
        }
        self.environment.pop("SCANOCR_ORCA_EXTENSION_DIR", None)

    def run(self, installer: Path) -> Path:
        result = subprocess.run(
            [self.bash, str(installer)], env=self.environment,
            capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            raise AssertionError(result.stdout + result.stderr)
        return self.data_home / "orca" / "extensions" / "scanocr"


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.work = Path(self.directory.name)
        self.prefix = f"scanocr-orca-extension-{scanocr.__version__}"

    def build(self, name: str = "dist") -> Path:
        return archive_builder().build(self.work / name)

    def test_it_is_named_after_the_version(self):
        self.assertEqual(self.build().name, f"{self.prefix}.tar.gz")

    def test_it_holds_the_extension_its_catalogs_and_the_installer(self):
        with tarfile.open(self.build()) as archive:
            names = set(archive.getnames())
            modes = {member.name: member.mode for member in archive.getmembers()}
        expected = {
            f"{self.prefix}/orca-extension/scanocr/__init__.py",
            f"{self.prefix}/scripts/install-orca-extension.sh",
            f"{self.prefix}/LICENSE",
        } | {
            f"{self.prefix}/{catalog.relative_to(ROOT).as_posix()}"
            for catalog in EXTENSION.glob("locale/*/LC_MESSAGES/scanocr.mo")
        }
        self.assertIn(f"{self.prefix}/orca-extension/scanocr/locale/fr/LC_MESSAGES/scanocr.mo",
                      expected)
        self.assertEqual(names, expected)
        self.assertEqual(modes[f"{self.prefix}/scripts/install-orca-extension.sh"], 0o755)
        self.assertEqual(modes[f"{self.prefix}/orca-extension/scanocr/__init__.py"], 0o644)

    def test_it_is_reproducible(self):
        self.assertEqual(self.build("first").read_bytes(), self.build("second").read_bytes())

    def test_its_installer_installs_and_approves_the_extension(self):
        extracted = self.work / "extracted"
        with tarfile.open(self.build()) as archive:
            archive.extractall(extracted, filter="data")
        runner = InstallerRunner(self, self.work)
        destination = runner.run(extracted / self.prefix / "scripts" / "install-orca-extension.sh")
        self.assertEqual(
            (destination / "__init__.py").read_bytes(), (EXTENSION / "__init__.py").read_bytes()
        )
        self.assertTrue((destination / "locale/fr/LC_MESSAGES/scanocr.mo").is_file())
        self.assertEqual(runner.calls.read_text().split(), ["--approve-extension", "scanocr"])


class PackagedInstallerTests(unittest.TestCase):
    """A package installs the helper in bin and the extension in share/scanocr."""

    def test_the_helper_finds_the_extension_under_its_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            prefix = work / "prefix"
            helper = prefix / "bin" / "scanocr-install-orca-extension"
            helper.parent.mkdir(parents=True)
            shutil.copy(INSTALLER, helper)
            shared = prefix / "share" / "scanocr" / "orca-extension" / "scanocr"
            shared.mkdir(parents=True)
            shutil.copy(EXTENSION / "__init__.py", shared)
            runner = InstallerRunner(self, work)
            destination = runner.run(helper)
            self.assertTrue((destination / "__init__.py").is_file())
            self.assertEqual(runner.calls.read_text().split(), ["--approve-extension", "scanocr"])

    def test_every_package_ships_the_extension_and_its_helper(self):
        for recipe in ("package.nix", "packaging/arch/PKGBUILD"):
            text = (ROOT / recipe).read_text(encoding="utf-8")
            with self.subTest(recipe=recipe):
                self.assertIn("share/scanocr/orca-extension/scanocr", text.replace("$_pkgname", "scanocr"))
                self.assertIn("orca-extension/scanocr/locale/*/LC_MESSAGES/scanocr.mo", text)
                self.assertIn("bin/scanocr-install-orca-extension", text)

    def test_the_release_publishes_the_archive(self):
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/build-orca-extension-archive.py dist", workflow)


if __name__ == "__main__":
    unittest.main()
