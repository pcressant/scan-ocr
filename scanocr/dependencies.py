"""Runtime capability checks for ScanOCR's external tools."""

from __future__ import annotations

from dataclasses import dataclass
import shutil
import subprocess
from typing import Callable, Sequence


@dataclass(frozen=True)
class DependencyProblem:
    component: str
    reason: str


@dataclass(frozen=True)
class RuntimeCapabilities:
    problems: tuple[DependencyProblem, ...]
    tesseract_languages: tuple[str, ...]
    cups_available: bool
    pdf_import_available: bool = False

    @property
    def ready(self) -> bool:
        return not self.problems


def parse_tesseract_languages(output: str) -> tuple[str, ...]:
    """Parse ``tesseract --list-langs`` without depending on its locale."""

    languages = []
    for line in output.splitlines():
        value = line.strip()
        if value and " " not in value and not value.endswith(":"):
            languages.append(value)
    return tuple(sorted(set(languages)))


def check_runtime_dependencies(
    *,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> RuntimeCapabilities:
    """Report every required failure and optional CUPS availability at once."""

    problems: list[DependencyProblem] = []
    paths: dict[str, str] = {}
    for command in ("scanimage", "tesseract", "unpaper"):
        path = which(command)
        if path is None:
            problems.append(DependencyProblem(command, "not-found"))
        else:
            paths[command] = path

    version_args: dict[str, Sequence[str]] = {
        "scanimage": ("--version",),
        "tesseract": ("--version",),
        "unpaper": ("--version",),
    }
    for command, path in paths.items():
        try:
            result = run(
                [path, *version_args[command]],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            problems.append(DependencyProblem(command, "not-invokable"))
            continue
        if result.returncode != 0:
            problems.append(DependencyProblem(command, "not-invokable"))

    languages: tuple[str, ...] = ()
    if "tesseract" in paths and not any(
        item.component == "tesseract" for item in problems
    ):
        try:
            result = run(
                [paths["tesseract"], "--list-langs"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            result = None
        if result is None or result.returncode != 0:
            problems.append(DependencyProblem("tesseract-languages", "not-queryable"))
        else:
            languages = parse_tesseract_languages(result.stdout)
            if "eng" not in languages:
                problems.append(DependencyProblem("eng", "not-available"))

    return RuntimeCapabilities(
        problems=tuple(problems),
        tesseract_languages=languages,
        cups_available=which("lp") is not None,
        pdf_import_available=all(which(command) is not None for command in ("pdfinfo", "pdftoppm")),
    )
