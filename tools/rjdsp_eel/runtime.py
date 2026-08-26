"""Phase 4 runtime DSP test harness.

Feeds deterministic test signals through every registered processor model
at multiple sample rates, runs a battery of safety/quality checks, and
produces a pass/fail table.

All tests are pure Python — no device, no NSEEL engine, no ADB required.
"""

from __future__ import annotations

import math
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

# The processor models and measurement helpers live in tools/analysis/.
# Add it to sys.path so this harness works from any invocation cwd.
_ANALYSIS_DIR = Path(__file__).resolve().parents[1] / "analysis"
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))

import measurements  # noqa: E402

from .signals import TEST_SIGNALS, TEST_SAMPLE_RATES


# Map processor name → class + whether it accepts drive-like params.
# Each processor factory gets (srate,) and must init with its default preset
# to match a "virgin script load" state.
def _make_processors() -> dict[str, type]:
    import processors
    return {
        "channelx":       processors.ChannelX,
        "soloconsole":    processors.SoloConsole,
        "anima":          processors.Anima,
        "dragon":         processors.Dragon,
        "stillroom":      processors.Stillroom,
        "materialmemory": processors.MaterialMemory,
    }


@dataclass
class CheckResult:
    name: str
    passed: bool
    message: str = ""


@dataclass
class SignalResult:
    signal_name: str
    check_results: list[CheckResult] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(c.passed for c in self.check_results)


@dataclass
class RateResult:
    sr: int
    signal_results: list[SignalResult] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(s.all_passed for s in self.signal_results)


@dataclass
class ProcResult:
    name: str
    rate_results: list[RateResult] = field(default_factory=list)

    @property
    def total_checks(self) -> int:
        return sum(len(s.check_results) for r in self.rate_results for s in r.signal_results)

    @property
    def passed_checks(self) -> int:
        return sum(
            1 for r in self.rate_results
            for s in r.signal_results
            for c in s.check_results
            if c.passed
        )

    @property
    def all_passed(self) -> bool:
        return all(r.all_passed for r in self.rate_results)


# -------------------------------------------------------------------
# Check implementations
# -------------------------------------------------------------------

def check_is_finite(left: list[float], right: list[float], *, sr: int = 48000) -> CheckResult:
    """Verify all output samples are finite (no NaN, no Inf)."""
    for i, v in enumerate(left):
        if not math.isfinite(v):
            return CheckResult("is_finite", False, f"left[{i}] = {v}")
    for i, v in enumerate(right):
        if not math.isfinite(v):
            return CheckResult("is_finite", False, f"right[{i}] = {v}")
    return CheckResult("is_finite", True)


def check_not_muted(left: list[float], right: list[float], *, sr: int = 48000,
                    min_rms: float = 1e-10) -> CheckResult:
    """Output must not be silent (all zeros) for a non-silence input."""
    rms_l = measurements.rms(left)
    rms_r = measurements.rms(right)
    if rms_l < min_rms and rms_r < min_rms:
        return CheckResult(
            "not_muted", False,
            f"both channels near zero (rms L={rms_l:.2e} R={rms_r:.2e})"
        )
    return CheckResult("not_muted", True)


def check_peak_below(left: list[float], right: list[float], *,
                      max_peak: float = 1.5, sr: int = 48000) -> CheckResult:
    """Peak sample amplitude must not exceed a safe ceiling."""
    pl = measurements.peak(left)
    pr = measurements.peak(right)
    if pl > max_peak:
        return CheckResult("peak_below", False,
                           f"left peak {pl:.4f} > {max_peak}")
    if pr > max_peak:
        return CheckResult("peak_below", False,
                           f"right peak {pr:.4f} > {max_peak}")
    return CheckResult("peak_below", True)


def check_dc_within(left: list[float], right: list[float], *,
                    max_abs_dc: float = 0.1, sr: int = 48000) -> CheckResult:
    """DC offset must stay within bounds."""
    dc_l = measurements.dc_offset(left)
    dc_r = measurements.dc_offset(right)
    if abs(dc_l) > max_abs_dc:
        return CheckResult("dc_within", False,
                           f"left DC offset {dc_l:.6f} > {max_abs_dc}")
    if abs(dc_r) > max_abs_dc:
        return CheckResult("dc_within", False,
                           f"right DC offset {dc_r:.6f} > {max_abs_dc}")
    return CheckResult("dc_within", True)


