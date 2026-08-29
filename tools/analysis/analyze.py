#!/usr/bin/env python3
"""EELVault audio analysis workbench -- CLI (Python stdlib only).

Run from the repo root:

    python tools/analysis/analyze.py tone     --out sine.wav --kind sine --freq 1000 --dur 5
    python tools/analysis/analyze.py measure  sine.wav --report report.md --spectrogram spec.png --f0 1000
    python tools/analysis/analyze.py compare  dry.wav wet.wav --report diff.md --overlay overlay.png
    python tools/analysis/analyze.py render   soloconsole dry.wav --out wet.wav --report r.md --compare
    python tools/analysis/analyze.py render   stillroom dry.wav --out room.wav --report room.md --compare
    python tools/analysis/analyze.py render   anima dry.wav --out anima.wav --report anima.md --compare

Subcommands:
    tone      generate a test signal (sine / sweep / impulse / noise)
    measure   measure a WAV: stats, spectral bands, THD+N, spectrogram
    compare   compare two WAVs: level-match, delay, band deltas, overlay
    render    render a WAV through a processor model (Tier 2)

See docs/analysis-workbench.md for the full plan.
"""

from __future__ import annotations

import argparse
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import device
import equivalence
from equivalence import FACTORY, SIGNAL_SPECS
import measurements
import pngwriter
import processors
import tonegen
import wavio
from dft import spectrogram, spectrum, cqt_spectrogram
from measurements import spectral_diff, alias_floor, crest_histogram

BANDS = [
    (20, 100), (100, 250), (250, 500), (500, 1000), (1000, 2000),
    (2000, 4000), (4000, 8000), (8000, 16000), (16000, 20000),
]
BAND_LABELS = [
    "20-100 Hz", "100-250 Hz", "250-500 Hz", "500-1k Hz", "1k-2k Hz",
    "2k-4k Hz", "4k-8k Hz", "8k-16k Hz", "16k-20k Hz",
]


def band_rows(freqs: list[float], dbs: list[float]) -> list[str]:
    rows = []
    for (lo, hi), label in zip(BANDS, BAND_LABELS):
        v = measurements.band_db(freqs, dbs, lo, hi)
        rows.append(f"| {label} | {v:8.1f} dB |" if v is not None else f"| {label} | -- |")
    return rows


def parse_harmonics(s: str) -> tuple[tuple[int, float], ...]:
    out = []
    for part in s.split(","):
        k, a = part.split(":")
        out.append((int(k), float(a)))
    return tuple(out)


# ---------------------------------------------------------------- tone ----

def cmd_tone(args: argparse.Namespace) -> int:
    if args.kind == "sine":
        sig = tonegen.sine(args.sr, args.freq, args.dur, args.amp, harmonics=args.harmonics)
    elif args.kind == "sweep":
        sig = tonegen.sweep(args.sr, args.freq, args.f1, args.dur, args.amp)
    elif args.kind == "impulse":
        sig = tonegen.impulse(args.sr, args.dur, args.pos, args.amp)
    elif args.kind == "noise":
        sig = tonegen.noise(args.sr, args.dur, args.amp)
    elif args.kind == "twotone":
        sig = tonegen.two_tone(args.sr, args.freq, args.f1, args.dur, args.amp, args.amp * 0.25)
    else:  # unreachable: argparse restricts choices
        raise SystemExit(f"unknown kind: {args.kind}")
    wavio.write_wav(args.out, args.sr, [sig])
    print(f"wrote {args.out}: {args.kind}, {args.sr} Hz, {len(sig)} samples ({len(sig) / args.sr:.2f} s)")
    return 0


# ------------------------------------------------------------- measure ----

def cmd_measure(args: argparse.Namespace) -> int:
    sr, chans = wavio.read_wav(args.infile)
    x = chans[0]
    dur = len(x) / sr
    freqs, dbs = spectrum(x, sr, args.fft_size)
    lines = [
        f"# Audio analysis -- {Path(args.infile).name}",
        "",
        f"- Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- Source: {args.infile}",
        "",
        "## Overview",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Channels | {len(chans)} |",
        f"| Sample rate | {sr} Hz |",
        f"| Duration | {dur:.2f} s |",
        f"| Peak | {measurements.db(measurements.peak(x)):.2f} dBFS |",
        f"| RMS | {measurements.db(measurements.rms(x)):.2f} dBFS |",
        f"| Crest | {measurements.crest_db(x):.2f} dB |",
        f"| DC offset | {measurements.dc_offset(x):.4f} |",
    ]
    if len(chans) == 2:
        lines.append(
            f"| Stereo correlation | {measurements.correlation(chans[0], chans[1]):.4f} |"
        )
    dom = measurements.dominant_freq(freqs, dbs)
    lines.append(
        f"| Dominant peak | {dom[0]:.0f} Hz ({dom[1]:.1f} dB) |" if dom else "| Dominant peak | -- |"
    )
    if args.f0:
        t = measurements.thd_n(x, sr, args.f0)
        lines.append(
            f"| THD+N @ {args.f0:g} Hz | {t:.2f} % |"
            if t is not None
            else f"| THD+N @ {args.f0:g} Hz | not measurable |"
        )
    lines += ["", "## Spectral bands (mean dB, channel 0)", "", "| Band | Level |", "|---|---|"]
    lines += band_rows(freqs, dbs)

    # --------- harmonics ---------
    if args.f0 and args.harmonics:
        hl = measurements.harmonic_levels(x, sr, args.f0)
        if hl is not None:
            fund_db, harms = hl
            lines += ["", "## Harmonic breakdown", "",
                      "| Harmonic | Frequency | Level | dBc |",
                      "|---|---|---|---|"]
            lines.append(f"| H1 | {args.f0:g} Hz | {fund_db:.1f} dB | 0.00 dBc |")
            for h, f, db, dbc in harms[1:]:  # skip H1 itself
                lines.append(f"| H{h} | {f:.0f} Hz | {db:.1f} dB | {dbc:+.2f} dBc |")

    # --------- IMD ---------
    if args.imd:
        imd = measurements.smpte_imd(x, sr, args.imd_low, args.imd_high)
        if imd is not None:
            lines += ["", "## SMPTE IMD", "",
                      f"| Metric | Value |",
                      "|---|---|",
                      f"| Carrier ({args.imd_high:g} Hz) | {imd['carrier_db']:.1f} dB |",
                      f"| IMD | {imd['imd_pct']:.2f} % |",
                      "",
                      "| Sideband order | Frequency | Amplitude |",
                      "|---|---|---|"]
            for order, f, amp in imd["sidebands"]:
                db = measurements.db(amp) if amp > 0 else -120.0
                lines.append(f"| {order:+d} | {f:.0f} Hz | {db:.1f} dB |")
        else:
            lines += ["", "## SMPTE IMD", "", "- Could not detect high-frequency carrier."]

    # --------- decay ---------
    if args.decay:
        rates = measurements.decay_rates(x, sr)
        if rates:
            lines += ["", "## Decay rates (per band)", "",
                      "| Band | Decay | R² |",
                      "|---|---|---|"]
            for lo, hi, rate, r2 in rates:
                lines.append(f"| {lo}-{hi} Hz | {rate:.1f} dB/s | {r2:.3f} |")

    if args.spectrogram:
        # Cap spectrogram FFT size at 1024 to keep pure-Python runtime sane.
        times, sfreqs, frames = spectrogram(
            x, sr, fft_size=min(args.fft_size, 1024), max_frames=args.max_frames
        )
        flat = sorted(v for row in frames for v in row)
        vmin, vmax = flat[int(0.05 * len(flat))], flat[int(0.995 * len(flat))]
        if vmax <= vmin:
            vmin, vmax = flat[0], flat[-1]
        rows = pngwriter.heat_rows(frames, vmin, vmax)
        pngwriter.write_png(args.spectrogram, len(frames[0]), len(frames), rows, 3)
        lines += [
            "",
            "## Artifacts",
            "",
            f"- Spectrogram: `{args.spectrogram}` "
            f"({len(times)} frames x {len(frames[0])} bins, {vmin:.0f}…{vmax:.0f} dB)",
        ]

    if args.cqt:
        times, cfreqs, frames = cqt_spectrogram(
            x, sr, max_frames=args.max_frames
        )
        flat = sorted(v for row in frames for v in row)
        vmin, vmax = flat[int(0.05 * len(flat))], flat[int(0.995 * len(flat))]
        if vmax <= vmin:
            vmin, vmax = flat[0], flat[-1]
        rows = pngwriter.heat_rows(frames, vmin, vmax)
        pngwriter.write_png(args.cqt, len(frames[0]), len(frames), rows, 3)
        lines += [
            "",
            f"- CQT spectrogram: `{args.cqt}` "
            f"({len(times)} frames x {len(frames[0])} bins, {vmin:.0f}…{vmax:.0f} dB)",
        ]

    if args.crest_hist:
        hist = crest_histogram(x, sr, args.crest_window / 1000.0, args.crest_bucket)
        if hist:
            lines += ["",
                      "## Crest factor histogram", "",
                      f"- Window: {args.crest_window:g} ms, bucket width: {args.crest_bucket:g} dB",
                      "",
                      "| Crest (dB) | Windows |",
                      "|---|---|"]
            for mid_db, count in hist:
                lines.append(f"| {mid_db:+.1f} dB | {count} |")

    report = "\n".join(lines) + "\n"
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
        print(f"report written to {args.report}")
    else:
        print(report)
    return 0


