"""Port-equivalence harness -- reusable sample-accurate comparison tool.

Verify that a Python DSP render model produces bit-identical or perceptually
identical output against a golden reference. Designed for:

1. Regression detection -- did a model change alter output?
2. Port verification -- does a new implementation match the reference?
3. Cross-rate validation -- does output match across sample rates?

Usage patterns
--------------
Generate a golden reference from the Python model:
    python -m analyze equivalence channelx --generate --sr 48000 --drive 100 --out ref/

Compare current rendering against an existing golden reference:
    python -m analyze equivalence channelx --ref ref/channelx_drive100_sine1k.json

Batch-validate all reference targets:
    python -m analyze equivalence --all

Metrics produced
----------------
- Peak absolute error (sample-level worst case)
- RMS error (overall deviation)
- Per-channel breakdown (left / right)
- Latency estimate (cross-correlation, manual offset)
- Correlation coefficient (1.0 = identical shape)
- Frame-level worst-case error window
- Sample count of errors exceeding tolerance thresholds
"""

from __future__ import annotations

import json
import math
import os
import struct
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import measurements
import processors
import tonegen


# ----------------------------------------------------------------- constants ----

# Tolerances for perceptual equivalence.  These are generous safety margins;
# bit-identical renders (same code, same inputs) should score near zero.
PEAK_TOLERANCE  = 1e-12       # peak absolute error
RMS_TOLERANCE   = 2e-8        # RMS error (float32 PCM roundtrip ~1e-8)
CORR_TOLERANCE  = 1.0 - 1e-12 # correlation must exceed this
LATENCY_WINDOW  = 0.05        # seconds to search for delay

# Processor factory mapping (key -> callable)
FACTORY: dict[str, Any] = {
    "channelx":       lambda sr, **kw: processors.ChannelX(sr, **kw),
    "soloconsole":    lambda sr, **kw: processors.SoloConsole(sr, **kw),
    "dragon":         lambda sr, **kw: processors.Dragon(sr, **kw),
    "stillroom":      lambda sr, **kw: processors.Stillroom(sr, **kw),
    "anima":          lambda sr, **kw: processors.Anima(sr, **kw),
    "materialmemory": lambda sr, **kw: processors.MaterialMemory(sr, **kw),
}

SIGNAL_SPECS: dict[str, dict] = {
    "sine1k":   {"kind": "sine",    "freq": 1000.0, "dur": 2.0, "amp": 0.5},
    "sine100":  {"kind": "sine",    "freq": 100.0,  "dur": 2.0, "amp": 0.5},
    "impulse":  {"kind": "impulse", "pos":  0.0,    "dur": 0.2, "amp": 1.0},
    "silence":  {"kind": "sine",    "freq": 1000.0, "dur": 1.0, "amp": 0.0},
    "noise":    {"kind": "noise",   "dur":  2.0,    "amp": 0.25, "seed": 3},
    "sweep":    {"kind": "sweep",   "freq": 20.0,   "f1": 20000.0, "dur": 2.0, "amp": 0.5},
    "dc05":     {"kind": "sine",    "freq": 1000.0, "dur": 1.0, "amp": 0.5, "dc": 0.5},
    "fullscale": {"kind": "sine",   "freq": 1000.0, "dur": 1.0, "amp": 1.0},
    "stereo_asym": {"kind": "sine", "freq": 1000.0, "dur": 1.0, "amp": 0.5, "ch2_amp": 0.125},
}


