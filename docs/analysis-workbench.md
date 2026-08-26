# Audio Analysis Workbench — plan

- **Date:** 2026-08-23
- **Status:** v0.25.3 — measurement depth layer built (harmonics, IMD, CQT, decay, alias, bench, diff surface, crest histogram); v0.3b post-DSP capture pending a helper binary; v0.4 reference library in progress
- **Home:** `tools/analysis/` — CLI entry `tools/analysis/analyze.py`
- **Convention:** Python 3 stdlib only, `unittest` tests (84 tests), Markdown reports, PNG plots

## Problem

The authoring loop for EELVault processors is blind in one direction: the
audit harnesses prove a script is *structurally* sound (bounded, stable,
correct latency, parity with reference math), and the human ear test passes
judgment on the *sound*. Nothing turns sound into numbers we can iterate on:
a coefficient change is judged by listening, not by measurement.

The workbench closes that loop. It measures audio (spectrum, dynamics,
distortion, delay, stereo), compares renders against references, and —
in later tiers — runs the actual `.eel` files and captures the actual device,
so every design decision can be driven by a number instead of a guess.

## Usage

```
# ── test signals ──
python tools/analysis/analyze.py tone     --out sine.wav --kind sine --freq 1000 --dur 5
python tools/analysis/analyze.py tone     --out sweep.wav --kind sweep --freq 20 --f1 20000
python tools/analysis/analyze.py tone     --out twotone.wav --kind twotone --freq 60 --f1 7000

# ── measure ──
python tools/analysis/analyze.py measure  sine.wav --report report.md --spectrogram spec.png --f0 1000
python tools/analysis/analyze.py measure  sine.wav --f0 1000 --harmonics          # per-harmonic H2–H10
python tools/analysis/analyze.py measure  twotone.wav --imd                        # SMPTE intermodulation
python tools/analysis/analyze.py measure  impulse.wav --decay                      # per-band decay rates
python tools/analysis/analyze.py measure  compressed.wav --crest-hist              # crest factor histogram
python tools/analysis/analyze.py measure  sweep.wav --cqt sweep-cqt.png            # CQT spectrogram

# ── compare ──
python tools/analysis/analyze.py compare  dry.wav wet.wav --report diff.md --overlay overlay.png
python tools/analysis/analyze.py compare  dry.wav wet.wav --diff-surface diff.png  # per-bin spectral diff

# ── render ──
python tools/analysis/analyze.py render   soloconsole dry.wav --out wet.wav --report r.md --compare --f0 1000
python tools/analysis/analyze.py render   soloconsole dry.wav --out wet.wav --alias              # alias floor 1x/2x
python tools/analysis/analyze.py render   dragon dry.wav --out dragon.wav --report dragon.md --compare --f0 1000 --dragon-drive 6
python tools/analysis/analyze.py render   materialmemory dry.wav --out mm.wav --report mm.md --compare

# ── bench ──
python tools/analysis/analyze.py bench    --auto-tone --tone-kind sine --freq 375 --bench-dur 2   # all 5 processors
python tools/analysis/analyze.py bench    my-recording.wav --report bench.md                      # from WAV
python tools/analysis/analyze.py validate bench.md --targets reference/targets.json               # check vs targets

# ── device ──
python tools/analysis/analyze.py device   status
python tools/analysis/analyze.py device   deploy soloconsole --variant v4a --slot 1
python tools/analysis/analyze.py device   cpu --variant v4a
```

## Tiers

### Tier 0 — Measurement engine (v0.1, built)

Measure any WAV file:

- Overview stats: peak / RMS / crest (dBFS), DC offset, duration, stereo correlation
- Dominant spectral peak; mean level in nine standard bands (20 Hz–20 kHz)
- THD+N at a given fundamental (`--f0`)
- Spectrogram PNG (log-frequency heatmap) with `--spectrogram`

### Tier 1 — Comparison (v0.1, built)

`compare dry.wav wet.wav` — the "did my change do what I intended?" instrument.