# ------------------------------------------------------------- compare ----

def _overlay_png(path: str, freqs: list[float], dry_db: list[float], wet_db: list[float], sr: int, fft_size: int, diff_db: list[float] | None = None) -> None:
    """Log-frequency spectrum overlay: dry blue, wet red, grid gray.

    If diff_db is provided, draws a green difference curve on a second
    panel below the spectrum overlay (same frequency axis, separate dB).
    """
    W, H = 900, 300
    dB_LO, dB_HI = -90.0, 0.0
    img = [[(250, 250, 250)] * W for _ in range(H)]
    span_log = math.log10(20000.0 / 20.0)

    def fx(f: float) -> int:
        return int(round(math.log10(f / 20.0) / span_log * (W - 1)))

    def fy(d: float) -> int:
        return int(round((dB_HI - d) / (dB_HI - dB_LO) * (H - 1)))

    for f in (31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000):
        x = fx(f)
        for y in range(H):
            img[y][x] = (225, 225, 225)
    for d in range(-90, 1, 15):
        y = fy(d)
        for x in range(W):
            img[y][x] = (225, 225, 225)

    bin_w = sr / fft_size
    for curve, color in ((dry_db, (30, 90, 220)), (wet_db, (215, 50, 60))):
        for x in range(W):
            f = 20.0 * (1000.0 ** (x / (W - 1)))
            k = min(len(curve) - 1, int(f / bin_w))
            y = fy(curve[k])
            if 0 <= y < H:
                img[y][x] = color

    if diff_db:
        # Extra panel below: diff curve in green, range ±12 dB
        diff_H = 80
        D_LO, D_HI = -12.0, 12.0
        extra = [[(245, 245, 245)] * W for _ in range(diff_H)]
        # zero line
        zero_y = int(round(D_HI / (D_HI - D_LO) * (diff_H - 1)))
        for x in range(W):
            if 0 <= zero_y < diff_H:
                extra[zero_y][x] = (210, 210, 210)
        # diff curve
        for x in range(W):
            f = 20.0 * (1000.0 ** (x / (W - 1)))
            k = min(len(diff_db) - 1, int(f / bin_w))
            dv = max(D_LO, min(D_HI, diff_db[k]))
            dy = int(round((D_HI - dv) / (D_HI - D_LO) * (diff_H - 1)))
            if 0 <= dy < diff_H:
                extra[dy][x] = (40, 160, 60)
        # combine: spectrum + diff panel
        combined = img + extra
        rows = [bytes(v for px in row for v in px) for row in combined]
        pngwriter.write_png(path, W, H + diff_H, rows, 3)
    else:
        rows = [bytes(v for px in row for v in px) for row in img]
        pngwriter.write_png(path, W, H, rows, 3)


def cmd_compare(args: argparse.Namespace) -> int:
    sr_d, d = wavio.read_wav(args.dry)
    sr_w, w = wavio.read_wav(args.wet)
    if sr_d != sr_w:
        print(f"error: sample rates differ ({sr_d} vs {sr_w}); resampling not supported", file=sys.stderr)
        return 1
    x, y = d[0], w[0]
    if len(x) != len(y):
        n = min(len(x), len(y))
        print(f"warning: lengths differ ({len(x)} vs {len(y)}); comparing first {n} samples", file=sys.stderr)
        x, y = x[:n], y[:n]

    rms_d, rms_w = measurements.rms(x), measurements.rms(y)
    matched = not args.no_level_match and rms_w > 0.0
    gain_db = 0.0
    if matched:
        gain_db = 20.0 * math.log10(rms_d / rms_w)
        y = [v * (rms_d / rms_w) for v in y]

    lag = measurements.estimate_delay(x, y, sr_d, args.max_lag)
    freqs, db_d = spectrum(x, sr_d, args.fft_size)
    _, db_w = spectrum(y, sr_d, args.fft_size)

    def delta(a: float, b: float) -> str:
        return f"{a - b:+.2f} dB"

    lines = [
        f"# Comparison -- {Path(args.dry).name} vs {Path(args.wet).name}",
        "",
        f"- Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- Dry: `{args.dry}` ({sr_d} Hz, {len(x) / sr_d:.2f} s)",
        f"- Wet: `{args.wet}` ({sr_w} Hz)",
        f"- Level-matched: {'yes (wet gain ' + f'{gain_db:+.2f} dB)' if matched else 'no'}",
        f"- Wet delay: {'+' + str(lag) + f' samples ({abs(lag) / sr_d * 1000:.2f} ms)' if lag > 0 else (str(lag) + f' samples (wet leads by {abs(lag) / sr_d * 1000:.2f} ms)' if lag < 0 else 'none detected')}",
        "",
        "## Overview (level-matched)",
        "",
        "| Metric | dry | wet | Δ |",
        "|---|---|---|---|",
        f"| Peak | {measurements.db(measurements.peak(x)):.2f} dBFS | {measurements.db(measurements.peak(y)):.2f} dBFS | {delta(measurements.peak(y), measurements.peak(x))} |",
        f"| RMS | {measurements.db(rms_d):.2f} dBFS | {measurements.db(measurements.rms(y)):.2f} dBFS | {delta(measurements.rms(y), rms_d)} |",
        f"| Crest | {measurements.crest_db(x):.2f} dB | {measurements.crest_db(y):.2f} dB | {measurements.crest_db(y) - measurements.crest_db(x):+.2f} dB |",
        f"| Correlation | -- | -- | {measurements.correlation(x, y):.4f} |",
        "",
        "## Spectral bands (mean dB, level-matched)",
        "",
        "| Band | dry | wet | Δ |",
        "|---|---|---|---|",
    ]
    for (lo, hi), label in zip(BANDS, BAND_LABELS):
        bd = measurements.band_db(freqs, db_d, lo, hi)
        bw = measurements.band_db(freqs, db_w, lo, hi)
        if bd is not None and bw is not None:
            lines.append(f"| {label} | {bd:8.1f} dB | {bw:8.1f} dB | {bw - bd:+.2f} dB |")
        else:
            lines.append(f"| {label} | -- | -- | -- |")

    if args.overlay or args.diff_surface:
        diff_curve, mean_diff = (spectral_diff(freqs, db_d, db_w)
                                  if args.diff_surface else (None, 0.0))
        _overlay_png(args.overlay or args.diff_surface, freqs, db_d, db_w,
                     sr_d, args.fft_size, diff_curve)
        if args.overlay:
            lines += ["", "## Artifacts", "", f"- Spectrum overlay: `{args.overlay}`"]
        if args.diff_surface:
            lines += ["", f"- Spectral difference surface: `{args.diff_surface}` (mean Δ: {mean_diff:.2f} dB)"]

    report = "\n".join(lines) + "\n"
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
        print(f"report written to {args.report}")
    else:
        print(report)
    return 0


# ------------------------------------------------------------- render ----

PROCESSOR_NAMES = {
    "soloconsole": "SoloConsole v0.4.0",
    "dragon": "DRAGON v1.0.0",
    "stillroom": "STILLROOM v0.1.0",
    "anima": "ANIMA v1.0.2",
    "materialmemory": "Material Memory -- P0.1 Matter",
}