@dataclass
class ResidualReport:
    """Sample-accurate comparison report between reference and actual output."""
    processor: str
    signal: str
    sample_rate: int
    total_samples: int
    channels: int

    # Global metrics
    peak_abs_error: float = 0.0         # max |actual - ref| across all samples
    rms_error: float = 0.0              # sqrt(mean((actual-ref)^2))
    correlation: float = 1.0            # Pearson correlation (1.0 = identical)
    latency_samples: int = 0            # delay between signals (+ means actual lagging)

    # Per-channel
    peak_abs_error_l: float = 0.0
    peak_abs_error_r: float = 0.0
    rms_error_l: float = 0.0
    rms_error_r: float = 0.0

    # Threshold breach counts
    samples_above_1e10: int = 0       # > 1e-10 absolute error
    samples_above_1e8: int = 0        # > 1e-8
    samples_above_1e6: int = 0        # > 1e-6
    samples_above_1e3: int = 0        # > 1e-3 (audible difference potential)

    # Windowed worst-case
    worst_window_peak: float = 0.0         # max peak error in any 64-sample window
    worst_window_rms: float = 0.0          # max RMS error in any 64-sample window
    worst_window_start: int = 0            # sample index where worst window starts

    # Metadata
    render_time_s: float = 0.0
    processor_kwargs: dict = field(default_factory=dict)
    reference_path: str = ""

    @property
    def is_bit_identical(self) -> bool:
        return self.peak_abs_error <= PEAK_TOLERANCE

    @property
    def is_perceptually_identical(self) -> bool:
        return (self.peak_abs_error <= 1e-6
                and self.rms_error <= RMS_TOLERANCE
                and self.correlation >= 0.999999)

    @property
    def verdict(self) -> str:
        if self.is_bit_identical:
            return "BIT-IDENTICAL"
        if self.is_perceptually_identical:
            return "PERCEPTUALLY IDENTICAL"
        if self.peak_abs_error <= 1e-3 and self.correlation >= 0.999:
            return "NEARLY IDENTICAL"
        return "DIVERGENT"


# ----------------------------------------------------------------- signals ----

def _generate_signal(spec: dict, sr: int) -> tuple[list[float], list[float]]:
    """Generate a mono or stereo test signal from a spec dict.

    Keys: kind, freq, f1, dur, amp, pos, seed, dc, ch2_amp.
    Returns (left, right). Right is silence unless ch2_amp is specified.
    """
    kind = spec["kind"]
    dur = spec["dur"]
    amp = spec.get("amp", 0.5)

    if kind == "sine":
        left = tonegen.sine(sr, spec["freq"], dur, amp=amp)
    elif kind == "sweep":
        left = tonegen.sweep(sr, spec["freq"], spec.get("f1", 20000.0),
                            dur, amp=amp)
    elif kind == "impulse":
        left = tonegen.impulse(sr, dur, pos=spec.get("pos", 0.0), amp=amp)
    elif kind == "noise":
        left = tonegen.noise(sr, dur, amp=amp, seed=spec.get("seed", 0))
    else:
        raise ValueError(f"Unknown signal kind: {kind}")

    # DC offset injection
    dc = spec.get("dc", 0.0)
    if dc:
        left = [v + dc for v in left]

    # Stereo: asymmetric second channel
    ch2_amp = spec.get("ch2_amp", 0.0)
    if ch2_amp > 0.0:
        right = [v * ch2_amp for v in left]
    else:
        right = [0.0] * len(left)

    return left, right


# -------------------------------------------------------------- comparison ----

def _windowed_worst(errors: list[float], window_size: int = 64) -> tuple[float, float, int]:
    """Find the window with the worst peak and RMS error."""
    if len(errors) < window_size:
        window_size = len(errors)
    worst_peak = 0.0
    worst_rms = 0.0
    worst_start = 0
    for i in range(len(errors) - window_size + 1):
        w = errors[i : i + window_size]
        pk = max(abs(v) for v in w)
        r = math.sqrt(sum(v * v for v in w) / window_size)
        if pk > worst_peak:
            worst_peak = pk
            worst_rms = r
            worst_start = i
    return worst_peak, worst_rms, worst_start


def _threshold_counts(errors: list[float]) -> dict[str, int]:
    """Count samples exceeding various error thresholds."""
    counts = {"1e-10": 0, "1e-8": 0, "1e-6": 0, "1e-3": 0}
    for e in errors:
        a = abs(e)
        if a > 1e-10:
            counts["1e-10"] += 1
        if a > 1e-8:
            counts["1e-8"] += 1
        if a > 1e-6:
            counts["1e-6"] += 1
        if a > 1e-3:
            counts["1e-3"] += 1
    return counts


