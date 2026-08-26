# Real-Time DSP Safety — RJDSP LiveProg EEL2

Mandatory safety practices for per-sample audio processing in the EEL2 VM.

## Required Guards

### 1. Denormal Protection

```eel
@sample
sign = -sign;
spl0 += 1e-20 * sign;
spl1 += 1e-20 * sign;
```

Denormals cause severe CPU penalty. Always add a tiny alternating bias.

### 2. NaN/Inf Guard

```eel
spl0 != spl0 ? spl0 = 0;      // NaN check (NaN != NaN is true)
abs(spl0) > 100 ? spl0 = 0;    // runaway check
```

### 3. Division Guard

```eel
result = divisor != 0 ? value / divisor : 0;
```

### 4. Log Guard

```eel
result = x > 0 ? log(x) : -100;
```

### 5. Sqrt Guard

```eel
result = x >= 0 ? sqrt(x) : 0;
```

## Stereo State Isolation

```eel
// CORRECT — separate L/R state
gainL = 1.0;
gainR = 1.0;
filterStateL1 = filterStateL2 = 0;
filterStateR1 = filterStateR2 = 0;

// WRONG — shared state without intent
gain = 1.0;  // applies to both channels
```

Exception: intentional crosstalk effects (widening, mid/side processing). Document these.

## Parameter Smoothing

```eel
@init
coeff = 1 - exp(-1 / (srate * 0.01));  // 10ms smoothing
target = 0;
current = 0;

@sample
current += coeff * (target - current);
```

## What Goes Where

| Section | Appropriate | Not Appropriate |
|---------|-------------|-----------------|
| `@init` | State init, memory alloc, coefficients, function defs | Per-sample DSP |
| `@slider` | Read sliders, update targets | Audio processing |
| `@block` | Block-rate coefficient updates, FFT assembly | Per-sample DSP, memory alloc |
| `@sample` | Per-sample DSP, guard checks, denormal protection | Memory allocation, unbounded loops, while() |

## Performance Rules

- No `while()` in `@sample` or `@block`
- No memory allocation in `@sample` or `@block`
- Precompute coefficients in `@init` or `@slider`
- Use power-of-2 sizes for ring buffers (bitwise AND masking)
- One-pole smoothing is cheaper than biquad for parameter changes