def cmd_render(args: argparse.Namespace) -> int:
    """Render a WAV through a processor model; report + optional auto-compare."""
    sr, chans = wavio.read_wav(args.infile)
    mono = len(chans) == 1
    left = chans[0]
    right = chans[1] if len(chans) > 1 else [0.0] * len(left)

    if args.processor == "soloconsole":
        proc = processors.SoloConsole(
            sr,
            input_db=args.input_db, drive_db=args.drive_db, even_pct=args.even_pct,
            bass_db=args.bass_db, treble_db=args.treble_db, output_db=args.output_db,
            os=args.os, mix_pct=args.mix_pct, style=args.style,
            glue=args.glue, glue_amount=args.glue_amount,
        )
        param_lines = [
            f"| Input | {args.input_db:g} dB |",
            f"| Drive | {args.drive_db:g} dB |",
            f"| Even | {args.even_pct:g} % |",
            f"| Bass | {args.bass_db:g} dB |",
            f"| Treble | {args.treble_db:g} dB |",
            f"| Output | {args.output_db:g} dB |",
            f"| Oversampling | {'2x' if args.os == 2 else '1x'} |",
            f"| Mix | {args.mix_pct:g} % |",
            f"| Style | {processors.SoloConsole.STYLE_NAMES[args.style]} |",
            f"| Glue | {'on' if args.glue else 'off'} (amount {args.glue_amount:g} %) |",
        ]
    elif args.processor == "dragon":
        proc = processors.Dragon(
            sr, drive=args.dragon_drive, bias=args.dragon_bias,
            comp=args.dragon_comp, wf=args.dragon_wf, bump=args.dragon_bump,
            rolloff=args.dragon_rolloff, hiss=args.dragon_hiss, trim=args.dragon_trim,
        )
        param_lines = [
            f"| Record Drive | {args.dragon_drive:g} dB |",
            f"| Tape Bias | {args.dragon_bias:g} |",
            f"| Tape Compression | {args.dragon_comp:g} dB |",
            f"| Wow & Flutter | {args.dragon_wf:g} |",
            f"| LF Contour | {args.dragon_bump:g} dB |",
            f"| HF Rolloff | {args.dragon_rolloff:g} dB |",
            f"| Tape Hiss | {args.dragon_hiss:g} dBFS |",
            f"| Output Trim | {args.dragon_trim:g} dB |",
        ]
    elif args.processor == "stillroom":
        proc = processors.Stillroom(
            sr, space=args.stillroom_space, depth=args.stillroom_depth,
            wet=args.stillroom_wet, tone=args.stillroom_tone,
        )
        param_lines = [
            f"| Space | {args.stillroom_space:g} % |",
            f"| Depth | {args.stillroom_depth:g} % |",
            f"| Wet | {args.stillroom_wet:g} % |",
            f"| Tone | {args.stillroom_tone:g} % |",
        ]
    elif args.processor == "anima":
        proc = processors.Anima(sr)
        param_lines = [
            "| High-pass | 30 Hz |",
            "| Drive | 4 dB |",
            "| Tape damping | 14 kHz |",
            "| Base delay | 2 ms |",
            "| Flutter depth | 0.35 ms |",
            "| Side lift | 0.7 dB |",
            "| Output trim | -0.6 dB |",
            "| Limiter ceiling | -0.3 dBFS |",
        ]
    elif args.processor == "materialmemory":
        proc = processors.MaterialMemory(
            sr,
            excite=args.mm_excite, material=args.mm_material,
            mix=args.mm_mix, output_db=args.mm_output,
        )
        param_lines = [
            f"| Excite | {args.mm_excite:g} % |",
            f"| Material | {args.mm_material:g} % |",
            f"| Mix | {args.mm_mix:g} % |",
            f"| Output | {args.mm_output:g} dB |",
        ]
    else:  # unreachable: argparse restricts choices
        raise SystemExit(f"unknown processor: {args.processor}")

    wl, wr = proc.process(left, right)
    wet = wl
    wavio.write_wav(args.out, sr, [wet] if mono else [wet, wr])
    print(f"wrote {args.out}: {len(wet)} samples ({len(wet) / sr:.2f} s)")

    lines = [
        f"# Render -- {PROCESSOR_NAMES[args.processor]} model",
        "",
        f"- Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- Source: {args.infile} ({sr} Hz, {len(left) / sr:.2f} s, {'mono' if mono else 'stereo'})",
        f"- Output: {args.out}",
        "",
        "## Params",
        "",
        "| Param | Value |",
        "|---|---|",
        *param_lines,
        "",
        "## Wet output",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Peak | {measurements.db(measurements.peak(wet)):.2f} dBFS |",
        f"| RMS | {measurements.db(measurements.rms(wet)):.2f} dBFS |",
        f"| Crest | {measurements.crest_db(wet):.2f} dB |",
        f"| DC offset | {measurements.dc_offset(wet):.4f} |",
    ]
    if args.f0:
        t = measurements.thd_n(wet, sr, args.f0)
        lines.append(
            f"| THD+N @ {args.f0:g} Hz | {t:.2f} % |"
            if t is not None
            else f"| THD+N @ {args.f0:g} Hz | not measurable |"
        )

    if args.f0 and args.harmonics:
        hl = measurements.harmonic_levels(wet, sr, args.f0)
        if hl is not None:
            fund_db, harms = hl
            lines += ["",
                      "### Harmonic breakdown", "",
                      "| Harmonic | Frequency | Level | dBc |",
                      "|---|---|---|---|"]
            lines.append(f"| H1 | {args.f0:g} Hz | {fund_db:.1f} dB | 0.00 dBc |")
            for h, f, db, dbc in harms[1:]:
                lines.append(f"| H{h} | {f:.0f} Hz | {db:.1f} dB | {dbc:+.2f} dBc |")

    if args.f0 and args.imd:
        imd = measurements.smpte_imd(wet, sr, args.imd_low, args.imd_high)
        if imd is not None:
            lines += ["",
                      "### SMPTE IMD", "",
                      f"- Carrier ({args.imd_high:g} Hz): {imd['carrier_db']:.1f} dB",
                      f"- IMD: {imd['imd_pct']:.2f} %"]

    if args.decay:
        rates = measurements.decay_rates(wet, sr)
        if rates:
            lines += ["",
                      "### Decay rates", "",
                      "| Band | Decay | R² |",
                      "|---|---|---|"]
            for lo, hi, rate, r2 in rates:
                lines.append(f"| {lo}-{hi} Hz | {rate:.1f} dB/s | {r2:.3f} |")

    if args.alias:
        # Generate a short log sweep, render at 1x and 2x,
        # compare spectrograms to isolate foldback artifacts.
        sweep_len = min(2.0, len(left) / sr)  # match input length at most
        sweep_sig = tonegen.sweep(int(sr), 20.0, sr / 2.0 * 0.95, sweep_len, amp=0.5)
        if mono:
            sweep_r = [0.0] * len(sweep_sig)
        else:
            sweep_r = [0.0] * len(sweep_sig)

        alias_lines: list[str] = []
        for os_val, label in ((1, "1x"), (2, "2x")):
            # Rebuild proc at this oversampling
            if args.processor == "soloconsole":
                a_proc = processors.SoloConsole(
                    sr, input_db=args.input_db, drive_db=args.drive_db,
                    even_pct=args.even_pct, bass_db=args.bass_db,
                    treble_db=args.treble_db, output_db=args.output_db,
                    os=os_val, mix_pct=100.0, style=args.style,
                    glue=args.glue, glue_amount=args.glue_amount,
                )
            elif args.processor == "dragon":
                a_proc = processors.Dragon(
                    sr, drive=args.dragon_drive, bias=args.dragon_bias,
                    comp=args.dragon_comp, wf=0.0, bump=args.dragon_bump,
                    rolloff=args.dragon_rolloff, hiss=-200.0, trim=args.dragon_trim,
                )
            else:
                continue
            a_wl, _ = a_proc.process(sweep_sig, sweep_r)
            t, f, fr = spectrogram(a_wl, int(sr), fft_size=1024, max_frames=600)
            af = alias_floor(t, f, fr, sr / 2.0, 20.0, sr / 2.0 * 0.95)
            alias_lines.append(
                f"| {label} | {af['alias_peak_db']:.1f} dB | "
                f"{af['alias_frames']} frames | {af['noise_floor_db']:.0f} dB |"
            )

        if alias_lines:
            lines += ["",
                      "### Alias floor (log sweep)", "",
                      "| OS | Peak alias | Frames above noise | Noise floor |",
                      "|---|---|---|---|"]
            lines += alias_lines

    artifacts: list[str] = []
    if args.compare or args.overlay:
        x, y = left, wet
        rms_d, rms_w = measurements.rms(x), measurements.rms(y)
        matched = rms_w > 0.0
        gain_db = 0.0
        if matched:
            gain_db = 20.0 * math.log10(rms_d / rms_w)
            y = [v * (rms_d / rms_w) for v in y]
        lag = measurements.estimate_delay(x, y, sr, args.max_lag)
        freqs, db_d = spectrum(x, sr, args.fft_size)
        _, db_w = spectrum(y, sr, args.fft_size)

        def delta(a: float, b: float) -> str:
            return f"{a - b:+.2f} dB"

        lines += [
            "",
            "## Dry vs wet (auto-compare)",
            "",
            f"- Level-matched: {'yes (wet gain ' + f'{gain_db:+.2f} dB)' if matched else 'no'}",
            f"- Wet delay: {'+' + str(lag) + f' samples ({abs(lag) / sr * 1000:.2f} ms)' if lag > 0 else (str(lag) + f' samples (wet leads by {abs(lag) / sr * 1000:.2f} ms)' if lag < 0 else 'none detected')}",
            "",
            "| Metric | dry | wet | Δ |",
            "|---|---|---|---|",
            f"| Peak | {measurements.db(measurements.peak(x)):.2f} dBFS | {measurements.db(measurements.peak(y)):.2f} dBFS | {delta(measurements.peak(y), measurements.peak(x))} |",
            f"| RMS | {measurements.db(rms_d):.2f} dBFS | {measurements.db(measurements.rms(y)):.2f} dBFS | {delta(measurements.rms(y), rms_d)} |",
            f"| Crest | {measurements.crest_db(x):.2f} dB | {measurements.crest_db(y):.2f} dB | {measurements.crest_db(y) - measurements.crest_db(x):+.2f} dB |",
            f"| Correlation | -- | -- | {measurements.correlation(x, y):.4f} |",
            "",
            "| Band | dry | wet | Δ |",
            "|---|---|---|---|",
        ]
        for (lo, hi), label in zip(BANDS, BAND_LABELS):
            bd = measurements.band_db(freqs, db_d, lo, hi)
            bw = measurements.band_db(freqs, db_w, lo, hi)
            if bd is not None and bw is not None:
                lines.append(f"| {label} | {bd:8.1f} dB | {bw:8.1f} dB | {bw - bd:+.2f} dB |")
            else:
                lines.append(f"| {label} | -- | -- | -- |")
        if args.overlay or args.diff_surface:
            diff_curve, mean_diff = (spectral_diff(freqs, db_d, db_w)
                                      if args.diff_surface else (None, 0.0))
            _overlay_png(args.overlay or args.diff_surface, freqs, db_d, db_w,
                         sr, args.fft_size, diff_curve)
            if args.overlay:
                artifacts.append(f"- Spectrum overlay: `{args.overlay}`")
            if args.diff_surface:
                artifacts.append(
                    f"- Spectral difference surface: `{args.diff_surface}` (mean Δ: {mean_diff:.2f} dB)"
                )

    if args.spectrogram:
        times, sfreqs, frames = spectrogram(
            wet, sr, fft_size=min(args.fft_size, 1024), max_frames=args.max_frames
        )
        flat = sorted(v for row in frames for v in row)
        vmin, vmax = flat[int(0.05 * len(flat))], flat[int(0.995 * len(flat))]
        if vmax <= vmin:
            vmin, vmax = flat[0], flat[-1]
        rows = pngwriter.heat_rows(frames, vmin, vmax)
        pngwriter.write_png(args.spectrogram, len(frames[0]), len(frames), rows, 3)
        artifacts.append(
            f"- Spectrogram: `{args.spectrogram}` "
            f"({len(times)} frames x {len(frames[0])} bins, {vmin:.0f}…{vmax:.0f} dB)"
        )

    if args.cqt:
        times, cfreqs, frames = cqt_spectrogram(
            wet, sr, max_frames=args.max_frames
        )
        flat = sorted(v for row in frames for v in row)
        vmin, vmax = flat[int(0.05 * len(flat))], flat[int(0.995 * len(flat))]
        if vmax <= vmin:
            vmin, vmax = flat[0], flat[-1]
        rows = pngwriter.heat_rows(frames, vmin, vmax)
        pngwriter.write_png(args.cqt, len(frames[0]), len(frames), rows, 3)
        artifacts.append(
            f"- CQT spectrogram: `{args.cqt}` "
            f"({len(times)} frames x {len(frames[0])} bins, {vmin:.0f}…{vmax:.0f} dB)"
        )

    if artifacts:
        lines += ["", "## Artifacts", ""] + artifacts

    report = "\n".join(lines) + "\n"
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
        print(f"report written to {args.report}")
    else:
        print(report)
    return 0