- Level-match wet to dry; report the applied gain
- Estimate wet-vs-dry delay via FFT cross-correlation (sample-accurate)
- Band-by-band level deltas plus overall peak/RMS/crest deltas
- Spectrum-overlay PNG (dry blue, wet red)

### Tier 2 — Offline render (v0.2, built — five processor models)

Run the *actual* `.eel` files on the PC so "wet" is a real processor output:

- Built: `tools/analysis/processors.py` — line-by-line Python ports of
  `dsp/soloconsole/soloconsole.eel` v0.4.0, `dsp/dragon/dragon.eel` v1.0.0,
  `dsp/stillroom/stillroom.eel` v0.1.0, `dsp/anima/anima.eel` v1.0.2,
  and `dsp/materialmemory/materialmemory.eel` P0.1 Matter.
  Material Memory includes six-mode damped two-state resonators, body/edge
  excitation decomposition, energy-preserving Givens coupling, modal emission
  compensation (D9), parameter smoothing, and emergency containment.
  SoloConsole includes 2x polyphase
  oversampling (32-tap halfband, fused even/odd phases), the four saturator
  styles, RBJ bass/treble shelves, transformer one-pole, soft ceiling, 5 Hz
  DC blockers at both rates, the 15-sample dry-path delay, and envelope-
  follower glue. DRAGON includes linked tape compression, tanh saturation,
  the 12-sample W&F delay, calibrated replay EQ, shaped hiss, and output
  protection. STILLROOM includes six interpolated early reflections,  air absorption, five-stage diffusion, and mono-safe side injection. ANIMA
  includes mixed-harmonic saturation, program-dependent compression, auto
  makeup, micro-flutter, width lift, and safety limiting. `render` runs a WAV
  through any of the four models and can auto-compare dry vs wet

  (level-matched, delay, band deltas, overlay) plus a wet spectrogram.
- Verified by tests: DRAGON output is bit-identical to the audit harness's
  deterministic reference model; its impulse response begins at sample 12 and
  output remains bounded. STILLROOM matches its audit reference, preserves the
  direct path at Wet=0, and cancels spatial energy under mono summing.
  SoloConsole halfband taps are bit-identical to the audit harness's
  reconstruction, the impulse response peaks at exactly base-rate sample 15
  on both dry and wet paths, the 2x path measures +15 samples over 1x, and
  default settings are transparent at low level while adding measurable
  harmonics when driven (demo: THD+N 12.3 % at 1 kHz, drive 6 dB).
- Material Memory: render model built and validated (parity with audit
  Engine within 1e-10, CLI render end-to-end, determinism, safety bounds,
  mono/stereo consistency).
- Material Memory: render model built and validated (parity with audit
  Engine within 1e-10, CLI render end-to-end, determinism, safety bounds,
  mono/stereo consistency).
- Alternative (still open): drive a real EEL2 interpreter (the Cockos WDL
  reference C++ implementation, or a JS port).

### Tier 3 — Device orchestration + capture (v0.3 in progress)

The device tier, in two parts:

**3a — Orchestration (built).** `tools/analysis/device.py` + `analyze.py device`
drive the rooted OnePlus over adb:

- `device status` — device identity, root state, installed RJDSP variants,
  each variant's liveprog slots (file + enabled), and the engine's presence
  and sampled CPU% (via `/proc/<pid>/stat`)
- `device deploy <processor> --variant normal|debug|v4a --slot 1-4` — push the
  `.eel` into the variant's Liveprog dir and write its `liveprog_file`/`enable`
  pref (root), fixing ownership + SELinux context; `--dry-run` previews it
- `device cpu --variant ...` — sample the running engine's CPU% of one core
- Automates most of the manual checklist in `docs/on-device-verification.md`.
  Uses `adb root` (no `su` wrapper), so no privilege wrapper is needed.

**3b — Post-DSP capture (pending a helper).** The remaining leg is pulling the
phone's *processed* audio back to the PC as a WAV to `measure`/`compare`. Probed
on the N200 (Android 16, SDK 36) on 2026-08-19:

- `screenrecord` v1.4 has **no** `--audio-source` — the documented route does
  not exist on this device.
- No tinyalsa tools (`tinymix`/`tinycap`/`arecord`) on the device; `toybox`
  has no audio applets.