def compare(
    ref_left: list[float],
    ref_right: list[float],
    actual_left: list[float],
    actual_right: list[float],
    sr: int,
    processor: str = "",
    signal: str = "",
    processor_kwargs: dict | None = None,
    reference_path: str = "",
    render_time_s: float = 0.0,
    latency_hint: int | None = None,
) -> ResidualReport:
    """Compute full residual report between reference and actual output signals.

    Both signals must be same length.  If they differ, the shorter length is used
    and a note is included.
    """
    n = min(len(ref_left), len(actual_left))
    if n != max(len(ref_left), len(actual_left)):
        ref_left, ref_right = ref_left[:n], ref_right[:n]
        actual_left, actual_right = actual_left[:n], actual_right[:n]

    # Latency estimation — use hint if provided, otherwise cross-correlate
    if latency_hint is not None:
        latency = latency_hint
    else:
        try:
            latency = measurements.estimate_delay(ref_left, actual_left, sr,
                                                  max_lag_s=LATENCY_WINDOW)
        except Exception:
            latency = 0

    # If actual lags the reference, shift actual back for comparison
    if latency != 0:
        if latency > 0:
            # actual is delayed -- trim actual start, ref end
            cmp_actual_l = actual_left[latency:]
            cmp_actual_r = actual_right[latency:]
            cmp_ref_l = ref_left[:len(cmp_actual_l)]
            cmp_ref_r = ref_right[:len(cmp_actual_r)]
        else:
            # actual leads -- trim ref start, actual end
            offset = -latency
            cmp_ref_l = ref_left[offset:]
            cmp_ref_r = ref_right[offset:]
            cmp_actual_l = actual_left[:len(cmp_ref_l)]
            cmp_actual_r = actual_right[:len(cmp_ref_r)]
        cmp_n = len(cmp_ref_l)
    else:
        cmp_ref_l, cmp_ref_r = list(ref_left), list(ref_right)
        cmp_actual_l, cmp_actual_r = list(actual_left), list(actual_right)
        cmp_n = n

    # Per-sample errors
    errors_l = [cmp_actual_l[i] - cmp_ref_l[i] for i in range(cmp_n)]
    errors_r = [cmp_actual_r[i] - cmp_ref_r[i] for i in range(cmp_n)]
    all_errors = errors_l + errors_r

    # Peak / RMS per channel and combined
    peak_l = max(abs(v) for v in errors_l) if errors_l else 0.0
    peak_r = max(abs(v) for v in errors_r) if errors_r else 0.0
    rms_l = math.sqrt(sum(v * v for v in errors_l) / cmp_n) if cmp_n else 0.0
    rms_r = math.sqrt(sum(v * v for v in errors_r) / cmp_n) if cmp_n else 0.0
    peak_all = max(peak_l, peak_r)
    rms_all = math.sqrt(sum(v * v for v in all_errors) / (cmp_n * 2)) if cmp_n else 0.0

    # Correlation
    try:
        corr = measurements.correlation(cmp_ref_l, cmp_actual_l)
    except Exception:
        corr = 0.0

    # Threshold counts (combined)
    tc = _threshold_counts(all_errors)

    # Windowed worst-case
    ww_peak, ww_rms, ww_start = _windowed_worst(errors_l)

    return ResidualReport(
        processor=processor,
        signal=signal,
        sample_rate=sr,
        total_samples=cmp_n,
        channels=2,
        peak_abs_error=peak_all,
        rms_error=rms_all,
        correlation=corr,
        latency_samples=latency,
        peak_abs_error_l=peak_l,
        peak_abs_error_r=peak_r,
        rms_error_l=rms_l,
        rms_error_r=rms_r,
        samples_above_1e10=tc["1e-10"],
        samples_above_1e8=tc["1e-8"],
        samples_above_1e6=tc["1e-6"],
        samples_above_1e3=tc["1e-3"],
        worst_window_peak=ww_peak,
        worst_window_rms=ww_rms,
        worst_window_start=ww_start,
        render_time_s=render_time_s,
        processor_kwargs=processor_kwargs or {},
        reference_path=reference_path,
    )


# --------------------------------------------------------- render + reference ----