# ------------------------------------------------------------- bench ----

BENCH_MODELS = [
    ("soloconsole", "SoloConsole", lambda sr: processors.SoloConsole(sr)),
    ("dragon", "DRAGON", lambda sr: processors.Dragon(sr)),
    ("stillroom", "STILLROOM", lambda sr: processors.Stillroom(sr)),
    ("anima", "ANIMA", lambda sr: processors.Anima(sr)),
    ("materialmemory", "Material Memory", lambda sr: processors.MaterialMemory(sr)),
]


def cmd_bench(args: argparse.Namespace) -> int:
    """Run all five render models on a single input, produce a comparison table."""
    if not args.auto_tone and not args.infile:
        print("error: infile required (or use --auto-tone)", file=sys.stderr)
        return 1

    if args.auto_tone:
        sr = args.sr
        dur = args.bench_dur
        if args.tone_kind == "sine":
            left = tonegen.sine(sr, args.freq, dur, amp=args.amp)
        elif args.tone_kind == "sweep":
            left = tonegen.sweep(sr, args.freq, args.f1, dur, amp=args.amp)
        elif args.tone_kind == "noise":
            left = tonegen.noise(sr, dur, amp=args.amp, seed=args.seed)
        else:
            left = tonegen.impulse(sr, dur, pos=0.02, amp=args.amp)
        right = [0.0] * len(left)
        mono = True
        source_label = f'auto {args.tone_kind} {args.freq:g} Hz'
    else:
        sr, chans = wavio.read_wav(args.infile)
        mono = len(chans) == 1
        left = chans[0]
        right = chans[1] if len(chans) > 1 else [0.0] * len(left)
        source_label = args.infile

    f0 = args.f0
    if f0 is None:
        freqs, dbs = spectrum(left, int(sr), 4096)
        dom = measurements.dominant_freq(freqs, dbs)
        f0 = dom[0] if dom else 1000.0

    lines = [
        f"# Bench -- all processor models",
        "",
        f"- Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- Source: {source_label}",
        f"- Sample rate: {sr} Hz, duration: {len(left) / sr:.2f} s, {'mono' if mono else 'stereo'}",
        "",
        "| Processor | Peak (dBFS) | RMS (dBFS) | Crest (dB) | THD+N (%) | H2 (dBc) | H3 (dBc) |",
        "|---|---|---|---|---|---|---|",
    ]

    for _proc_key, label, factory in BENCH_MODELS:
        proc = factory(float(sr))
        wl, _wr = proc.process(list(left), list(right))
        pk = measurements.db(measurements.peak(wl))
        r = measurements.db(measurements.rms(wl))
        cr = measurements.crest_db(wl)

        thd = measurements.thd_n(wl, int(sr), f0)
        thd_s = f"{thd:.2f}" if thd is not None else "--"

        hl = measurements.harmonic_levels(wl, int(sr), f0)
        h2_s = f"{hl[1][2][3]:+.1f}" if hl and len(hl[1]) > 1 else "--"
        h3_s = f"{hl[1][3][3]:+.1f}" if hl and len(hl[1]) > 2 else "--"

        lines.append(f"| {label} | {pk:.2f} | {r:.2f} | {cr:.2f} | {thd_s} | {h2_s} | {h3_s} |")

    report = "\n".join(lines) + "\n"
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
        print(f"report written to {args.report}")
    else:
        print(report)
    return 0


# ------------------------------------------------------------- validate ----

