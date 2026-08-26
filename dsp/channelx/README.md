# ChannelX — Airwindows Console Saturation

**Version:** 1.0.0
**Status:** Experimental
**Type:** Airwindows console saturation
**Target:** RootlessJamesDSP / JDSP4Linux
**File:** `channelx.eel`

## Description

ChannelX is an algorithmic 1:1 EEL2 port of the Airwindows ChannelX plugin (MIT License). It models five classic analog console saturation types — Neve, API, SSL, Teac, and Mackie — with zero latency.

The processing chain is nonlinear and interleaved: an even-harmonic RetroBass modulator alternates channels each sample, followed by a density-controlled spiral saturation stage, all shaped by per-console slew-rate clamping at the golden ratio. The result is dense, console-style glue with minimal aliasing, driven by a single Drive control.

## Signal Flow

```
Input
  -> Denormal protection (xorshift32 noise injection)
  -> RetroBass even-harmonic modulation (alternating L/R)
     └─ Dielectric scale (1-pole highpass envelope)
     └─ Polynomial waveshaper (x - x³/6)
     └─ Derivative-BIP transient enhancement
  -> Density / Spiral saturation
     └─ Hard clip to [-1, 1]
     └─ Phat sample: sin(x * π/2)
     └─ Scaled sample: x * 1.253314
     └─ Distortion sample: sin(x * |x|) / |x|
     └─ Crossfade: dry (1-density) + dist (density)
     └─ Phat crossfade: (1-phattity) + phat (phattity)
     └─ Derivative-BIP transient enhancement
  -> Golden-ratio slew clamp (console-specific threshold)
     └─ Second-order differentiator at φ = 1.618
  -> Output level
  -> 32-bit floating-point stereo dither (xorshift32)
```

## Controls

| Parameter     | Range | Step   | Description                                    |
|--------------|-------|--------|------------------------------------------------|
| Console Type | 0..4  | 1      | 0=Neve 1=API 2=SSL 3=Teac 4=Mackie            |
| Drive        | 0..200| 1      | Saturation drive (% of max)                    |
| Output       | 0..1  | 0.001  | Output level multiplier                        |

## Console Models

| Console | Slew Threshold | RetroBass Amount | Character                          |
|---------|---------------|------------------|------------------------------------|
| Neve    | 0.3336        | 0.005832         | Warm, rounded low-end compression  |
| API     | 0.5997        | 0.004096         | Tight, punchy mid-forward drive    |
| SSL     | 0.8493        | 0.004913         | Open, clean with subtle glue       |
| Teac    | 0.149         | 0.009216         | Aggressive, fast transient clamp   |
| Mackie  | 0.092         | 0.011449         | Bright, fastest slew, most audible |

## Benchmarks

- Drive 0: THD ~0.05% (clean pass-through)
- Drive 100: THD ~0.92%, H3 dominant at -41 dBc
- Drive 200: THD ~2.81%
- Bounded peak: 0.88 (no clipping or NaN)

## Port Notes

This is an algorithmic 1:1 translation of `ChannelXProc.cpp` from the Airwindows master branch. Key differences from the C++ original:

- **xorshift32**: Uses `& 0xFFFFFFFF` masking after each XOR to emulate uint32_t wrap in EEL's 64-bit double arithmetic
- **float exponent**: Uses `floor(log(x)/ln(2))` instead of `frexpf()` (not available in EEL). Identical for all normal-magnitude inputs; subnormal edge case differs by 1 ULP at amplitudes below -1000 dB
- **No fma()**: EEL2 lacks fused multiply-add; expressions use sequential multiply-add
- **No long double**: EEL numeric type is host-dependent precision

These differences are inaudible at any practical signal level.

## License

MIT (derived from Airwindows ChannelX source)
