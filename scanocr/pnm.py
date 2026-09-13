"""Minimal binary PNM rotation, avoiding another external image command."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


class PnmError(ValueError):
    pass


@dataclass(frozen=True)
class PnmImage:
    magic: bytes
    width: int
    height: int
    max_value: int | None
    pixel_size: int
    pixels: bytes


def _tokens(data: bytes, count: int) -> tuple[list[bytes], int]:
    tokens: list[bytes] = []
    index = 0
    while len(tokens) < count:
        while index < len(data) and chr(data[index]).isspace():
            index += 1
        if index < len(data) and data[index] == ord("#"):
            while index < len(data) and data[index] not in b"\r\n":
                index += 1
            continue
        start = index
        while index < len(data) and not chr(data[index]).isspace() and data[index] != ord("#"):
            index += 1
        if start == index:
            raise PnmError("Invalid PNM header")
        tokens.append(data[start:index])
    if index >= len(data) or not chr(data[index]).isspace():
        raise PnmError("PNM pixel data is missing")
    return tokens, index + 1


def read_pnm(path: str | Path) -> PnmImage:
    data = Path(path).read_bytes()
    if not data.startswith((b"P4", b"P5", b"P6")):
        raise PnmError("Only binary PBM, PGM, and PPM images are supported")
    magic = data[:2]
    header_count = 2 if magic == b"P4" else 3
    values, offset = _tokens(data[2:], header_count)
    offset += 2
    width, height = int(values[0]), int(values[1])
    max_value = None if magic == b"P4" else int(values[2])
    if width <= 0 or height <= 0:
        raise PnmError("Invalid PNM dimensions")
    payload = data[offset:]
    if magic == b"P4":
        row_size = (width + 7) // 8
        if len(payload) != row_size * height:
            raise PnmError("Invalid PBM pixel data length")
        pixels = bytearray(width * height)
        for y in range(height):
            row = payload[y * row_size : (y + 1) * row_size]
            for x in range(width):
                pixels[y * width + x] = (row[x // 8] >> (7 - x % 8)) & 1
        pixel_size = 1
    else:
        channels = 3 if magic == b"P6" else 1
        sample_size = 2 if max_value is not None and max_value > 255 else 1
        pixel_size = channels * sample_size
        if len(payload) != width * height * pixel_size:
            raise PnmError("Invalid PNM pixel data length")
        pixels = payload
    return PnmImage(magic, width, height, max_value, pixel_size, bytes(pixels))


def write_pnm(image: PnmImage, path: str | Path) -> None:
    if image.magic == b"P4":
        rows = []
        for y in range(image.height):
            row = bytearray((image.width + 7) // 8)
            for x in range(image.width):
                if image.pixels[y * image.width + x]:
                    row[x // 8] |= 1 << (7 - x % 8)
            rows.append(bytes(row))
        payload = b"".join(rows)
        header = f"P4\n{image.width} {image.height}\n".encode()
    else:
        payload = image.pixels
        header = f"{image.magic.decode()}\n{image.width} {image.height}\n{image.max_value}\n".encode()
    Path(path).write_bytes(header + payload)


def rotate_pnm(source: str | Path, destination: str | Path, degrees: int) -> None:
    """Rotate clockwise by one of ScanOCR's four orientation values."""

    if degrees not in (0, 90, 180, 270):
        raise ValueError(f"Unsupported orientation: {degrees}")
    image = read_pnm(source)
    if degrees == 0:
        Path(destination).write_bytes(Path(source).read_bytes())
        return
    old = image.pixels
    size = image.pixel_size
    if degrees == 180:
        width, height = image.width, image.height
        pixels = bytearray(len(old))
        for destination_index, source_index in enumerate(
            range(image.width * image.height - 1, -1, -1)
        ):
            pixels[destination_index * size : (destination_index + 1) * size] = old[
                source_index * size : (source_index + 1) * size
            ]
    elif degrees == 90:
        width, height = image.height, image.width
        pixels = bytearray(len(old))
        for y in range(height):
            for x in range(width):
                source_index = (image.height - 1 - x) * image.width + y
                destination_index = y * width + x
                pixels[destination_index * size : (destination_index + 1) * size] = old[
                    source_index * size : (source_index + 1) * size
                ]
    else:
        width, height = image.height, image.width
        pixels = bytearray(len(old))
        for y in range(height):
            for x in range(width):
                source_index = x * image.width + (image.width - 1 - y)
                destination_index = y * width + x
                pixels[destination_index * size : (destination_index + 1) * size] = old[
                    source_index * size : (source_index + 1) * size
                ]
    write_pnm(
        PnmImage(image.magic, width, height, image.max_value, size, bytes(pixels)),
        destination,
    )