def cmd_validate(args: argparse.Namespace) -> int:
    """Validate processor outputs against JSON reference targets."""
    import json

    targets_path = Path(args.targets)
    if not targets_path.exists():
        print(f"error: targets file not found: {args.targets}", file=sys.stderr)
        return 1

    spec = json.loads(targets_path.read_text(encoding="utf-8"))
    proc_key = spec["processor"]
    tone_cfg = spec.get("tone", {})
    sr = spec.get("sr", 48000)

    # Generate test tone
    kind = tone_cfg.get("kind", "sine")
    dur = tone_cfg.get("dur", 2.0)
    amp = tone_cfg.get("amp", 0.5)
    freq = tone_cfg.get("freq", 1000.0)

    if kind == "sine":
        left = tonegen.sine(sr, freq, dur, amp=amp)
    elif kind == "sweep":
        f1 = tone_cfg.get("f1", 20000.0)
        left = tonegen.sweep(sr, freq, f1, dur, amp=amp)
    elif kind == "impulse":
        pos = tone_cfg.get("pos", 0.02)
        left = tonegen.impulse(sr, dur, pos=pos, amp=amp)
    elif kind == "noise":
        seed = tone_cfg.get("seed", 7)
        left = tonegen.noise(sr, dur, amp=amp, seed=seed)
    else:
        print(f"error: unknown tone kind: {kind}", file=sys.stderr)
        return 1

    right = [0.0] * len(left)

    # Build processor
    factory = {
        "soloconsole": lambda: processors.SoloConsole(float(sr)),
        "dragon": lambda: processors.Dragon(float(sr)),
        "stillroom": lambda: processors.Stillroom(float(sr)),
        "anima": lambda: processors.Anima(float(sr)),
        "materialmemory": lambda: processors.MaterialMemory(float(sr)),
    }.get(proc_key)

    if factory is None:
        print(f"error: unknown processor: {proc_key}", file=sys.stderr)
        return 1

    proc = factory()
    wl, wr = proc.process(list(left), list(right))

    # Measure
    results: dict = {}
    results["peak_dbfs"] = measurements.db(measurements.peak(wl))
    results["rms_dbfs"] = measurements.db(measurements.rms(wl))
    results["crest_db"] = measurements.crest_db(wl)
    results["thd_n_pct"] = measurements.thd_n(wl, sr, freq) if kind == "sine" else None

    hl = measurements.harmonic_levels(wl, sr, freq) if kind == "sine" else None
    if hl:
        _, harms = hl
        results["h2_dbc"] = harms[1][3] if len(harms) > 1 else None
        results["h3_dbc"] = harms[2][3] if len(harms) > 2 else None
    else:
        results["h2_dbc"] = None
        results["h3_dbc"] = None

    results["peak_abs"] = measurements.peak(wl)
    results["dc_offset"] = measurements.dc_offset(wl)
    results["stereo_correlation"] = measurements.correlation(wl, wr)

    # Impulse-specific
    if kind == "impulse":
        peak_i = max(range(len(wl)), key=lambda i: abs(wl[i]))
        # Head: window around the impulse peak
        head_start = max(0, peak_i - 16)
        head_end = min(len(wl), peak_i + 128)
        head_rms = measurements.rms(wl[head_start:head_end])
        # Tail: from 256 samples after peak to end
        tail_start = min(len(wl) - 1, peak_i + 256)
        tail_rms = measurements.rms(wl[tail_start:])
        results["tail_rms_ratio"] = tail_rms / head_rms if head_rms > 0 else 999
        # Decay rates (use post-peak portion for clean impulse response)
        rates = measurements.decay_rates(wl[peak_i:], sr)
        for lo, hi, rate, _r2 in rates:
            key = f"decay_{int(lo)}_{int(hi)}_db_s".replace(" ", "")
            results[key] = rate

    # Alias (SoloConsole/DRAGON only)
    if proc_key in ("soloconsole", "dragon") and args.validate_alias:
        sweep_sig = tonegen.sweep(sr, 20.0, sr / 2.0 * 0.95,
                                  min(2.0, dur), amp=0.5)
        for os_val, label in ((1, "1x"), (2, "2x")):
            a_proc = factory()
            if hasattr(a_proc, 'os'):
                a_proc.os = os_val
            if proc_key == "dragon":
                a_proc.wfPhase = 0.0
                a_proc.wf = 0.0
                a_proc.hissLevel = 0.0
            a_wl, _ = a_proc.process(list(sweep_sig), [0.0] * len(sweep_sig))
            t, f, fr = spectrogram(a_wl, sr, fft_size=1024, max_frames=600)
            af = alias_floor(t, f, fr, sr / 2.0, 20.0, sr / 2.0 * 0.95)
            results[f"alias_{label}_dbfs"] = af["alias_peak_db"]

    # Clamp count (Material Memory)
    if hasattr(proc, 'clampCount'):
        results["clamp_count"] = proc.clampCount

    # Latency (via impulse peak, not first non-zero -- DC-block/filter
    # ringing can put tiny energy before the true delay line output).
    if "latency_samples" in spec.get("targets", {}):
        imp = tonegen.impulse(sr, 0.1, pos=0.0, amp=1.0)
        il, _ = factory().process(list(imp), [0.0] * len(imp))
        peak_i = max(range(len(il)), key=lambda i: abs(il[i]))
        results["latency_samples"] = peak_i

    # Validate
    all_pass = True
    lines = [
        f"# Validate -- {spec.get('label', proc_key)}",
        "",
        f"- Targets: `{args.targets}`",
        f"- Test signal: {kind} {freq:g} Hz, {amp} amp, {dur:g} s",
        f"- Sample rate: {sr} Hz",
        "",
        "| Metric | Value | Target | Result |",
        "|---|---|---|---|",
    ]

    for metric, spec_bound in spec.get("targets", {}).items():
        val = results.get(metric)
        if val is None:
            lines.append(f"| {metric} | - | {spec_bound.get('desc', '')} | [skipped] |")
            continue

        passed = True
        target_desc = ""
        if "equal" in spec_bound:
            passed = val == spec_bound["equal"]
            target_desc = f"= {spec_bound['equal']}"
        else:
            if "min" in spec_bound and val < spec_bound["min"]:
                passed = False
            if "max" in spec_bound and val > spec_bound["max"]:
                passed = False
            parts = []
            if "min" in spec_bound:
                parts.append(f">= {spec_bound['min']}")
            if "max" in spec_bound:
                parts.append(f"<= {spec_bound['max']}")
            target_desc = ", ".join(parts)

        if not passed:
            all_pass = False

        fmt = f"{val:.2f}" if isinstance(val, float) else str(val)
        icon = "PASS" if passed else "FAIL"
        desc = spec_bound.get("desc", "")
        lines.append(f"| {metric} | {fmt} | {target_desc} ({desc}) | {icon} |")

    lines += ["",
              f"**Result: {'ALL PASS' if all_pass else 'SOME FAILURES - review above'}**",
              ""]

    if spec.get("validation_notes"):
        lines += ["### Notes", "", spec["validation_notes"], ""]

    report = "\n".join(lines) + "\n"
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
        print(f"report written to {args.report}")
    else:
        print(report)

    return 0 if all_pass else 1


# ------------------------------------------------------- equivalence ----

def cmd_equivalence(args: argparse.Namespace) -> int:
    """Port-equivalence: compare render output against golden reference."""
    import json as _json

    if args.all:
        reports = equivalence.run_all(args.targets_dir)
        if not reports:
            # Try project-root-relative path
            from pathlib import Path as _Path
            alt = str(_Path(__file__).resolve().parent.parent.parent / "reference" / "targets")
            reports = equivalence.run_all(alt)
    elif args.generate and args.processor:
        # Generate golden reference
        kwargs = _build_kwargs(args)
        spec = equivalence.SIGNAL_SPECS.get(
            args.equivalence_signal, equivalence.SIGNAL_SPECS["sine1k"]
        )
        left, right = equivalence._generate_signal(spec, args.sr)
        wl, wr, elapsed = equivalence.render_processor(
            args.processor, args.sr, left, right, **kwargs
        )
        ref_dir = args.ref_dir or "reference/targets/equivalence_refs"
        path = equivalence.save_reference(
            ref_dir, args.processor, args.equivalence_signal,
            args.sr, wl, wr, kwargs, spec,
        )
        print(f"Reference saved: {path}")
        print(f"  Samples: {len(wl)}  Render time: {elapsed:.4f}s")
        return 0
    elif args.processor:
        kwargs = _build_kwargs(args)
        report = equivalence.run_single(
            args.processor, args.equivalence_signal, args.sr,
            processor_kwargs=kwargs,
            reference_dir=args.ref_dir,
            ref_path=args.ref_path,
            no_pcm=args.no_pcm,
            latency_hint=args.latency_hint,
        )
        if args.report:
            Path(args.report).write_text(
                equivalence.format_report(report, verbose=args.verbose),
                encoding="utf-8",
            )
            print(f"report written to {args.report}")
        else:
            print(equivalence.format_report(report, verbose=args.verbose))
        return 0 if report.is_perceptually_identical else 1
    else:
        print("error: specify a processor or use --all", file=sys.stderr)
        return 1

    if args.report:
        Path(args.report).write_text(
            equivalence.format_summary_table(reports),
            encoding="utf-8",
        )
        print(f"report written to {args.report}")
    else:
        print(equivalence.format_summary_table(reports))

    failures = sum(1 for r in reports if not r.is_perceptually_identical)
    return 0 if failures == 0 else 1