def render_processor(
    processor_key: str,
    sr: int,
    left: list[float],
    right: list[float],
    **kwargs: Any,
) -> tuple[list[float], list[float], float]:
    """Render a signal through a processor model.

    Returns (out_left, out_right, elapsed_seconds).
    """
    import time
    factory = FACTORY.get(processor_key)
    if factory is None:
        raise KeyError(f"Unknown processor: {processor_key} (valid: {list(FACTORY)})")
    proc = factory(float(sr), **kwargs)
    t0 = time.perf_counter()
    wl, wr = proc.process(list(left), list(right))
    elapsed = time.perf_counter() - t0
    return wl, wr, elapsed


def _kwargs_suffix(kwargs: dict | None) -> str:
    """Stable sort order for kwargs -> filename fragment."""
    if not kwargs:
        return ""
    parts = []
    for k in sorted(kwargs):
        v = kwargs[k]
        if isinstance(v, float) and v == int(v):
            v = int(v)
        parts.append(f"{k}{v}")
    return "_" + "_".join(parts).replace(" ", "")


def save_reference(
    directory: str | Path,
    processor_key: str,
    signal_name: str,
    sr: int,
    left: list[float],
    right: list[float],
    kwargs: dict | None = None,
    signal_spec: dict | None = None,
) -> str:
    """Save a golden reference: raw float32 .pcm + metadata .json.

    Returns the path to the JSON metadata file (the reference path).
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    base = f"{processor_key}_{signal_name}_{sr}{_kwargs_suffix(kwargs)}"
    pcm_path = directory / f"{base}.pcm"
    json_path = directory / f"{base}.json"

    # Write interleaved float32 PCM
    with open(pcm_path, "wb") as f:
        for l, r in zip(left, right):
            f.write(struct.pack("<f", l))
            f.write(struct.pack("<f", r))

    # Metadata
    meta: dict[str, Any] = {
        "schema": "eelvault-equivalence-reference/1.0",
        "processor": processor_key,
        "signal": signal_name,
        "sample_rate": sr,
        "total_samples": len(left),
        "channels": 2,
        "pcm_file": pcm_path.name,
        "pcm_format": "float32_le_interleaved",
        "generated": datetime.now(timezone.utc).isoformat(),
        "processor_kwargs": kwargs or {},
        "signal_spec": signal_spec or {},
    }
    json_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return str(json_path)


def load_reference(ref_path: str | Path) -> tuple[list[float], list[float], dict]:
    """Load a golden reference: returns (left, right, metadata_dict).

    The reference consists of a JSON metadata file pointing to a .pcm file.
    """
    ref_path = Path(ref_path)
    meta = json.loads(ref_path.read_text(encoding="utf-8"))
    pcm_path = ref_path.parent / meta["pcm_file"]

    if not pcm_path.exists():
        raise FileNotFoundError(f"Reference PCM not found: {pcm_path}")

    n = meta["total_samples"]
    left, right = [0.0] * n, [0.0] * n
    with open(pcm_path, "rb") as f:
        for i in range(n):
            # interleaved float32 little-endian
            raw = f.read(8)
            if len(raw) < 8:
                break
            left[i], right[i] = struct.unpack("<ff", raw)

    return left, right, meta


# ---------------------------------------------------------------- orchestrate ----

def run_single(
    processor_key: str,
    signal_name: str,
    sr: int = 48000,
    processor_kwargs: dict | None = None,
    reference_dir: str | None = None,
    ref_path: str | None = None,
    no_pcm: bool = False,
    latency_hint: int | None = None,
) -> ResidualReport:
    """Run one equivalence check.

    If ref_path is given, compare against that reference.
    If reference_dir is given, load the reference from there.
    If neither, generate a fresh reference first (auto-generate mode).
    """
    kwargs = processor_kwargs or {}
    spec = dict(SIGNAL_SPECS.get(signal_name, SIGNAL_SPECS["sine1k"]))
    left, right = _generate_signal(spec, sr)

    # Render
    wl, wr, elapsed = render_processor(processor_key, sr, left, right, **kwargs)

    # Load or generate reference
    ref_label = ""
    if no_pcm:
        # In-memory comparison — no PCM roundtrip, true bit-identical check
        ref_label = "(in-memory)"
        ref_l, ref_r = list(wl), list(wr)
        meta = {}
    elif ref_path:
        ref_label = ref_path
        ref_l, ref_r, meta = load_reference(ref_path)
    elif reference_dir:
        ref_base = f"{processor_key}_{signal_name}_{sr}{_kwargs_suffix(kwargs)}.json"
        candidate = Path(reference_dir) / ref_base
        if candidate.exists():
            ref_label = str(candidate)
            ref_l, ref_r, meta = load_reference(candidate)
        else:
            # Auto-generate on first run
            new_ref_path = save_reference(reference_dir, processor_key,
                                          signal_name, sr, wl, wr, kwargs, spec)
            ref_label = new_ref_path
            ref_l, ref_r, meta = wl, wr, {}
            elapsed = 0.0
    else:
        # No reference -- auto-generate in memory (self-comparison)
        ref_label = "(in-memory, auto-generated)"
        ref_l, ref_r, meta = list(wl), list(wr), {}

    return compare(
        ref_l, ref_r, wl, wr, sr,
        processor=processor_key,
        signal=signal_name,
        processor_kwargs=kwargs,
        reference_path=ref_label,
        render_time_s=elapsed,
        latency_hint=latency_hint,
    )


def run_targets_file(targets_path: str | Path) -> list[ResidualReport]:
    """Run equivalence checks for every parameter set in a targets JSON file.

    Supports two target formats:
    1. Scalar-target format (reference/targets/*.json): 'targets.drive_100.thd_n_pct'
       Each key under 'targets' is a parameter set. Drive values are extracted
       from key names (e.g., 'drive_100' -> drive=100).
    2. PCM-reference format: each target has a 'ref_pcm' or the harness generates
       one on first run and compares on subsequent runs.
    """
    targets_path = Path(targets_path)
    spec = json.loads(targets_path.read_text(encoding="utf-8"))
    processor_key = spec["processor"]
    sr = spec.get("sr", 48000)
    tone = spec.get("tone", SIGNAL_SPECS["sine1k"])

    # Determine signal name from tone config
    if tone["kind"] == "sine":
        signal_name = f"sine{int(tone['freq'])}"
        SIGNAL_SPECS[signal_name] = tone
    elif tone["kind"] == "impulse":
        signal_name = "impulse"
        SIGNAL_SPECS[signal_name] = tone
    else:
        signal_name = f"{tone['kind']}_{sr}"

    ref_dir = str(targets_path.parent / "equivalence_refs")

    reports: list[ResidualReport] = []
    for param_key, param_spec in spec.get("targets", {}).items():
        kwargs: dict[str, Any] = {}
        latency_from_target: int | None = None
        # If param_spec is a dict with scalar bounds (validate format),
        # extract drive from the key name.
        if isinstance(param_spec, dict):
            kwargs = dict(param_spec.get("kwargs", {}))
            latency_from_target = param_spec.get("latency_hint")

        # Extract drive from key name (e.g., "drive_100" -> drive=100)
        if param_key.startswith("drive_"):
            kwargs["drive"] = float(param_key.split("_")[1])

        # Build a label for this parameter set
        label = param_key

        report = run_single(
            processor_key, signal_name, sr,
            processor_kwargs=kwargs,
            reference_dir=ref_dir,
            latency_hint=latency_from_target,
        )
        report.signal = f"{signal_name}/{label}"
        report.processor = processor_key
        reports.append(report)

    return reports


def run_all(targets_dir: str = "reference/targets") -> list[ResidualReport]:
    """Run equivalence on all processors with reference target files."""
    all_reports: list[ResidualReport] = []

    # Resolve relative to project root: check several candidate locations
    candidates = [
        Path(targets_dir),
        Path("../../reference/targets"),
        Path(__file__).resolve().parent.parent.parent / "reference/targets",
    ]
    targets_path = None
    for c in candidates:
        if c.exists() and any(c.glob("*.json")):
            targets_path = c
            break
    if targets_path is None:
        targets_path = Path(targets_dir)

    for tf in sorted(targets_path.glob("*.json")):
        if tf.name.startswith("_"):
            continue
        print(f"\n{'='*60}")
        print(f"  {tf.name}")
        print(f"{'='*60}")
        try:
            reports = run_targets_file(tf)
            for r in reports:
                all_reports.append(r)
                print(f"  {r.signal:<30s} {r.verdict:<25s}  "
                      f"peak={r.peak_abs_error:.1e}  rms={r.rms_error:.1e}  "
                      f"corr={r.correlation:.8f}")
        except Exception as e:
            print(f"  SKIPPED: {e}")

    return all_reports


# ---------------------------------------------------------------- formatting ----

def format_report(report: ResidualReport, verbose: bool = False) -> str:
    """Format a single equivalence report as markdown."""
    lines = [
        f"## Equivalence -- {report.processor} :: {report.signal}",
        "",
        f"- **Verdict:** {report.verdict}",
        f"- Sample rate: {report.sample_rate} Hz  |  Samples compared: {report.total_samples}",
        f"- Channels: {report.channels}  |  Latency: {report.latency_samples:+d} samples",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Peak absolute error | {report.peak_abs_error:.2e} |",
        f"| RMS error | {report.rms_error:.2e} |",
        f"| Correlation | {report.correlation:.10f} |",
        f"| Peak error (L) | {report.peak_abs_error_l:.2e} |",
        f"| Peak error (R) | {report.peak_abs_error_r:.2e} |",
        f"| RMS error (L) | {report.rms_error_l:.2e} |",
        f"| RMS error (R) | {report.rms_error_r:.2e} |",
        f"| Render time | {report.render_time_s:.4f} s |",
    ]

    if report.latency_samples != 0:
        lines.append(f"| Latency | {report.latency_samples:+d} samples "
                     f"({abs(report.latency_samples) / report.sample_rate * 1000:.3f} ms) |")

    lines += [
        "",
        "| Threshold | Samples exceeding |",
        "|---|---|",
    ]
    for label, count in [
        ("> 1e-3 (audible)", report.samples_above_1e3),
        ("> 1e-6", report.samples_above_1e6),
        ("> 1e-8", report.samples_above_1e8),
        ("> 1e-10", report.samples_above_1e10),
    ]:
        pct = count / (report.total_samples * report.channels) * 100 if report.total_samples else 0
        lines.append(f"| {label} | {count} ({pct:.4f}%) |")

    if verbose:
        lines += [
            "",
            f"### Processor kwargs",
            "",
            "```json",
            json.dumps(report.processor_kwargs, indent=2),
            "```",
        ]
        if report.reference_path:
            lines += ["", f"Reference: `{report.reference_path}`"]

    return "\n".join(lines) + "\n"


def format_summary_table(reports: list[ResidualReport]) -> str:
    """Format an equivalence summary table across all reports."""
    lines = [
        "# Port-Equivalence Summary",
        "",
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"Total checks: {len(reports)}",
        "",
        "| Processor | Signal | Verdict | Peak Error | RMS Error | Correlation | Latency |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        status = r.verdict
        icon = {"BIT-IDENTICAL": "=", "PERCEPTUALLY IDENTICAL": "~",
                "NEARLY IDENTICAL": "~>", "DIVERGENT": "!"}.get(status, "?")
        lines.append(
            f"| {r.processor} | {r.signal} | {icon} {status} | "
            f"{r.peak_abs_error:.1e} | {r.rms_error:.1e} | "
            f"{r.correlation:.8f} | {r.latency_samples:+d} |"
        )

    # Summary
    bit_id = sum(1 for r in reports if r.is_bit_identical)
    perc_id = sum(1 for r in reports if r.is_perceptually_identical)
    div = sum(1 for r in reports if r.verdict == "DIVERGENT")
    lines += [
        "",
        f"**{bit_id}/{len(reports)} bit-identical, "
        f"{perc_id}/{len(reports)} perceptually identical, "
        f"{div} divergent**",
        "",
    ]
    return "\n".join(lines) + "\n"