#!/usr/bin/env python3
"""Compare native EEL ports with pinned Airwindows C++ processors."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.rjdsp_eel.native_runtime import _render  # noqa: E402
from tools.build_airwindows_chain import apply_defaults  # noqa: E402


REFERENCE = ROOT / "tests" / "airwindows_reference"
REFERENCE_BUILD = Path(tempfile.gettempdir()) / "eelvault-airwindows-reference"
CONFIG = {
    "channelx": ("ChannelX", ROOT / "dsp/channelx/channelx.eel", [0.0, 0.0, 1.0], "68d37b23c6c26483762ddf7b7a62b9c9062b9892"),
    "totape9": ("ToTape9", ROOT / "dsp/totape9/totape9.eel", [0.5, 0.5, 0.5, 0.0, 0.5, 0.5, 0.5, 0.5, 0.5], "ebae3c790668a8ec1d2c41e91c7268c4be160d1a"),
    "srsly3": ("Srsly3", ROOT / "dsp/srsly3/srsly3.eel", [0.5, 0.5, 1.0, 0.5, 0.5, 1.0], "0f7bf2d62c1064b400513f67a34e717f45eecd72"),
    "x2buss": ("X2Buss", ROOT / "dsp/x2buss/x2buss.eel", [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 1.0, 0.5], "f9c894cbb762b14624f060c25525a9ec4565ad87"),
}
CONTROL_NAMES = {
    "channelx": ["consoleType", "drive", "output"],
    "totape9": ["input", "tilt", "shape", "flutter", "flutterSpeed", "bias", "headBump", "headFreq", "output"],
    "srsly3": ["center", "space", "level", "q", "nonlin", "wet"],
    "x2buss": ["high", "hmid", "lmid", "bass", "highF", "hmidF", "lmidF", "bassF", "thresh", "fader"],
}


def git_blob_id(path: Path) -> str:
    # The Airwindows checkout may use CRLF on Windows. Git stores these C++
    # sources with LF, so hash the clean form recorded by the pinned commit.
    payload = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha1(f"blob {len(payload)}\0".encode() + payload).hexdigest()


def _build(name: str) -> Path:
    if sys.platform == "win32":
        proc = subprocess.run(
            ["cmd", "/d", "/c", str(REFERENCE / "build_msvc.bat"), name],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
    else:
        # Linux/CI: build the same pinned sources with g++ instead of MSVC.
        define = {"channelx": "REF_CHANNELX", "totape9": "REF_TOTAPE9",
                  "srsly3": "REF_SRSLY3", "x2buss": "REF_X2BUSS"}[name]
        vendor = REFERENCE / "vendor" / name
        REFERENCE_BUILD.mkdir(parents=True, exist_ok=True)
        executable = REFERENCE_BUILD / f"{name}.exe"
        proc = subprocess.run(
            [
                "g++", "-O2", "-std=c++14", "-D_USE_MATH_DEFINES", f"-D{define}",
                "-I", str(REFERENCE), "-I", str(vendor),
                str(REFERENCE / "render_reference.cpp"),
                str(vendor / f"{name}.cpp"), str(vendor / f"{name}Proc.cpp"),
                "-o", str(executable),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
    if proc.returncode:
        raise RuntimeError(proc.stdout + proc.stderr)
    return REFERENCE_BUILD / f"{name}.exe"


def _signal(frames: int, sample_rate: int) -> list[tuple[float, float]]:
    return [
        (
            0.25 * math.sin(2.0 * math.pi * 1000.0 * i / sample_rate),
            0.125 * math.sin(2.0 * math.pi * 317.0 * i / sample_rate),
        )
        for i in range(frames)
    ]


def audit(processor: str, sample_rate: int, frames: int) -> dict:
    name, eel_path, parameters, expected_blob = CONFIG[processor]
    proc_path = REFERENCE / "vendor" / name / f"{name}Proc.cpp"
    actual_blob = git_blob_id(proc_path)
    if actual_blob != expected_blob:
        raise RuntimeError(f"{name} source blob mismatch: {actual_blob}")
    executable = _build(name)
    signal = _signal(frames, sample_rate)
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        deterministic_eel = work / eel_path.name
        deterministic_eel.write_text(
            apply_defaults(
                eel_path.read_text(encoding="utf-8"),
                dict(zip(CONTROL_NAMES[processor], parameters)),
            ),
            encoding="utf-8",
        )
        eel = _render(deterministic_eel, sample_rate, signal)
        if not eel.compile_ok:
            raise RuntimeError(eel.error)
        input_path = work / "input.raw"
        output_path = work / "cpp.raw"
        input_path.write_bytes(struct.pack(f"<{frames * 2}f", *[v for pair in signal for v in pair]))
        proc = subprocess.run(
            [str(executable), str(sample_rate), str(input_path), str(output_path), *map(str, parameters)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode:
            raise RuntimeError(proc.stdout + proc.stderr)
        values = struct.unpack(f"<{frames * 2}f", output_path.read_bytes())
    cpp = list(values)
    actual = [v for pair in zip(eel.left, eel.right) for v in pair]
    residual = [a - b for a, b in zip(actual, cpp)]
    rms = math.sqrt(sum(v * v for v in residual) / len(residual))
    mean_a = sum(actual) / len(actual)
    mean_b = sum(cpp) / len(cpp)
    da = [v - mean_a for v in actual]
    db = [v - mean_b for v in cpp]
    denom = math.sqrt(sum(v * v for v in da) * sum(v * v for v in db))
    correlation = sum(a * b for a, b in zip(da, db)) / denom if denom else 1.0
    return {
        "processor": processor,
        "sample_rate": sample_rate,
        "frames": frames,
        "source_blob": actual_blob,
        "cpp_executed": True,
        "eel_executed": True,
        "rms_residual_db": 20.0 * math.log10(max(rms, 1e-30)),
        "peak_residual": max(abs(v) for v in residual),
        "correlation": correlation,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--processor", choices=CONFIG)
    target.add_argument("--all", action="store_true")
    parser.add_argument("--sample-rate", type=int, default=48000)
    parser.add_argument("--frames", type=int, default=4096)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    try:
        processors = list(CONFIG) if args.all else [args.processor]
        reports = [audit(processor, args.sample_rate, args.frames) for processor in processors]
        report = reports if args.all else reports[0]
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report))
    return 0 if all(item["correlation"] >= 0.999 and item["rms_residual_db"] < -60.0 for item in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