def _build_kwargs(args: argparse.Namespace) -> dict:
    """Extract processor constructor kwargs from CLI args."""
    kwargs: dict = {}
    if args.drive is not None:
        kwargs["drive"] = float(args.drive)
    if args.console_type is not None:
        kwargs["console_type"] = args.console_type
    if args.chx_output is not None:
        kwargs["output"] = float(args.chx_output)
    return kwargs


# ------------------------------------------------------------- device ----

def _fmt_status(report: dict) -> str:
    lines = ["# Device status - RootlessJamesDSP target", ""]
    if not report.get("connected"):
        lines += ["- **No device connected** (no `adb devices` entry in `device` state).", ""]
        return "\n".join(lines) + "\n"
    lines += [
        f"- Model: {report.get('model') or '?'}",
        f"- Android: {report.get('android') or '?'} (SDK {report.get('sdk') or '?'})",
        f"- Root: {'yes' if report.get('root') else 'no'}",
        "",
    ]
    variants = report.get("variants", {})
    if not variants:
        lines += ["No RootlessJamesDSP variants installed.", ""]
        return "\n".join(lines) + "\n"
    lines += ["## Installed variants", ""]
    for variant, entry in variants.items():
        lines.append(f"### {variant} - `{entry['package']}`")
        slots = entry.get("slots", {})
        if slots:
            lines += ["", "| Slot | Liveprog file | Enabled |", "|---|---|---|"]
            for slot in sorted(slots):
                s = slots[slot]
                lines.append(
                    f"| {slot} | `{s.get('file') or '-'}` | "
                    f"{s.get('enable') if s.get('enable') is not None else '-'} |"
                )
        pid = entry.get("engine_pid")
        if pid is not None:
            cpu = entry.get("cpu_percent")
            cpu_s = f"{cpu:.2f}% of one core" if cpu is not None else "n/a"
            lines.append(f"- Engine: running (pid {pid}, {cpu_s})")
        else:
            lines.append("- Engine: not running (spawns only while audio plays)")
        lines.append("")
    return "\n".join(lines) + "\n"


def _fmt_deploy(res: dict) -> str:
    lines = [
        "# Deploy - processor to device",
        "",
        f"- Processor: `{res['local']}`",
        f"- Variant: `{res['package']}` (slot {res['slot']})",
        f"- Remote: `{res['remote_file']}`",
        f"- Liveprog ref: `{res['liveprog_ref']}` (enabled: {res['enable']})",
    ]
    if res.get("variant") == "normal" and res["slot"] > 1:
        lines.append("- Warning: the Normal variant only has one liveprog slot.")
    lines.append("")
    if res["dry_run"]:
        lines += ["## Would run", "", "```bash"] + res["commands"] + ["```", ""]
    elif res.get("ok"):
        lines += [
            f"- Push: ok",
            f"- Pref written: `{res['liveprog_ref']}`",
            "- Reload: pause/resume playback or toggle the effect to force the engine to re-read the file.",
            "",
        ]
    else:
        lines.append(f"- Push failed: {res.get('push_out', '')}")
    return "\n".join(lines) + "\n"


def cmd_device(args: argparse.Namespace) -> int:
    device.TARGET_SERIAL = getattr(args, "serial", None)
    if args.device_cmd == "status":
        md = _fmt_status(device.status())
        if args.report:
            Path(args.report).write_text(md, encoding="utf-8")
            print(f"report written to {args.report}")
        else:
            print(md)
        return 0

    if args.device_cmd == "deploy":
        res = device.deploy(
            args.processor, args.variant, args.slot, enable=not args.disable, dry_run=args.dry_run
        )
        md = _fmt_deploy(res)
        if args.report:
            Path(args.report).write_text(md, encoding="utf-8")
            print(f"report written to {args.report}")
        else:
            print(md)
        return 0 if (args.dry_run or res.get("ok")) else 1

    if args.device_cmd == "push-liveprog":
        try:
            res = device.push_liveprog_files(
                [Path(path) for path in args.files], args.variant, dry_run=args.dry_run
            )
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        lines = [
            "# Push LiveProg files",
            "",
            f"- Variant: `{res['package']}`",
            f"- Remote directory: `{res['remote_dir']}`",
            "",
        ]
        for entry in res["files"]:
            state = "dry run" if args.dry_run else ("verified" if entry["verified"] else "failed")
            lines.append(f"- `{entry['local']}` -> `{entry['remote']}`: {state}")
        print("\n".join(lines))
        return 0 if (args.dry_run or res["ok"]) else 1

    if args.device_cmd == "cpu":
        pkg = device.VARIANT_PACKAGES[args.variant]
        cpu, pid = device.cpu_percent(pkg, window=args.window)
        lines = [
            "# Engine CPU",
            "",
            f"- Variant: `{pkg}`",
            f"- Engine process: {'running (pid ' + str(pid) + ')' if pid else 'not running (no audio playing)'}",
        ]
        if cpu is not None:
            lines.append(f"- CPU: {cpu:.2f}% of one core (over {args.window:g} s)")
        md = "\n".join(lines) + "\n"
        if args.report:
            Path(args.report).write_text(md, encoding="utf-8")
            print(f"report written to {args.report}")
        else:
            print(md)
        return 0

    if args.device_cmd == "audio-check":
        res = device.audio_path_check()
        effects = res["effects"]
        sessions = res["sessions"]
        lines = [
            "# Device audio-path check",
            "",
            f"- Media session reported: {sessions['reported']}",
            f"- Media playback active: {sessions['playing']}",
            f"- Media packages: {', '.join(sessions['packages']) if sessions['packages'] else '-'}",
            f"- AudioFlinger effect-chain counts: {effects['counts'] if effects['reported'] else 'unknown'}",
            f"- Verified media DSP path: {res['media_path_ready']}",
        ]
        if res.get("effects_error"):
            lines.append(f"- AudioFlinger error: {res['effects_error']}")
        if res.get("sessions_error"):
            lines.append(f"- Media-session error: {res['sessions_error']}")
        md = "\n".join(lines) + "\n"
        if args.report:
            Path(args.report).write_text(md, encoding="utf-8")
            print(f"report written to {args.report}")
        else:
            print(md)
        return 0 if res.get("ok") else 1

    if args.device_cmd == "capture":
        res = device.capture(
            args.infile, args.out,
            preset=args.preset, dur_s=args.cap_dur,
            require_media_path=args.require_media_path,
            dry_run=args.dry_run,
        )
        lines = [
            "# Device capture",
            "",
            f"- Input: `{args.infile}`",
            f"- Output: `{args.out}`",
            f"- Preset: {args.preset}",
            f"- Media path required: {args.require_media_path}",
            f"- Dry run: {args.dry_run}",
        ]
        if res.get("dry_run"):
            lines += [
                "",
                "**Dry run -- no commands executed.** The following would run:",
                "",
                "```bash",
            ]
            for cmd in res.get("commands", []):
                lines.append(cmd)
            lines += [
                "```",
            ]
        elif res.get("ok"):
            lines += [
                "",
                "| Metric | Value |",
                "|---|---|",
                f"| Sample rate | {res.get('sr', '?')} Hz |",
                f"| Channels | {res.get('channels', '?')} |",
                f"| Frames captured | {res.get('frames_captured', '?')} |",
                f"| Peak sample | {res.get('peak_sample', 0.0):.4f} |",
                "",
                "**Capture successful.**",
            ]
        else:
            lines += [
                "",
                f"**Capture failed:** {res.get('error', 'unknown error')}",
            ]
        md = "\n".join(lines) + "\n"
        if args.report:
            Path(args.report).write_text(md, encoding="utf-8")
            print(f"report written to {args.report}")
        else:
            print(md)
        return 0 if res.get("ok") else 1

    if args.device_cmd == "connect":
        res = device.connect_wireless(
            pair_host=args.pair_host,
            pair_port=args.pair_port,
            pair_code=args.pair_code,
            reconnect=args.reconnect,
            selector=args.selector,
        )
        lines = [
            "# Wireless debug connect",
            "",
        ]
        if args.reconnect:
            lines.append(f"- Mode: reconnect")
        else:
            lines.append(f"- Pair host: {res.get('pair_host', '?')}:{res.get('pair_port', '?')}")
        lines += [
            f"- Connect result: {res.get('connect_out', '?')}",
        ]
        if res.get("mdns_connect_count", 0) > 0:
            lines.append(f"- mDNS discovered: {res['mdns_connect_count']} device(s)")
        if res.get("error"):
            lines.append(f"- Error: {res['error']}")
        lines += ["",
                   "**Success! Device connected.**" if res.get("ok")
                   else "**Failed.** Try again or use --pair-host <ip> --pair-port <port> --code <code>.",
                   ""]
        md = "\n".join(lines) + "\n"
        if res.get("ok") and getattr(args, 'storm_check', False):
            try:
                import importlib, sys
                rjdsp_path = str(Path(__file__).resolve().parent.parent / "rjdsp_eel")
                if rjdsp_path not in sys.path:
                    sys.path.insert(0, rjdsp_path)
                storm = importlib.import_module("storm")
                storm_report = storm.check_device(serial=getattr(args, 'serial', None))
                if storm_report:
                    report_str = storm.format_report(storm_report)
                    md += "\n## Apply-Storm Diagnostic\n\n" + report_str + "\n"
            except Exception as ex:
                md += f"\n## Apply-Storm Diagnostic\n\n- Error loading storm detector: {ex}\n"
        if args.report:
            Path(args.report).write_text(md, encoding="utf-8")
            print(f"report written to {args.report}")
        else:
            print(md)
        return 0 if res.get("ok") else 1

    return 2


