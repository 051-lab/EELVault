# AI Authoring Rules — 051-lab RJDSP LiveProg EEL2

*Compact, injectable rules for AI coding agents generating `.eel` DSP scripts for the 051-lab ecosystem. Every rule below is verified against the current engine (RootlessJamesDSP 1.6.14 + ViPER 2.5.1).*

---

## Hard Constraints

1. **Target 051-lab RJDSP LiveProg EEL2**, not C, C++, JavaScript, or generic JSFX/Reaper EEL.
2. **Use `( )` for statement groups**, never C braces `{ }`.
3. **`@sample` is mandatory.** Scripts load without it but will not process audio.
4. **Place `desc:` as the very first line.**
5. **Put all slider/parameter declarations BEFORE `@init`.**
6. **Place shared helper functions inside `@init`.** Functions defined before the first lifecycle marker may not be visible from `@sample` under all compilation configurations.
7. **Never invent host variables or builtins.** Only use: `srate`, `samplesblock`, `spl0`, `spl1`, and verified builtins.
8. **Use `loop(count, ...)` for iteration.** `while()` is unverified in this engine.
9. **Use `$pi`** (not `pi`, `PI`, or `M_PI`).
10. **Right-shift is arithmetic (sign-extending).** Mask with `&` to emulate logical shift.
11. **EEL integers are 32-bit signed.** Values >= 2³¹ wrap negative. Use `v + 4294967296` to reinterpret as unsigned.
12. **XOR-assign is `~=`, not `^=`.**
13. **No `++` or `--`**. Use `x += 1`.
14. **`==` is approximate, `===` is exact.** Use `===` for integer comparisons.
15. **Ternary without false branch `?:` returns 0,** not the truthy value.

## Parameter / Slider Rules

- Syntax: `sliderN:default<min,max,step>Label` or `name:default<min,max,step>Label`
- Option lists: `name:default<min,max,step{Opt1,Opt2,Opt3}>Label`
- Max 12 sliders for portable profile.
- `min`, `max`, `default`, `step` must be finite; `step > 0`; `default` in `[min, max]`.
- Use explicit decimal literals in slider ranges (e.g., `0.001` not `1e-3`).
- Slider values may be rewritten into the source file by the app on UI change. Do not rely on high precision being preserved.

## Numeric Literal Rules (Executable Code)

- **DO NOT use scientific notation** (`1e-3`, `1e-7`, `1.18e-38`) in executable EEL code. Use explicit decimal: `0.001`, `0.0000001`, `0.0000000000000000000000118`.
- Hexadecimal: `0xFF` or `$xFF` for integer literals.
- `$pi` for pi constant.

## Lifecycle Section Rules

```
desc: Script Name

@init        ← optional; initialize state, coefficients, functions
@slider      ← optional; recompute on parameter change
@block       ← optional; once-per-block work
@sample      ← MANDATORY; per-sample DSP
```

- `@init` runs once on load. All state initialization here.
- `@slider` runs when sliders change. Execution not guaranteed — may trigger full reload instead.
- `@block` runs once per audio block. Use for block-rate coefficient updates.
- `@sample` runs every sample. **Must write to `spl0` and `spl1`.**
- **Do not rely on DSP state surviving a parameter change.** Design scripts so `@init` reconstructs all needed state.

## Safety Rules

1. **Denormal guard:** Add `1e-20 * alternating_sign` to both channels in `@sample`.
2. **NaN/Inf guard:** Check `x != x` and `abs(x) > 100` before processing.
3. **Division guard:** Check divisor before every `/`.
4. **Log guard:** Check `x > 0` before every `log(x)`.
5. **Never allocate memory in `@sample` or `@block`.**
6. **Never use unbounded loops in `@sample`.**
7. **Separate left/right state** unless intentional crosstalk.
8. **Use one-pole smoothing** for parameter transitions: `val += coeff * (target - val)` with `coeff = 1 - exp(-1 / (sr * time_sec))`.

## Equivalence Claims

When porting from C/C++ to EEL2, state the level honestly:
- **Topology-equivalent**: Same signal flow, different math
- **Numerically-close**: RMS residual < -60 dB vs reference
- **Perceptually-equivalent**: Blind-test indistinguishable
- **Bit-identical**: Output matches to the last bit — almost never true for EEL2 ports

Never call a port "1:1" or "bit-identical" without stating what was tested.

## Release Checklist

Before marking any `.eel` script complete:
- [ ] `desc:` is first line
- [ ] Parameters before `@init`
- [ ] Functions in `@init`
- [ ] `@sample` writes `spl0` and `spl1`
- [ ] No C braces, no `++`, no `while`
- [ ] No scientific notation in executable code
- [ ] Division, log, sqrt guarded
- [ ] Denormal protection present
- [ ] Separate L/R state
- [ ] Lint passes
- [ ] Check passes against target profile
- [ ] Runtime test matrix clean (silence → DC → impulse → sine → noise → full-scale)
- [ ] Sample rates: 44100, 48000, 96000

---

*Generated from spec/rjdsp-liveprog-profile.json v1.0.0 — the machine-readable profile is the source of truth.*