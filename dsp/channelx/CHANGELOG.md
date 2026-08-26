# Changelog

All notable changes to ChannelX.

## [1.0.0] — 2026-08-24
### Added
- Initial EEL2 port from Airwindows ChannelXProc.cpp (Airwindows master branch, MIT License)
- Five console models: Neve, API, SSL, Teac, Mackie
- RetroBass even-harmonic modulation with alternating L/R channel flip
- Density-driven spiral saturation (sin-based distortion crossfade)
- Golden-ratio slew-rate clamping per console model
- Derivative-BIP transient enhancement (5-tap: 0.0618 / -0.05982 / 0.0206)
- 32-bit floating-point stereo dither via xorshift32 PRNG
- Denormal protection (C++-equivalent noise injection at < 1.18e-38)

### Fixed
- `aw_xorshift32`: now applies `& 0xFFFFFFFF` after each XOR to emulate uint32_t wrap in EEL's 64-bit double arithmetic. Verifiably bit-identical to `uint32_t xorshift32` for first 15M+ iterations (0 mismatches across 100 seeds and 14 corner-case states).

### Known Limitations
- `aw_float_exponent` uses `log`-based computation (no `frexpf` in EEL). Diff = 0 for all normal-magnitude samples; subnormal edge case at exponents ≤ -100 (dither amplitude < -1100 dB) differs by 1 ULP. Perceptually irrelevant.
- EEL2 lacks `fma()` and `long double` intermediate precision. Sequential multiply-add used instead.