# ----------------------------------------------------------------- main ----

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="analyze",
        description="EELVault audio analysis workbench (Python stdlib only).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("tone", help="generate a test-signal WAV")
    t.add_argument("--out", required=True, help="output WAV path")
    t.add_argument("--kind", choices=["sine", "sweep", "impulse", "noise", "twotone"], default="sine")
    t.add_argument("--sr", type=int, default=48000, help="sample rate (default 48000)")
    t.add_argument("--dur", type=float, default=5.0, help="duration in seconds")
    t.add_argument("--freq", type=float, default=1000.0, help="frequency in Hz (sweep start)")
    t.add_argument("--f1", type=float, default=20000.0, help="sweep end frequency in Hz")
    t.add_argument("--amp", type=float, default=0.5, help="peak amplitude (0..1)")
    t.add_argument("--pos", type=float, default=0.1, help="impulse position as fraction of duration")
    t.add_argument("--harmonics", type=parse_harmonics, default=(),
                   help="sine overtones as 'k:amp,k:amp' (e.g. 2:0.02,3:0.015)")

    m = sub.add_parser("measure", help="measure a WAV file")
    m.add_argument("infile")
    m.add_argument("--report", help="write markdown report to this path (default: stdout)")
    m.add_argument("--spectrogram", help="write spectrogram PNG to this path")
    m.add_argument("--cqt", help="write CQT spectrogram PNG to this path")
    m.add_argument("--fft-size", type=int, default=2048, dest="fft_size")
    m.add_argument("--f0", type=float, default=None, help="fundamental for THD+N measurement (Hz)")
    m.add_argument("--harmonics", action="store_true", help="show per-harmonic breakdown (H2-H10)")
    m.add_argument("--imd", action="store_true", help="measure SMPTE intermodulation distortion")
    m.add_argument("--imd-low", type=float, default=60.0, dest="imd_low", help="IMD low frequency (default 60 Hz)")
    m.add_argument("--imd-high", type=float, default=7000.0, dest="imd_high", help="IMD high frequency (default 7 kHz)")
    m.add_argument("--decay", action="store_true", help="measure per-band decay rates from impulse response")
    m.add_argument("--crest-hist", action="store_true", help="show crest factor histogram")
    m.add_argument("--crest-window", type=float, default=100.0, dest="crest_window",
                   help="crest histogram window in ms (default 100)")
    m.add_argument("--crest-bucket", type=float, default=0.5, dest="crest_bucket",
                   help="crest histogram bucket width in dB (default 0.5)")
    m.add_argument("--max-frames", type=int, default=1200, dest="max_frames")

    c = sub.add_parser("compare", help="compare two WAV files (dry vs wet)")
    c.add_argument("dry")
    c.add_argument("wet")
    c.add_argument("--report", help="write markdown report to this path (default: stdout)")
    c.add_argument("--overlay", help="write spectrum-overlay PNG to this path")
    c.add_argument("--diff-surface", help="write spectral difference surface PNG to this path")
    c.add_argument("--fft-size", type=int, default=2048, dest="fft_size")
    c.add_argument("--no-level-match", action="store_true", dest="no_level_match")
    c.add_argument("--max-lag", type=float, default=0.1, dest="max_lag",
                   help="max delay searched, in seconds (default 0.1)")

    r = sub.add_parser("render", help="render a WAV through a processor model")
    r.add_argument("processor", choices=["soloconsole", "dragon", "stillroom", "anima", "materialmemory"],
                   help="processor model to use (soloconsole, dragon, stillroom, anima, or materialmemory)")
    r.add_argument("infile")
    r.add_argument("--out", required=True, help="output WAV path")
    r.add_argument("--report", help="write markdown report to this path (default: stdout)")
    r.add_argument("--compare", action="store_true",
                   help="include a dry-vs-wet comparison section")
    r.add_argument("--overlay", help="spectrum-overlay PNG of dry vs wet (implies comparison)")
    r.add_argument("--spectrogram", help="spectrogram PNG of the wet output")
    r.add_argument("--fft-size", type=int, default=2048, dest="fft_size")
    r.add_argument("--f0", type=float, default=None,
                   help="fundamental for THD+N of the wet output (Hz)")
    r.add_argument("--max-lag", type=float, default=0.1, dest="max_lag",
                   help="max delay searched in comparison, in seconds")
    r.add_argument("--max-frames", type=int, default=1200, dest="max_frames")
    r.add_argument("--input", type=float, default=0.0, dest="input_db", help="input gain (dB)")
    r.add_argument("--drive", type=float, default=6.0, dest="drive_db", help="drive (dB)")
    r.add_argument("--even", type=float, default=25.0, dest="even_pct", help="even harmonics (percent)")
    r.add_argument("--bass", type=float, default=0.0, dest="bass_db", help="bass shelf (dB)")
    r.add_argument("--treble", type=float, default=0.0, dest="treble_db", help="treble shelf (dB)")
    r.add_argument("--output", type=float, default=0.0, dest="output_db", help="output gain (dB)")
    r.add_argument("--os", type=int, choices=[1, 2], default=2, help="oversampling: 1x or 2x")
    r.add_argument("--mix", type=float, default=100.0, dest="mix_pct",                   help="dry/wet mix (percent)")

    r.add_argument("--style", type=int, choices=[0, 1, 2, 3], default=0,
                   help="saturator style: 0 polysoft, 1 foldback, 2 asymmetric, 3 bitcrush")
    r.add_argument("--glue", type=int, choices=[0, 1], default=0, help="console glue: 0 off, 1 on")
    r.add_argument("--glue-amount", type=float, default=50.0, dest="glue_amount",
                   help="glue amount (percent)")
    r.add_argument("--dragon-drive", type=float, default=3.0, dest="dragon_drive",
                   help="DRAGON record drive (dB)")
    r.add_argument("--dragon-bias", type=float, default=3.0, dest="dragon_bias",
                   help="DRAGON tape bias")
    r.add_argument("--dragon-comp", type=float, default=2.0, dest="dragon_comp",
                   help="DRAGON tape compression (dB)")
    r.add_argument("--dragon-wf", type=float, default=1.0, dest="dragon_wf",
                   help="DRAGON wow/flutter depth")
    r.add_argument("--dragon-bump", type=float, default=1.0, dest="dragon_bump",
                   help="DRAGON LF contour (dB)")
    r.add_argument("--dragon-rolloff", type=float, default=3.5, dest="dragon_rolloff",
                   help="DRAGON HF rolloff (dB)")
    r.add_argument("--dragon-hiss", type=float, default=-82.0, dest="dragon_hiss",
                   help="DRAGON tape hiss (dBFS)")
    r.add_argument("--dragon-trim", type=float, default=0.0, dest="dragon_trim",
                   help="DRAGON output trim (dB)")
    r.add_argument("--stillroom-space", type=float, default=42.0, dest="stillroom_space",
                   help="STILLROOM space (percent)")
    r.add_argument("--stillroom-depth", type=float, default=36.0, dest="stillroom_depth",
                   help="STILLROOM depth (percent)")
    r.add_argument("--stillroom-wet", type=float, default=24.0, dest="stillroom_wet",
                   help="STILLROOM wet send (percent)")
    r.add_argument("--stillroom-tone", type=float, default=56.0, dest="stillroom_tone",
                   help="STILLROOM tone (percent)")
    r.add_argument("--mm-excite", type=float, default=42.0, dest="mm_excite",
                   help="Material Memory excite (percent)")
    r.add_argument("--mm-material", type=float, default=48.0, dest="mm_material",
                   help="Material Memory material (percent)")
    r.add_argument("--mm-mix", type=float, default=65.0, dest="mm_mix",
                   help="Material Memory mix (percent)")
    r.add_argument("--mm-output", type=float, default=0.0, dest="mm_output",
                   help="Material Memory output gain (dB)")
    r.add_argument("--harmonics", action="store_true", help="show per-harmonic breakdown in report")
    r.add_argument("--imd", action="store_true", help="measure SMPTE IMD on wet output")
    r.add_argument("--imd-low", type=float, default=60.0, dest="imd_low", help="IMD low frequency (default 60 Hz)")
    r.add_argument("--imd-high", type=float, default=7000.0, dest="imd_high", help="IMD high frequency (default 7 kHz)")
    r.add_argument("--cqt", help="write CQT spectrogram PNG to this path")
    r.add_argument("--decay", action="store_true", help="measure per-band decay rates on wet output")
    r.add_argument("--alias", action="store_true", help="measure alias floor via 1x/2x sweep comparison")
    r.add_argument("--diff-surface", help="write spectral difference surface PNG to this path")

    b = sub.add_parser("bench", help="run all processor models and produce a comparison table")
    b.add_argument("infile", nargs="?", help="input WAV file (optional with --auto-tone)")
    b.add_argument("--report", help="write markdown report to this path (default: stdout)")
    b.add_argument("--auto-tone", action="store_true", help="auto-generate a test tone instead of reading a WAV")
    b.add_argument("--tone-kind", choices=["sine", "sweep", "impulse", "noise"], default="sine", help="tone kind for --auto-tone")
    b.add_argument("--sr", type=int, default=48000, help="sample rate for auto tone")
    b.add_argument("--freq", type=float, default=1000.0, help="tone frequency (sweep start)")
    b.add_argument("--f1", type=float, default=20000.0, help="sweep end frequency")
    b.add_argument("--amp", type=float, default=0.5, help="tone amplitude")
    b.add_argument("--bench-dur", type=float, default=2.0, dest="bench_dur", help="tone duration for --auto-tone")
    b.add_argument("--seed", type=int, default=7, help="noise seed")
    b.add_argument("--f0", type=float, default=None, help="fundamental for THD+N (auto-detected if omitted)")

    v = sub.add_parser("validate", help="validate a processor against JSON reference targets")
    v.add_argument("targets", help="path to a reference/targets/<processor>.json spec")
    v.add_argument("--report", help="write markdown report to this path (default: stdout)")
    v.add_argument("--validate-alias", action="store_true", dest="validate_alias",
                   help="also run alias-floor measurement (SoloConsole/DRAGON only, slower)")

    e = sub.add_parser("equivalence", help="port-equivalence check: compare render output against golden reference")
    e.add_argument("processor", nargs="?", choices=list(FACTORY), default=None,
                   help="processor to check (omit with --all to run all)")
    e.add_argument("--ref", default=None, dest="ref_path",
                   help="path to a reference JSON file (generated by --generate)")
    e.add_argument("--ref-dir", default=None, dest="ref_dir",
                   help="directory containing generated references")
    e.add_argument("--generate", action="store_true",
                   help="generate a golden reference from the current Python model")
    e.add_argument("--signal", choices=list(SIGNAL_SPECS), default="sine1k", dest="equivalence_signal",
                   help="test signal to use")
    e.add_argument("--sr", type=int, default=48000, help="sample rate")
    e.add_argument("--all", action="store_true",
                   help="run equivalence on all processors with reference targets")
    e.add_argument("--targets-dir", default="reference/targets", dest="targets_dir",
                   help="directory containing target JSON files (with --all)")
    e.add_argument("--report", help="write markdown report to this path (default: stdout)")
    e.add_argument("--verbose", action="store_true", help="include kwargs and reference path in report")
    # ChannelX-specific kwargs
    e.add_argument("--drive", type=float, default=None,
                   help="ChannelX drive parameter (0-200)")
    e.add_argument("--console-type", type=int, default=None, dest="console_type",
                   help="ChannelX console type (0-4)")
    e.add_argument("--output", type=float, default=None, dest="chx_output",
                   help="ChannelX output level")
    e.add_argument("--no-pcm", action="store_true", dest="no_pcm",
                   help="compare directly in memory (skip float32 PCM roundtrip for true bit-identical check)")
    e.add_argument("--latency-hint", type=int, default=None, dest="latency_hint",
                   help="manual latency offset in samples (overrides cross-correlation for delay-line processors)")

    d = sub.add_parser("device", help="device orchestration (Tier 3, rooted OnePlus)")
    dd = d.add_subparsers(dest="device_cmd", required=True)

    def _add_serial(p: argparse.ArgumentParser) -> None:
        p.add_argument("--serial", default=None, help="target this specific adb serial")

    ds = dd.add_parser("status", help="report device + RJDSP variant state")
    ds.add_argument("--report", help="write markdown report to this path (default: stdout)")
    _add_serial(ds)

    dp = dd.add_parser("deploy", help="push a processor .eel and set its liveprog slot")
    dp.add_argument("processor", choices=list(device.PROCESSORS))
    dp.add_argument("--variant", choices=list(device.VARIANT_PACKAGES), default="normal")
    dp.add_argument("--slot", type=int, choices=[1, 2, 3, 4], default=1)
    dp.add_argument("--disable", action="store_true", help="set liveprog_enable to false")
    dp.add_argument("--dry-run", action="store_true",
                    help="print the commands without touching the device")
    dp.add_argument("--report", help="write markdown report to this path (default: stdout)")
    _add_serial(dp)

    dpush = dd.add_parser("push-liveprog", help="push EEL files and verify hashes without editing app preferences")
    dpush.add_argument("files", nargs="+")
    dpush.add_argument("--variant", choices=list(device.VARIANT_PACKAGES), default="v4a")
    dpush.add_argument("--dry-run", action="store_true")
    _add_serial(dpush)

    dc = dd.add_parser("cpu", help="sample the running engine CPU percentage")
    dc.add_argument("--variant", choices=list(device.VARIANT_PACKAGES), default="normal")
    dc.add_argument("--window", type=float, default=1.0, help="sample window in seconds")
    dc.add_argument("--report", help="write markdown report to this path (default: stdout)")
    _add_serial(dc)

    dcheck = dd.add_parser("audio-check", help="inspect media sessions and AudioFlinger effect chains")
    dcheck.add_argument("--report", help="write markdown report to this path (default: stdout)")
    _add_serial(dcheck)

    dcap = dd.add_parser("capture", help="play a WAV through the device and capture processed audio")
    dcap.add_argument("infile", help="WAV file to play through the device")
    dcap.add_argument("--out", required=True, help="output WAV path for captured audio")
    dcap.add_argument("--preset", type=int, default=0, help="AAudio capture preset (0=default, try 0-10)")
    dcap.add_argument("--dur", type=float, default=None, dest="cap_dur",
                      help="capture duration in seconds (default: input length + 1)")
    dcap.add_argument("--require-media-path", action="store_true",
                      help="refuse capture unless a playing media session and effect chain are detected")
    dcap.add_argument("--dry-run", action="store_true",
                      help="print the commands without touching the device")
    dcap.add_argument("--report", help="write markdown report to this path (default: stdout)")
    _add_serial(dcap)

    dcon = dd.add_parser("connect", help="pair + connect a wireless debugging device")
    dcon.add_argument("--pair-host", help="pairing IP address")
    dcon.add_argument("--pair-port", type=int, help="pairing port")
    dcon.add_argument("--code", dest="pair_code", help="pairing code (prompted if omitted)")
    dcon.add_argument("--reconnect", action="store_true",
                      help="skip pairing; reconnect to an already-paired device via mDNS")
    dcon.add_argument("--select", dest="selector",
                      help="select an mDNS device by serial, IP, port, or model hint")
    dcon.add_argument("--storm-check", action="store_true", dest="storm_check",
                      help="after connect, scan logcat for apply-storm patterns (ViPER crash diagnostic)")
    dcon.add_argument("--report", help="write markdown report to this path (default: stdout)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "tone":
        return cmd_tone(args)
    if args.cmd == "measure":
        return cmd_measure(args)
    if args.cmd == "compare":
        return cmd_compare(args)
    if args.cmd == "render":
        return cmd_render(args)
    if args.cmd == "bench":
        return cmd_bench(args)
    if args.cmd == "validate":
        return cmd_validate(args)
    if args.cmd == "equivalence":
        return cmd_equivalence(args)
    if args.cmd == "device":
        return cmd_device(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
