# Porting Airwindows to RJDSP LiveProg EEL2

Airwindows plugins are a major porting corpus for the 051-lab ecosystem. Their consistent structure makes systematic translation feasible.

## Canonical Example: ChannelX

The reference port is `dsp/channelx/channelx.eel` — a verified 1:1 algorithmic port of `ChannelXProc.cpp` from the Airwindows master branch.

### Verification Results

| Metric | Value |
|--------|-------|
| xorshift32 sequence match | 15M steps, 0 mismatches (100 seeds, 14 corner cases) |
| Float exponent diff | 0 for all normal-magnitude samples; 1 ULP for subnormals < -1000 dB |
| Drive 0 THD | 0.05% |
| Drive 100 THD | 0.92%, H3 dominant at -41 dBc |
| Drive 200 THD | 2.81% |
| Bounded peak | 0.88 (no clipping or NaN) |

## Recurring Airwindows Patterns

### 1. Denormal Noise Injection

```cpp
// C++:  if (fabs(inputSampleL) < 1.18e-23) inputSampleL = fpdL * 1.18e-17;
```

EEL2:
```eel
abs(inputSampleL) < 0.0000000000000000000000118 ? (
    inputSampleL = aw_u32(fpdL) * 0.0000000000000000118;
);
```

Always add this at the very top of `@sample` for both channels.

### 2. overallscale

```cpp
// C++:  double overallscale = 1.0;
//       overallscale /= 44100.0;
//       overallscale *= getSampleRate();

// EEL @sample:
overallscale = srate / 44100;
```

Used to normalize filter coefficients across sample rates.

### 3. 32-bit Float Dither

```cpp
// C++:  inputSampleL += (double(fpdL)/UINT_MAX  * 1.125);
//       fpdL ^= fpdL << 13; fpdL ^= fpdL >> 17; fpdL ^= fpdL << 5;

// EEL2:
expL = aw_float_exponent(inputSampleL);
fpdL = aw_xorshift32(fpdL);
uL = aw_u32(fpdL);
inputSampleL += (uL - 2147483647) * 0.00000000000000000000000000000000000000000003553 * pow(2, expL + 62);
```

### 4. aw_float_exponent (frexpf replacement)

EEL2 has no `frexpf()`. The verified workaround:

```eel
function aw_float_exponent(v) local(a)
(
    a = abs(v);
    a > 0 ? floor(log(a) / 0.69314718055994530941723212145818) + 1 : 0;
);
```

This differs from `frexpf` by at most 1 ULP for the smallest subnormals (< 1.18e-38). For all normal-magnitude audio samples, the result is identical.

### 5. Taylor Series Sine

Airwindows uses a 10-term Taylor sine for the spiral/polysoft saturator. This is preserved exactly:

```eel
function aw_sin_series(v) local(x2 temp y)
(
    y = v;
    x2 = v * v;
    temp = v * x2;
    y -= temp * 0.16666666666666666666666666666666666; temp *= x2;
    y += temp * 0.00833333333333333333333333333333333; temp *= x2;
    // ... 8 more terms ...
    y;
);
```

### 6. Derivative-BIP (Transient Enhancement)

Airwindows applies a 5-tap Derivative-BIP filter after saturation stages:

```eel
// BIP coefficients: 0.0618, -0.05982, 0.0206
bip_delta = inputSampleL;
// ... saturation ...
dvLA = bip_delta - inputSampleL;
dvLB = pvLA - dvLA; pvLA = dvLA;
dvLC = pvLB - dvLB; pvLB = dvLB;
dvLD = pvLC - dvLC; pvLC = dvLC;
dvE  = pvLD - dvLD; pvLD = dvLD;
inputSampleL *= 1 + (abs(dvLC) * 0.0618)
                  + (abs(dvLD) * -0.05982)
                  + (abs(dvE)  * 0.0206);
```

### 7. flip/flop State

Airwindows often interleaves processing between left and right channels using a flip flag:

```eel
flip = !flip;
```

## Equivalence Harness

For verifying a port against the C++ reference:

```python
# tools/analysis/processors.py — ChannelX Python render model
import processors

cx = processors.ChannelX(srate=44100, drive=100)
wet_l, wet_r = cx.process(reference_left, reference_right)

# Then from tools/analysis/measurements.py:
from dft import rms_db, thd_pct
print(f"THD: {thd_pct(wet_l, ref_freq=1000, srate=44100):.2f}%")
```

Metrics to check:
- Peak absolute residual (should be < 1e-10 for normal ranges)
- RMS residual (< -100 dB for normal ranges)
- Left/right mismatch (< -120 dB difference)
- Latency (should be 0 for ChannelX-style zero-latency processors)
- Gain error (< 0.01 dB)

## Known Unavoidable Differences

1. **fma()**: EEL2 has no fused multiply-add. Sequential `a * b + c` produces slightly different rounding.
2. **long double**: x86 `long double` has 80-bit precision. EEL2 uses host precision (typically 64-bit double on arm64).
3. **frexpf()**: Replaced by log-based `aw_float_exponent()` — identical for all practical audio levels.
4. **Compiler optimizations**: C++ compilers may reorder floating-point operations differently than EEL2's interpreter.

None of these affect perceptual quality at normal drive levels. The ChannelX port is classified as **level 4: perceptually equivalent**.

## Checklist

- [ ] Denormal guard for both channels at @sample entry
- [ ] overallscale computed from `srate / 44100`
- [ ] xorshift32 with `& 4294967295` masking after each XOR
- [ ] aw_float_exponent using log-based computation
- [ ] Taylor sine series (10 terms, Airwindows precision)
- [ ] Derivative-BIP state arrays (5 taps per stage per channel)
- [ ] flip toggle for interleaved stages
- [ ] 32-bit float dither (xorshift + exponent scaling)
- [ ] Output clamped to [-1, 1] if the original did
- [ ] Separate L/R state throughout
- [ ] `rjdsp-eel lint` passes with 0 errors