def check_thd_below(left: list[float], right: list[float], *,
                    f0: float = 1000.0, max_thd_pct: float = 5.0,
                    sr: int = 48000) -> CheckResult:
    """THD must stay below threshold for a known sine input."""
    thd_l = measurements.thd_n(left, sr, f0)
    thd_r = measurements.thd_n(right, sr, f0)
    worst = max(thd_l or 0.0, thd_r or 0.0)
    if worst > max_thd_pct:
        return CheckResult("thd_below", False,
                           f"THD {worst:.2f}% > {max_thd_pct}% (L={thd_l or 0:.2f}%, R={thd_r or 0:.2f}%)")
    return CheckResult("thd_below", True,
                       f"THD {worst:.2f}% (L={thd_l or 0:.2f}%, R={thd_r or 0:.2f}%)")


def check_stereo_crosstalk_below(left: list[float], right: list[float], *,
                                 max_db: float = -30.0, sr: int = 48000) -> CheckResult:
    """For a left-only input, right channel must stay quiet (crosstalk check)."""
    rms_r = measurements.rms(right)
    rms_db_r = measurements.db(rms_r)
    if rms_db_r > max_db:
        return CheckResult("stereo_crosstalk_below", False,
                           f"right channel RMS {rms_db_r:.1f} dB > {max_db} dB (crosstalk)")
    return CheckResult("stereo_crosstalk_below", True,
                       f"right channel RMS {rms_db_r:.1f} dB")


def check_gain_stability(left: list[float], right: list[float], *,
                         ref_rms: float = 0.35, tolerance_db: float = 6.0,
                         sr: int = 48000) -> CheckResult:
    """RMS output must be within a reasonable range of the input."""
    rms_l = measurements.rms(left)
    rms_r = measurements.rms(right)
    avg_db = measurements.db(max(rms_l, rms_r))
    ref_db = measurements.db(ref_rms)
    diff = abs(avg_db - ref_db)
    if diff > tolerance_db:
        return CheckResult("gain_stability", False,
                           f"gain deviation {diff:.1f} dB > {tolerance_db} dB")
    return CheckResult("gain_stability", True,
                       f"gain deviation {diff:.1f} dB")


# -------------------------------------------------------------------
# Test runner
# -------------------------------------------------------------------

CHECK_REGISTRY = {
    "is_finite":             check_is_finite,
    "not_muted":             check_not_muted,
    "peak_below":            check_peak_below,
    "dc_within":             check_dc_within,
    "thd_below":             check_thd_below,
    "stereo_crosstalk_below": check_stereo_crosstalk_below,
    "gain_stability":         check_gain_stability,
}


