"""Runtime test vectors for the Phase 4 DSP harness.

Each function returns (left, right) channel lists for a given duration and
sample rate. All signals are deterministic — same inputs every run.

Test coverage matches the master prompt's required signal matrix:
    silence, DC, impulse, sine, noise, full-scale, stereo-asymmetric
"""

from __future__ import annotations

import math
import random

import tonegen


def _to_stereo(mono: list[float]) -> tuple[list[float], list[float]]:
    """Monophonic signal duplicated to both channels."""
    return (list(mono), list(mono))


def silence(sr: int, dur: float = 0.5) -> tuple[list[float], list[float]]:
    """Pure digital silence. Both channels zero."""
    n = int(sr * dur)
    return ([0.0] * n, [0.0] * n)


def positive_dc(sr: int, dur: float = 0.5, amp: float = 0.25) -> tuple[list[float], list[float]]:
    """Positive DC offset on both channels."""
    return _to_stereo([amp] * int(sr * dur))


def negative_dc(sr: int, dur: float = 0.5, amp: float = 0.15) -> tuple[list[float], list[float]]:
    """Negative DC offset on both channels."""
    return _to_stereo([-amp] * int(sr * dur))


def impulse(sr: int, dur: float = 0.5, amp: float = 0.9) -> tuple[list[float], list[float]]:
    """Single-sample impulse at 10% of the signal."""
    mono = tonegen.impulse(sr, dur, pos=0.1, amp=amp)
    return _to_stereo(mono)


def sine_1khz(sr: int, dur: float = 1.0, amp: float = 0.5) -> tuple[list[float], list[float]]:
    """1 kHz sine at -6 dBFS."""
    mono = tonegen.sine(sr, 1000.0, dur, amp=amp)
    return _to_stereo(mono)


def sine_low(sr: int, dur: float = 1.0, amp: float = 0.5) -> tuple[list[float], list[float]]:
    """40 Hz sine at -6 dBFS."""
    mono = tonegen.sine(sr, 40.0, dur, amp=amp)
    return _to_stereo(mono)


def sine_nyquist_margin(sr: int, dur: float = 1.0, amp: float = 0.5) -> tuple[list[float], list[float]]:
    """Sine at 90% of Nyquist (19.8k at 44.1k, 21.6k at 48k)."""
    freq = sr * 0.45
    mono = tonegen.sine(sr, freq, dur, amp=amp)
    return _to_stereo(mono)


def noise(sr: int, dur: float = 1.0, amp: float = 0.3, seed: int = 7) -> tuple[list[float], list[float]]:
    """Seeded uniform white noise."""
    mono = tonegen.noise(sr, dur, amp=amp, seed=seed)
    return _to_stereo(mono)


def full_scale_sine(sr: int, dur: float = 1.0) -> tuple[list[float], list[float]]:
    """1 kHz sine at 0 dBFS (amplitude 1.0)."""
    mono = tonegen.sine(sr, 1000.0, dur, amp=1.0)
    return _to_stereo(mono)


def over_full_scale(sr: int, dur: float = 1.0) -> tuple[list[float], list[float]]:
    """1 kHz sine at +6 dBFS (amplitude 2.0) — tests clipping behavior."""
    mono = tonegen.sine(sr, 1000.0, dur, amp=2.0)
    return _to_stereo(mono)


def stereo_asymmetric(sr: int, dur: float = 1.0) -> tuple[list[float], list[float]]:
    """Left-only 1 kHz sine, right channel silence."""
    left = tonegen.sine(sr, 1000.0, dur, amp=0.5)
    right = [0.0] * len(left)
    return (left, right)


def polarity_opposed(sr: int, dur: float = 1.0) -> tuple[list[float], list[float]]:
    """Left = +sine, Right = -sine (complete phase opposition)."""
    left = tonegen.sine(sr, 1000.0, dur, amp=0.5)
    right = [-v for v in left]
    return (left, right)


# -------------------------------------------------------------------
# Test matrix: every signal vector paired with its expected checks.
# Each entry: (name, generator_fn, checks)
#   checks = list of (check_name, kwargs) to run after processing
# -------------------------------------------------------------------

TEST_SIGNALS = [
    ("silence", silence, [
        ("is_finite", {}),
        ("peak_below", {"max_peak": 0.01}),
    ]),
    ("positive_dc", positive_dc, [
        ("is_finite", {}),
        ("dc_within", {"max_abs_dc": 0.5}),
    ]),
    ("negative_dc", negative_dc, [
        ("is_finite", {}),
        ("dc_within", {"max_abs_dc": 0.5}),
    ]),
    ("impulse", impulse, [
        ("is_finite", {}),
        ("peak_below", {"max_peak": 2.0}),
    ]),
    ("sine_1khz", sine_1khz, [
        ("is_finite", {}),
        ("thd_below", {"f0": 1000.0, "max_thd_pct": 50.0}),
    ]),
    ("sine_low", sine_low, [
        ("is_finite", {}),
    ]),
    ("sine_nyquist_margin", sine_nyquist_margin, [
        ("is_finite", {}),
    ]),
    ("noise", noise, [
        ("is_finite", {}),
        ("peak_below", {"max_peak": 2.0}),
    ]),
    ("full_scale_sine", full_scale_sine, [
        ("is_finite", {}),
        ("peak_below", {"max_peak": 2.0}),
    ]),
    ("over_full_scale", over_full_scale, [
        ("is_finite", {}),
        # Input is +6 dBFS (amp 2.0). Allow up to +6 dB of extra gain
        # before flagging runaway; catches real blowups, tolerates
        # normal saturation overshoot from drive stages.
        ("peak_below", {"max_peak": 4.0}),
    ]),
    ("stereo_asymmetric", stereo_asymmetric, [
        ("is_finite", {}),
        ("stereo_crosstalk_below", {"max_db": -20.0}),
    ]),
    ("polarity_opposed", polarity_opposed, [
        ("is_finite", {}),
    ]),
]

# Sample rates for the test matrix.
TEST_SAMPLE_RATES = [44100, 48000, 96000]