- `audio.r_submix.default.so` IS present (32+64-bit), but reading it needs a
  HAL-level reader or an AudioPlaybackCapture helper.
- Only `anddea.youtube` is installed — no local-WAV player for test-signal
  delivery either.

So both legs (play test signal, capture post-DSP audio) need one external
helper. Two concrete options: (a) a static arm64 `tinycap`+`tinymix` binary
with a Qualcomm AFE loopback route, or (b) a small helper app/binary that
plays a WAV and taps the r_submix. This is the next milestone's decision point;
the orchestration above already removes the manual deploy/verify steps.

### Tier 2.5 — Measurement depth (v0.25, built)

Richer per-processor diagnostics beyond basic THD+N and band levels.

**Harmonic breakdown (`--harmonics`).** Per-harmonic levels H1–H10 with
dBc (dB relative to fundamental). Available on `measure` and `render`.
Essential for tuning DRAGON's tanh knee, ANIMA's mixed-harmonic saturation,
and SoloConsole's even-harmonics slider.

**SMPTE IMD (`--imd`).** Two-tone intermodulation (60 Hz + 7 kHz at 4:1
ratio). Narrow-band power measurement. Detects nonlinearity fingerprints
that THD+N misses. New `twotone` tone generator.

**Constant-Q Transform (`--cqt`).** Log-spaced musical-note bins (12
bins/octave default). Pure-Python sparse time-domain kernel — no dependency.
Reveals tonal structure smeared by linear STFT. Available on `measure`
and `render`.

**Decay rates (`--decay`).** Per-band exponential decay fit from impulse
response spectrograms. Reports dB/s per standard band with R² quality
metric. Built for Material Memory modal ringing validation.

**Alias floor (`--alias`).** Renders a log sweep through the processor at
1x and 2x, computes spectrograms, and reports peak alias level above the
noise floor. Uses a −60 dB audibility threshold and ±10-bin Hann-window
mask to isolate genuine foldback artifacts from window side lobes. Only
supported for SoloConsole and DRAGON (processors with an oversampling path).

**Spectral difference surface (`--diff-surface`).** Per-bin dB difference
between two spectra, overlaid as a green curve on the spectrum PNG. Reports
mean absolute difference in the markdown. Available on `compare` and
`render --compare`.

**Crest factor histogram (`--crest-hist`).** Per-window (100 ms) peak-to-RMS
ratio, bucketed into 0.5 dB steps. Reveals how a processor reshapes dynamics:
pure sine → 3 dB peak; heavy limiting → 0–1 dB peak; DRAGON tape compression
should shift the distribution downward smoothly.

**Bench subcommand.** Runs all five processor models on a single input (WAV
or auto-generated tone) and produces a comparison table: Peak, RMS, Crest,
THD+N, H2, and H3 — six metrics × five processors.

## Measurement catalog

| Measurement | Definition | Informs |
|---|---|---|
| Peak / RMS / crest | dBFS; peak-to-RMS ratio | Limiter headroom, loudness character |
| DC offset | mean sample value | Filter / DC-block correctness |
| Stereo correlation | Pearson(L, R) | STILLROOM mono-safety, width design |
| Band levels | mean dB in 9 bands | Tone balance, shelf/EQ targets |
| Dominant peak | max spectral bin | Oscillator / resonance sanity |
| THD+N @ f0 | harmonic power ratio | DRAGON / ANIMA saturation amount |
| H2–H10 breakdown | per-harmonic levels in dBc | Saturation harmonic profile, even/odd balance |
| SMPTE IMD | 60 Hz + 7 kHz sideband ratio | Intermodulation fingerprint |
| CQT spectrogram | log-spaced musical-note bins | Tonal artifacts, modal ringing |
| Decay rates | dB/s per band, R² fit quality | Material Memory resonator tuning |
| Alias floor | peak alias above noise, 1x vs 2x | SoloConsole oversampling tradeoff |
| Spectral diff surface | per-bin dB difference curve | EQ matching, filter design iteration |
| Crest histogram | bucketed peak-to-RMS distribution | Compression character, DRAGON tape squashing |
| Delay | FFT cross-correlation lag | SoloConsole 15-sample latency, engine latency |
| Spectrogram | time-frequency dB | Sweep response, alias images, LFO artifacts |

