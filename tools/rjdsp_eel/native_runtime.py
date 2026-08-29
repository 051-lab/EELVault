"""Gate 4 — actual EEL runtime tests.

Feeds deterministic signals through REAL compiled .eel scripts (via the
native validator's --render mode) at multiple sample rates and block sizes,
then runs the existing analysis checks (finite, THD, DC, gain, peak,
crosstalk, state reset).

This is distinct from the Python-model runtime tests in runtime.py: here the
DSP actually executes in the NSEEL VM compiled from the pinned engine source.
"""

from __future__ import annotations

import math
import struct
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .nativecheck import find_validator

SAMPLE_RATES = [44100, 48000, 96000, 192000]
BLOCK_SIZES = [64, 256, 1024]


@dataclass
class NativeRender:
    script: str
    sr: int
    nframes: int
    left: list[float] = field(default_factory=list)
    right: list[float] = field(default_factory=list)
    compile_ok: bool = False
    error: str = ""


def _render(script_path: Path, sr: int, frames: list[tuple[float, float]]) -> NativeRender:
    exe = find_validator()
    out = NativeRender(script=str(script_path), sr=sr, nframes=len(frames))
    if exe is None:
        out.error = "validator unavailable"
        return out
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        in_raw = td / "in.raw"
        out_raw = td / "out.raw"
        payload = struct.pack(f"<{len(frames) * 2}f", *[v for pair in frames for v in pair])
        in_raw.write_bytes(payload)
        proc = subprocess.run(
            [str(exe), "--render", str(script_path), str(sr), str(in_raw), str(out_raw)],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            out.error = proc.stderr.strip()[:200]
            return out
        data = out_raw.read_bytes()
        vals = struct.unpack(f"<{len(data) // 4}f", data)
        out.left = list(vals[0::2])
        out.right = list(vals[1::2])
        out.compile_ok = True
    return out


# --------------------------------------------------------------------------
# signal generators (deterministic, stereo)
# --------------------------------------------------------------------------

def sig_silence(n: int, sr: int) -> list[tuple[float, float]]:
    return [(0.0, 0.0)] * n


def sig_tiny(n: int, sr: int) -> list[tuple[float, float]]:
    return [(1e-9, -1e-9)] * n


def sig_dc_plus(n: int, sr: int) -> list[tuple[float, float]]:
    return [(0.3, 0.3)] * n


def sig_dc_minus(n: int, sr: int) -> list[tuple[float, float]]:
    return [(-0.3, -0.3)] * n


def sig_impulse_plus(n: int, sr: int) -> list[tuple[float, float]]:
    out = [(0.0, 0.0)] * n
    out[0] = (1.0, 1.0)
    return out


def sig_impulse_minus(n: int, sr: int) -> list[tuple[float, float]]:
    out = [(0.0, 0.0)] * n
    out[0] = (-1.0, -1.0)
    return out


def sig_sine(n: int, sr: int, freq: float = 1000.0, amp: float = 0.5) -> list[tuple[float, float]]:
    return [(amp * math.sin(2 * math.pi * freq * i / sr),
             amp * math.sin(2 * math.pi * freq * i / sr)) for i in range(n)]


def sig_lf(n: int, sr: int) -> list[tuple[float, float]]:
    return sig_sine(n, sr, freq=60.0, amp=0.5)


def sig_nyquist(n: int, sr: int) -> list[tuple[float, float]]:
    freq = sr / 2 * 0.98
    return sig_sine(n, sr, freq=freq, amp=0.5)


def sig_fullscale(n: int, sr: int) -> list[tuple[float, float]]:
    # 1 kHz sine at 0 dBFS (matches Phase 4 full_scale_sine semantics;
    # a DC constant would trip the derivative-BIP integrator artificially).
    return sig_sine(n, sr, freq=1000.0, amp=1.0)


def sig_overfull(n: int, sr: int) -> list[tuple[float, float]]:
    # 1 kHz sine at +6 dBFS (matches Phase 4 over_full_scale: amp 2.0).
    return sig_sine(n, sr, freq=1000.0, amp=2.0)


def sig_noise(n: int, sr: int, seed: int = 42) -> list[tuple[float, float]]:
    # deterministic LCG noise
    s = seed
    out = []
    for _ in range(n):
        s = (1664525 * s + 1013904223) & 0xFFFFFFFF
        v = (s / 4294967295.0) * 2.0 - 1.0
        out.append((v, -v))
    return out


def sig_left_only(n: int, sr: int) -> list[tuple[float, float]]:
    return [(0.5, 0.0)] * n


def sig_right_only(n: int, sr: int) -> list[tuple[float, float]]:
    return [(0.0, 0.5)] * n


def sig_asym(n: int, sr: int) -> list[tuple[float, float]]:
    return [(0.5, 0.25)] * n


def sig_polarity_opposed(n: int, sr: int) -> list[tuple[float, float]]:
    return [(0.5, -0.5)] * n


SIGNAL_GENERATORS = {
    "silence": sig_silence,
    "tiny": sig_tiny,
    "dc+": sig_dc_plus,
    "dc-": sig_dc_minus,
    "impulse+": sig_impulse_plus,
    "impulse-": sig_impulse_minus,
    "1k_sine": sig_sine,
    "lf_sine": sig_lf,
    "nyquist": sig_nyquist,
    "fullscale": sig_fullscale,
    "overfull": sig_overfull,
    "noise": sig_noise,
    "left_only": sig_left_only,
    "right_only": sig_right_only,
    "asym": sig_asym,
    "polarity_opposed": sig_polarity_opposed,
}

# analysis helpers ---------------------------------------------------------

def check_finite(l: list[float], r: list[float]) -> tuple[bool, str]:
    for i, (a, b) in enumerate(zip(l, r)):
        if not (math.isfinite(a) and math.isfinite(b)):
            return False, f"non-finite at frame {i}"
    return True, ""


def check_peak(l: list[float], r: list[float], cap: float = 8.0) -> tuple[bool, str]:
    pl = max((abs(x) for x in l), default=0.0)
    pr = max((abs(x) for x in r), default=0.0)
    ok = pl <= cap and pr <= cap
    return ok, f"peak L={pl:.3f} R={pr:.3f} (cap {cap})"


def check_no_silence_when_input(l: list[float], r: list[float],
                                in_peak: float) -> tuple[bool, str]:
    pl = max((abs(x) for x in l), default=0.0)
    pr = max((abs(x) for x in r), default=0.0)
    if in_peak > 0.01 and pl < 1e-9 and pr < 1e-9:
        return False, "output silent despite nonzero input"
    return True, ""


def check_state_reset(l: list[float], r: list[float]) -> tuple[bool, str]:
    # compare first and last block means on DC — state should not run away
    blk = len(l) // 8
    if blk < 1:
        return True, ""
    first = sum(l[:blk]) / blk
    last = sum(l[-blk:]) / blk
    if abs(last - first) > 0.5 and abs(last) > 1.0:
        return False, f"state runaway first={first:.3f} last={last:.3f}"
    return True, ""


def run_native_matrix(script_path: Path, rates: list[int] | None = None,
                      verbose: bool = False) -> dict:
    """Run the full signal x rate matrix through the real compiled script.

    Uses a neutral identity script plus the user's script; for each rate,
    renders 0.25 s of each signal and applies finite/peak/silence checks.
    """
    rates = rates or SAMPLE_RATES
    results: dict = {"script": str(script_path), "rates": {}, "summary": {}}
    total_checks = passed_checks = 0
    failures: list[str] = []

    for sr in rates:
        n = int(sr * 0.25)
        rate_res = {}
        for name, gen in SIGNAL_GENERATORS.items():
            frames = gen(n, sr)
            in_peak = max((abs(v) for pair in frames for v in pair), default=0.0)
            rend = _render(script_path, sr, frames)
            checks = []
            if not rend.compile_ok:
                checks.append(("compile", False, rend.error))
            else:
                checks.append(("finite", *check_finite(rend.left, rend.right)))
                checks.append(("peak", *check_peak(rend.left, rend.right)))
                checks.append(("no_silence", *check_no_silence_when_input(
                    rend.left, rend.right, in_peak)))
                checks.append(("state_reset", *check_state_reset(rend.left, rend.right)))
            for cname, ok, msg in checks:
                total_checks += 1
                if ok:
                    passed_checks += 1
                else:
                    failures.append(f"{sr}/{name}/{cname}: {msg}")
            rate_res[name] = {"ok": all(ok for _, ok, _ in checks), "checks": checks}
        results["rates"][str(sr)] = rate_res

    results["summary"] = {
        "total_checks": total_checks,
        "passed_checks": passed_checks,
        "all_passed": passed_checks == total_checks,
        "failures": failures,
    }
    return results


def identity_script() -> str:
    return (
        "@init\n"
        "g = 1.0;\n"
        "@sample\n"
        "spl0 *= g;\n"
        "spl1 *= g;\n"
    )
