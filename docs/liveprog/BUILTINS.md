# Builtins — Verified NSEEL Functions

Functions confirmed available in the RJDSP LiveProg EEL2 runtime.

## Verified (Used in 41-script shipped corpus or EELVault processors)

| Function | Signature | Description | Evidence |
|----------|-----------|-------------|----------|
| `abs(x)` | float -> float | Absolute value | 40+ scripts |
| `min(a,b)` | float, float -> float | Minimum | 40+ scripts |
| `max(a,b)` | float, float -> float | Maximum | 40+ scripts |
| `exp(x)` | float -> float | e^x | 30+ scripts |
| `log(x)` | float -> float | Natural log | ChannelX, soloconsole |
| `pow(x,y)` | float, float -> float | x^y | ChannelX |
| `sin(x)` | float -> float | Sine (radians) | ChannelX |
| `cos(x)` | float -> float | Cosine (radians) | several scripts |
| `floor(x)` | float -> int | Floor | ChannelX |
| `ceil(x)` | float -> int | Ceiling | several scripts |
| `rand(max)` | float -> float | Random [0, max) | several scripts |
| `tanh(x)` | float -> float | Hyperbolic tangent | dragon |
| `sqrt(x)` | float -> float | Square root | dragon, anima |
| `loop(count, tail)` | Special | Repeat count times | 30+ scripts |
| `$pi` | Constant | Pi = 3.14159... | 20+ scripts |

## Unverified (Presumed Available But Not Confirmed)

| Function | Notes |
|----------|-------|
| `tan(x)` | Presumed available from NSEEL math |
| `atan(x)` | Presumed available |
| `atan2(y,x)` | Presumed available |
| `sinh(x)` | Presumed available |
| `cosh(x)` | Presumed available |
| `log10(x)` | Presumed available |
| `sqr(x)` | Presumed available (x*x) |
| `sign(x)` | Presumed available |
| `while(cond)` | NOT VERIFIED — use `loop()` instead |
| `fft()` / `ifft()` | JamesDSP extension — needs source verification |
| `convolve()` | JamesDSP extension — needs source verification |
| `memcpy()` / `memset()` | Memory utilities — needs verification |

**Evidence levels:** VERIFIED (found in shipped scripts or EELVault processors), PRESUMED (available in base NSEEL but not confirmed in this build), UNKNOWN (JamesDSP extensions needing source audit).

## Functions NOT Available

- `sprintf()` — no string formatting
- `fft_real()` — use `fft()` if available
- `gfx_*` — no graphics
- `midi_*` — no MIDI
- `slider_*` as functions — sliders are variables, not functions