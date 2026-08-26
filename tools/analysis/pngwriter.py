"""Minimal PNG writer (stdlib zlib/struct) for analysis plots.

No external image library: rows are 8-bit grayscale or RGB, one filter byte
per scanline, zlib-compressed. Good enough for spectrograms and overlays.
"""

from __future__ import annotations

import struct
import zlib


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def write_png(path: str, width: int, height: int, rows: list[bytes], channels: int) -> None:
    """Write an 8-bit PNG. channels=1 for grayscale, 3 for RGB.

    rows must contain exactly height rows of width*channels bytes.
    """
    color_type = 0 if channels == 1 else 2
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    raw = b"".join(b"\x00" + row for row in rows)
    payload = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 6))
        + _chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(payload)


def heat(t: float) -> tuple[int, int, int]:
    """Perceptually ordered blue->cyan->green->yellow->red ramp, t in [0, 1]."""
    stops = [(16, 16, 96), (0, 110, 200), (0, 180, 120), (210, 210, 40), (220, 40, 20)]
    if t <= 0.0:
        return stops[0]
    if t >= 1.0:
        return stops[-1]
    pos = t * (len(stops) - 1)
    i = int(pos)
    f = pos - i
    c0, c1 = stops[i], stops[i + 1]
    return tuple(int(round(a + (b - a) * f)) for a, b in zip(c0, c1))


def _norm(v: float, vmin: float, vmax: float) -> float:
    span = vmax - vmin if vmax > vmin else 1.0
    t = (v - vmin) / span
    return 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)


def gray_rows(values: list[list[float]], vmin: float, vmax: float) -> list[bytes]:
    rows = []
    for row in values:
        rows.append(bytes(int(round(255.0 * _norm(v, vmin, vmax))) for v in row))
    return rows


def heat_rows(values: list[list[float]], vmin: float, vmax: float) -> list[bytes]:
    rows = []
    for row in values:
        out = bytearray()
        for v in row:
            out.extend(heat(_norm(v, vmin, vmax)))
        rows.append(bytes(out))
    return rows
