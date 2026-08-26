"""Test-signal generation for the analysis workbench — stdlib only."""

from __future__ import annotations

import math
import random


def sine(
    sr: int,
    freq: float,
    dur: float,
    amp: float = 0.5,
    phase: float = 0.0,
    harmonics: tuple[tuple[int, float], ...] = (),
) -> list[float]:
    """Sine tone, optionally with (harmonic_number, amplitude) overtones."""
    n = int(sr * dur)
    out = []
    for i in range(n):
        t = 2.0 * math.pi * i / sr
        v = amp * math.sin(freq * t + phase)
        for k, a in harmonics:
            v += a * math.sin(k * freq * t)
        out.append(v)
    return out


def sweep(sr: int, f0: float, f1: float, dur: float, amp: float = 0.5, log: bool = True) -> list[float]:
    """Logarithmic (or linear) sine sweep from f0 to f1 Hz."""
    n = int(sr * dur)
    out = []
    phase = 0.0
    for i in range(n):
        f = f0 * (f1 / f0) ** (i / n) if log else f0 + (f1 - f0) * (i / n)
        phase += 2.0 * math.pi * f / sr
        out.append(amp * math.sin(phase))
    return out


def impulse(sr: int, dur: float, pos: float = 0.1, amp: float = 0.9) -> list[float]:
    """A single sample impulse at fraction pos of the duration."""
    n = int(sr * dur)
    out = [0.0] * n
    out[min(n - 1, int(pos * n))] = amp
    return out


def noise(sr: int, dur: float, amp: float = 0.3, seed: int = 7) -> list[float]:
    """Uniform white noise (seeded for reproducibility)."""
    rng = random.Random(seed)
    n = int(sr * dur)
    return [rng.uniform(-amp, amp) for _ in range(n)]


def two_tone(
    sr: int,
    f1: float,
    f2: float,
    dur: float,
    amp1: float = 0.5,
    amp2: float = 0.125,
) -> list[float]:
    """Two-tone test signal for IMD measurement (SMPTE: 4:1 ratio default)."""
    n = int(sr * dur)
    out = []
    for i in range(n):
        t = 2.0 * math.pi * i / sr
        v = amp1 * math.sin(f1 * t) + amp2 * math.sin(f2 * t)
        out.append(v)
    return out
