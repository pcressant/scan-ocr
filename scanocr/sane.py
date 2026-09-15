"""Small SANE/scanimage adapter used by the real acquisition pipeline."""

from __future__ import annotations

from dataclasses import dataclass
import re
import subprocess


class SaneError(RuntimeError):
    pass


@dataclass(frozen=True)
class ScannerDevice:
    device_id: str
    name: str


@dataclass(frozen=True)
class ScannerCapabilities:
    resolutions: tuple[int, ...]
    modes: tuple[str, ...]


def _run_text(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def discover_scanners(run=_run_text) -> tuple[ScannerDevice, ...]:
    result = run(
        ["scanimage", "--formatted-device-list=%d\t%v %m\n"],
        timeout=30,
    )
    if result.returncode != 0:
        raise SaneError(result.stderr.strip() or "scanimage could not list scanners")
    devices = []
    for line in result.stdout.splitlines():
        device_id, separator, description = line.partition("\t")
        if device_id.strip():
            devices.append(
                ScannerDevice(
                    device_id=device_id.strip(),
                    name=description.strip() if separator and description.strip() else device_id.strip(),
                )
            )
    return tuple(devices)


def select_scanner(
    devices: tuple[ScannerDevice, ...], preferred_device: str
) -> ScannerDevice | None:
    """Resolve a preferred scanner or the sole session scanner."""

    for device in devices:
        if device.device_id == preferred_device:
            return device
    return devices[0] if len(devices) == 1 else None


def _parse_resolutions(help_text: str) -> tuple[int, ...]:
    line = next(
        (line for line in help_text.splitlines() if re.search(r"--resolution\b", line)),
        "",
    )
    range_match = re.search(r"(\d+)\s*\.\.\s*(\d+)", line)
    if range_match:
        low, high = (int(value) for value in range_match.groups())
        common = (75, 100, 150, 200, 300, 400, 600, 1200)
        ranged = tuple(value for value in common if low <= value <= high)
        return ranged or (low, high)
    return tuple(sorted({int(value) for value in re.findall(r"\d+", line)}))


def _parse_modes(help_text: str) -> tuple[str, ...]:
    line = next((line for line in help_text.splitlines() if re.search(r"--mode\b", line)), "")
    if not line:
        return ()
    candidates = []
    for mode in ("Color", "Gray", "Grayscale", "Lineart", "Black & White"):
        if re.search(rf"(?<![A-Za-z]){re.escape(mode)}(?![A-Za-z])", line, re.IGNORECASE):
            candidates.append(mode)
    return tuple(dict.fromkeys(candidates))


def scanner_capabilities(device_id: str, run=_run_text) -> ScannerCapabilities:
    result = run(["scanimage", "--help", "--device-name", device_id], timeout=30)
    if result.returncode != 0:
        raise SaneError(result.stderr.strip() or "scanimage could not query scanner options")
    resolutions = _parse_resolutions(result.stdout)
    modes = _parse_modes(result.stdout)
    return ScannerCapabilities(
        resolutions=resolutions or (300,),
        modes=modes or ("Color", "Gray", "Lineart"),
    )


def acquire_page(
    device_id: str,
    resolution: int,
    mode: str,
    destination: str,
    *,
    timeout: int = 300,
    run=subprocess.run,
) -> None:
    """Acquire one flatbed page as PNM while preserving the raw command output."""

    with open(destination, "wb") as output:
        try:
            result = run(
                [
                    "scanimage",
                    "--device-name",
                    device_id,
                    "--resolution",
                    str(resolution),
                    "--mode",
                    mode,
                    "--format",
                    "pnm",
                ],
                stdout=output,
                stderr=subprocess.PIPE,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise SaneError(str(error)) from error
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise SaneError(message or "scanimage failed")
