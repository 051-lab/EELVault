"""WAV reading/writing for the analysis workbench — stdlib only.

Convention: samples are floats in [-1.0, 1.0]. Channels are returned as
separate lists so multi-channel files are trivial to handle.
"""

from __future__ import annotations

import array
import wave
from pathlib import Path


def read_wav(path: str | Path) -> tuple[int, list[list[float]]]:
    """Read a WAV file. Returns (sample_rate, channels).

    Supported sample widths: 1 (8-bit unsigned), 2 (16-bit LE), 4 (32-bit LE).
    """
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        nch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(w.getnframes())

    if sw == 1:
        vals: list[float] = [(v - 128.0) / 128.0 for v in array.array("B", raw)]
    elif sw == 2:
        vals = [v / 32768.0 for v in array.array("h", raw)]
    elif sw == 4:
        vals = [v / 2147483648.0 for v in array.array("i", raw)]
    else:
        raise ValueError(f"unsupported sample width: {sw} bytes")

    return sr, [vals[i::nch] for i in range(nch)]


def write_wav(
    path: str | Path, sr: int, channels: list[list[float]], bit_depth: int = 16
) -> None:
    """Write a WAV file (16-bit PCM, mono or stereo). Samples clamp to [-1, 1].

    Note: bytes are written in native endianness; this is little-endian on
    every supported platform in practice.
    """
    if bit_depth != 16:
        raise ValueError(f"unsupported bit depth: {bit_depth}")
    nch = len(channels)
    n = len(channels[0])
    out = array.array("h")
    for i in range(n):
        for ch in channels:
            v = max(-1.0, min(1.0, ch[i]))
            out.append(int(round(v * 32767.0)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(nch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(out.tobytes())
