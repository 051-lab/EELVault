# Quick Start — RJDSP LiveProg EEL2

Create a safe stereo gain effect in under 5 minutes.

## 1. Minimal Script

Create a file named `gain.eel`:

```eel
desc: Stereo Gain

slider1:0<-24,24,0.1>Gain (dB)

@init
gain_lin = 1;

@sample
gain_lin = exp(slider1 * 0.11512925464970228);
spl0 = spl0 * gain_lin;
spl1 = spl1 * gain_lin;
```

## 2. Run the Validator

```bash
python -m rjdsp_eel.cli lint gain.eel
python -m rjdsp_eel.cli check gain.eel
python -m rjdsp_eel.cli inspect gain.eel
```

Expected output:
```
[PASS] gain.eel
```

## 3. Load in App

1. Copy `gain.eel` to your RootlessJamesDSP Liveprog directory
2. Enable the Liveprog effect
3. Select the script
4. The Gain slider now controls volume

## 4. Structure Rules

```
desc: Effect Name              ← FIRST non-comment line

slider1:default<min,max,step>Label   ← Parameters BEFORE @init

@init                          ← Initialize state, coefficients, functions
gain = 1;
function helper(x) ( x; );

@slider                        ← Optional: recompute on parameter change

@block                         ← Optional: once-per-block work

@sample                        ← MANDATORY: per-sample DSP
spl0 = spl0;                   ← Read spl0, apply effect, write spl0
spl1 = spl1;                   ← Same for right channel
```

## 5. Key Rules

- Use `( )` for statement groups, never `{ }`
- No `++` or `--` — use `x += 1`
- Ternary for conditionals: `x > 0 ? x : -x`
- `==` is approximate, `===` is exact
- Loop with `loop(count, statement)` not `while()`
- Separate left/right state unless intentional crosstalk
- Guard divisions: `divisor != 0 ? x / divisor : 0`
- Add denormal protection in @sample
- Place helper functions in @init

## 6. Next Steps

- Read [AI_AUTHORING_RULES.md](AI_AUTHORING_RULES.md) for the complete agent rule set
- Read [HOST_LIFECYCLE.md](HOST_LIFECYCLE.md) for section semantics
- Read [PORTING_CPP_TO_EEL2.md](PORTING_CPP_TO_EEL2.md) to port C++ DSP code
- Run `rjdsp-eel test-runtime` to verify processor safety