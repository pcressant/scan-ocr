"""Minimal binary PNM rotation, avoiding another external image command."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct
import zlib

# One byte of PBM data expanded to eight 0/1 samples, most significant bit first.
_PBM_BITS = tuple(bytes((value >> (7 - bit)) & 1 for bit in range(8)) for value in range(256))
# PBM uses 1 for black; display and PNG grayscale use 0 for black.
_PBM_TO_GRAY = bytes((255, 0)) + bytes(254)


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
        pixels = b"".join(
            b"".join(map(_PBM_BITS.__getitem__, payload[start : start + row_size]))[:width]
            for start in range(0, len(payload), row_size)
        )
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
    write_pnm(rotate_image(image, degrees), destination)


def rotate_image(image: PnmImage, degrees: int) -> PnmImage:
    """Return a copy rotated clockwise, working on one sample plane at a time."""

    if degrees not in (0, 90, 180, 270):
        raise ValueError(f"Unsupported orientation: {degrees}")
    if degrees == 0:
        return image
    old = image.pixels
    size = image.pixel_size
    width, height = image.width, image.height
    pixels = bytearray(len(old))
    for offset in range(size):
        plane = old[offset::size]
        if degrees == 180:
            rotated = plane[::-1]
        elif degrees == 90:
            rotated = b"".join(plane[column::width][::-1] for column in range(width))
        else:
            rotated = b"".join(
                plane[column::width] for column in range(width - 1, -1, -1)
            )
        pixels[offset::size] = rotated
    if degrees != 180:
        width, height = height, width
    return PnmImage(image.magic, width, height, image.max_value, size, bytes(pixels))


def to_display_samples(image: PnmImage) -> tuple[int, bytes]:
    """Return ``(channels, samples)`` with one byte per sample, 255 meaning white."""

    if image.magic == b"P4":
        return 1, image.pixels.translate(_PBM_TO_GRAY)
    channels = 3 if image.magic == b"P6" else 1
    max_value = image.max_value or 255
    if max_value > 255:
        if max_value == 65535:
            return channels, image.pixels[0::2]
        return channels, bytes(
            min(255, ((high << 8) | low) * 255 // max_value)
            for high, low in zip(image.pixels[0::2], image.pixels[1::2])
        )
    if max_value != 255:
        table = bytes(min(255, round(value * 255 / max_value)) for value in range(256))
        return channels, image.pixels.translate(table)
    return channels, image.pixels


def whitened(image: PnmImage, white_point: float) -> PnmImage:
    """Return a copy whose paper background is pure white.

    Samples at or above ``white_point`` of the maximum become white and the rest
    are stretched over the full range, so page text stays dark while the paper
    tint disappears. A bilevel image already has a pure background and is
    returned unchanged, which also keeps its one-byte-per-pixel PBM polarity out
    of the display polarity used here. Deeper samples come back at eight bits,
    as the PNG encoder already does for an unusual maximum.
    """

    if white_point >= 1.0 or image.magic == b"P4":
        return image
    channels, samples = to_display_samples(image)
    threshold = max(1, round(255 * white_point))
    table = bytes(min(255, value * 255 // threshold) for value in range(256))
    return PnmImage(
        image.magic, image.width, image.height, 255, channels, samples.translate(table)
    )


def encode_png(image: PnmImage) -> bytes:
    """Encode a PNM image as PNG, keeping 16-bit samples when present."""

    if image.magic == b"P4":
        channels, samples = to_display_samples(image)
        depth = 8
    else:
        channels = 3 if image.magic == b"P6" else 1
        max_value = image.max_value or 255
        if max_value in (255, 65535):
            samples = image.pixels
            depth = 16 if max_value == 65535 else 8
        else:
            channels, samples = to_display_samples(image)
            depth = 8
    row_size = image.width * channels * (depth // 8)
    raw = b"".join(
        b"\x00" + samples[start : start + row_size]
        for start in range(0, len(samples), row_size)
    )
    color_type = 2 if channels == 3 else 0
    header = struct.pack(">IIBBBBB", image.width, image.height, depth, color_type, 0, 0, 0)
    return b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            _png_chunk(b"IHDR", header),
            _png_chunk(b"IDAT", zlib.compress(raw, 6)),
            _png_chunk(b"IEND", b""),
        )
    )


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )
