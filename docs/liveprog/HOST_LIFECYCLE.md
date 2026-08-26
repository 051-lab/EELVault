# RJDSP LiveProg EEL2 — Host Lifecycle

**Profile version:** 1.0.0 | **Source:** spec/rjdsp-liveprog-profile.json

## Section Flow

```
Script Load
    ↓
@init  ────── runs ONCE when the script first loads
    ↓         • initialize state variables
    ↓         • design filters / compute coefficients
    ↓         • allocate and zero memory buffers
    ↓         • define helper functions HERE
Audio Playback Start
    ↓
@block ────── runs ONCE per audio block (if present)
    ↓         • block-rate coefficient updates
    ↓         • FFT frame assembly
@sample ───── runs EVERY SAMPLE (mandatory)
    ↓         • read spl0, spl1 (input)
    ↓         • apply per-sample DSP
              • write spl0, spl1 (output)
    ↑
    └─────── repeats for every sample in every block

@slider ───── runs when UI sliders change (if present)
              • recompute coefficients from slider values
              • CAUTION: may trigger full script reload instead
```

## Section Rules

| Section  | Mandatory | Re-entrant | State Survives | Notes |
|----------|-----------|------------|----------------|-------|
| `@init`  | No        | Re-runs on reload | No — fresh init each time | Place all state init here |
| `@slider`| No        | Yes, on slider change | Maybe — may trigger reload | Do not rely on survival |
| `@block` | No        | Yes, every block | Yes | Block-rate work only |
| `@sample`| **Yes**   | Yes, every sample | Yes | Must write spl0/spl1 |

## Function Visibility

Functions defined in `@init` are visible from `@sample` **under the current LiveProg compilation model.**

**Critical regression (RJDSP-EEL-001):** Functions defined BEFORE the first lifecycle marker may NOT be visible from `@sample` under some compilation configurations. Always place shared helper functions inside `@init`.

```eel
// WRONG — may fail:
function helper(x) ( x * 2; );
@init
...
@sample
spl0 = helper(spl0);  // RJDSP-EEL-001: helper may be undefined

// CORRECT:
@init
function helper(x) ( x * 2; );
...
@sample
spl0 = helper(spl0);  // guaranteed to work
```

## What Goes Where

### @init
- State variable initialization
- Coefficient precomputation (filters, envelope followers)
- Memory buffer allocation and zeroing
- Helper function definitions
- Sample-rate-dependent calculations

### @slider (optional)
- Read slider values into internal targets
- Recompute coefficients that depend on sliders
- Do NOT re-initialize state that should persist

### @block (optional)
- Block-rate coefficient updates
- Parameter smoothing that's too fast for @slider but too slow for @sample
- FFT frame assembly

### @sample (mandatory)
- Read spl0/spl1
- Per-sample DSP processing
- Denormal protection
- NaN/Inf guard (at start)
- Write spl0/spl1

## Reload vs. Live Update

The two target applications differ in how they handle parameter changes:

- **RootlessJamesDSP 1.6.14**: May rewrite the source file and trigger a full script reload on slider change. `@init` re-runs. State is lost.
- **RJDSP-ViPER4Android 2.5.1**: Behavior may differ. Report exact behavior once verified.

**Portable profile rule:** Design scripts so all needed DSP state is reconstructable from `@init` alone. Do not depend on state surviving a slider change.

## Sample Rate Semantics

`srate` in LiveProg is the **JamesDSP internal processing rate**, not the physical Android device sample rate.

The Android pipeline may use 48 kHz or 96 kHz native, but JamesDSP applies internal ASRC to its own working rate. The value of `srate` reflects the post-ASRC processing rate.

`samplesblock` likewise reflects the block size at this internal rate, not the device's native block size.