def run_processor(name: str, cls: type, rates: list[int] | None = None,
                  signals: list | None = None) -> ProcResult:
    """Run a processor through the full signal × sample-rate matrix."""
    if rates is None:
        rates = TEST_SAMPLE_RATES
    if signals is None:
        signals = TEST_SIGNALS

    result = ProcResult(name=name)
    proc_instances = {}  # sr -> instance

    for sr in rates:
        rate_result = RateResult(sr=sr)

        # Instantiate processor at this rate with default parameters
        try:
            proc = cls(sr)
        except TypeError:
            # Some processors need keyword args — provide defaults
            proc = cls(float(sr))
        proc_instances[sr] = proc

        for sig_name, sig_gen, checks in signals:
            sig_result = SignalResult(signal_name=sig_name)

            # Generate test signal
            try:
                left, right = sig_gen(sr)
            except Exception as e:
                sig_result.check_results.append(
                    CheckResult("signal_gen", False, str(e))
                )
                rate_result.signal_results.append(sig_result)
                continue

            # Run through processor
            try:
                wet_l, wet_r = proc.process(left, right)
            except Exception as e:
                sig_result.check_results.append(
                    CheckResult("process", False, str(e))
                )
                rate_result.signal_results.append(sig_result)
                continue

            # Trim warm-up: discard first 10% of output for steady-state checks
            trim = max(1, len(wet_l) // 10)
            steady_l = wet_l[trim:] if trim < len(wet_l) else wet_l
            steady_r = wet_r[trim:] if trim < len(wet_r) else wet_r

            # Run each check
            for check_name, kwargs in checks:
                check_fn = CHECK_REGISTRY.get(check_name)
                if check_fn is None:
                    sig_result.check_results.append(
                        CheckResult(check_name, False, f"unknown check: {check_name}")
                    )
                    continue
                try:
                    cr = check_fn(steady_l, steady_r, sr=sr, **kwargs)
                except Exception as e:
                    cr = CheckResult(check_name, False, str(e))
                sig_result.check_results.append(cr)

            rate_result.signal_results.append(sig_result)

        result.rate_results.append(rate_result)

    return result


def run_all_processors(rates: list[int] | None = None) -> list[ProcResult]:
    """Run the full test matrix for all registered processors."""
    results = []
    for name, cls in _make_processors().items():
        results.append(run_processor(name, cls, rates=rates))
    return results


# -------------------------------------------------------------------
# Table formatting
# -------------------------------------------------------------------

def format_table(results: list[ProcResult]) -> str:
    """Format the runtime test results as a Markdown table."""
    lines = [
        "# Phase 4 Runtime DSP Test Matrix",
        "",
        f"**Generated:** {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "Each processor is tested with 12 signal types at 3 sample rates.",
        "",
    ]

    # Summary table
    lines += [
        "| Processor | Checks | Passed | Failed | Status |",
        "|-----------|--------|--------|--------|--------|",
    ]
    total_passed = 0
    total_checks = 0
    for r in results:
        status = "PASS" if r.all_passed else "FAIL"
        lines.append(
            f"| {r.name} | {r.total_checks} | {r.passed_checks} | "
            f"{r.total_checks - r.passed_checks} | {status} |"
        )
        total_passed += r.passed_checks
        total_checks += r.total_checks

    lines += [
        f"| **Total** | **{total_checks}** | **{total_passed}** | "
        f"**{total_checks - total_passed}** | "
        f"**{'PASS' if total_passed == total_checks else 'FAIL'}** |",
        "",
    ]

    # Per-processor detail
    for r in results:
        if r.all_passed:
            continue  # Skip detail for passing processors
        lines += [f"## {r.name} — Failures", ""]
        for rr in r.rate_results:
            for sr in rr.signal_results:
                for cr in sr.check_results:
                    if not cr.passed:
                        lines.append(
                            f"- **{rr.sr} Hz / {sr.signal_name} / {cr.name}:** "
                            f"{cr.message}"
                        )
        lines.append("")

    # Sample-rate detail table
    lines += [
        "## Per Sample-Rate Summary",
        "",
        "| Processor | 44100 Hz | 48000 Hz | 96000 Hz |",
        "|-----------|----------|----------|----------|",
    ]
    for r in results:
        cells = []
        for rr in r.rate_results:
            if rr.all_passed:
                cells.append("OK")
            else:
                failed = sum(1 for s in rr.signal_results for c in s.check_results if not c.passed)
                cells.append(f"FAIL {failed}")
        lines.append(f"| {r.name} | {' | '.join(cells)} |")

    lines.append("")
    return "\n".join(lines)


def format_summary(results: list[ProcResult]) -> str:
    """One-line-per-processor summary for quick terminal output."""
    lines = ["Phase 4 Runtime Results:", "-" * 50]
    for r in results:
        status = "PASS" if r.all_passed else "FAIL"
        lines.append(f"  {r.name:16s}  {status:4s}  "
                     f"({r.passed_checks}/{r.total_checks} checks)")
    total = sum(1 for r in results if r.all_passed)
    lines.append(f"\n  {total}/{len(results)} processors pass all checks")
    return "\n".join(lines)