## The tuning loop

1. Generate or capture a reference (e.g., a real cassette recording for DRAGON).
2. `measure` the reference → target numbers (THD profile, crest, bands).
3. Render the candidate processor (Tier 2) or capture the device (Tier 3).
4. `compare` candidate vs reference → deltas.
5. Adjust coefficients until deltas shrink; keep the audit passing.

Per processor:

- **DRAGON:** match measured tape THD / crest / noise profile
- **ANIMA:** harmonic-profile and LFO-artifact checks in the spectrogram
- **SoloConsole:** alias-image inspection, 15-sample latency confirmation
- **STILLROOM:** stereo correlation, mono-sum cancellation
- **Material Memory:** transient/decay envelopes in the spectrogram

## Reference library (v0.4)

The reference library defines expected performance bounds for each processor
at default settings. A `validate` subcommand checks `bench` output against
JSON target files and flags regressions.

### Target schema

```json
{
  "processor": "soloconsole",
  "tone": { "kind": "sine", "freq": 1000, "amp": 0.5, "dur": 2.0 },
  "sr": 48000,
  "targets": {
    "thd_n_pct": { "min": 0.1, "max": 15.0 },
    "h2_dbc": { "min": -40.0, "max": -5.0 },
    "h3_dbc": { "min": -60.0, "max": -15.0 },
    "crest_db": { "min": 2.0, "max": 6.0 },
    "peak_dbfs": { "min": -10.0, "max": -1.0 },
    "rms_dbfs": { "min": -20.0, "max": -3.0 }
  }
}
```

Target files live under `reference/targets/<processor>.json`. The `validate`
command auto-generates the test tone, runs `bench`, and flags any metric
outside its target range.

### Per-processor focus

- **DRAGON:** THD profile (driven-tape saturation curve), crest histogram
  (compression character), hiss floor, replay-EQ band levels
- **ANIMA:** harmonic balance (mixed-harmonic saturator), LFO-artifact
  detection in the spectrogram, limiter ceiling headroom
- **SoloConsole:** alias floor (1x vs 2x), 15-sample latency, harmonic
  even/odd mix at known drive levels
- **STILLROOM:** stereo correlation, mono-sum cancellation depth, direct-path
  transparency at Wet=0
- **Material Memory:** impulse decay rates per band, body/edge excitation
  ratio, safety bounds under extreme input

## Layout

```
tools/analysis/
├── analyze.py        # CLI (tone / measure / compare / render / bench / validate / device)
├── processors.py     # Tier 2: per-processor render models
├── device.py         # Tier 3: adb orchestration (status / deploy / cpu)
├── wavio.py          # WAV read/write (float [-1, 1], multi-channel)
├── dft.py            # radix-2 FFT, averaged spectrum, spectrogram, CQT
├── measurements.py   # stats, bands, THD+N, harmonics, IMD, decay, alias, diff, crest hist
├── pngwriter.py      # minimal PNG output (zlib + struct)
├── tonegen.py        # sine (with harmonics) / sweep / impulse / noise / twotone
├── tests/test_analysis.py
├── tests/test_device.py
├── demo/             # regenerable example outputs
└── reference/        # v0.4 reference library
    └── targets/      # per-processor JSON target specs
```

## Milestones

- **v0.1** — Tier 0 + Tier 1 (built): measure, compare, test signals, reports, plots, tests
- **v0.2** — Tier 2 (built): SoloConsole + DRAGON + STILLROOM + ANIMA + Material Memory render models, parity-validated, latency/safety tests
- **v0.25** — Measurement depth (built): harmonics, IMD, CQT, decay rates, alias floor, bench, diff surface, crest histogram
- **v0.3** — Tier 3: device orchestration (status/deploy/cpu) built; post-DSP capture pending a helper binary/app
- **v0.4** — Reference library: per-processor JSON target specs + `validate` subcommand; curated real-world target recordings (pending capture)
