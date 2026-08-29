# Error Reference — RJDSP LiveProg EEL2

Stable diagnostic IDs for the validator and linter. Each code is permanent — new codes are added but existing codes are never renumbered. The canonical registry lives in `spec/rjdsp-liveprog-profile.json` (`diagnostics.error_codes`); this document is the human-readable form and must stay in sync.

Severity convention: **error** blocks release (the `lint` exit code is non-zero), **warning** should be fixed but does not block, **info** is advisory.

---

## Suppressing Diagnostics

Two mechanisms let an author document that a warning/error is a false positive for a **provably safe** construct. Suppressions never weaken a check globally — they are scoped to a line or to a named divisor, and each suppression should carry a comment explaining the proof.

### 1. Line-scoped: `// rjdsp-eel: ignore <CODE>`

Put the comment on the same line as the diagnostic, or on a comment line immediately above the code line (multi-line comment blocks are handled — the suppression applies to the next non-comment, non-blank line).

```
x = spl0 / denom;  // rjdsp-eel: ignore EEL401 -- denom provably >= 4, see @init
```

or

```
// rjdsp-eel: ignore EEL402 -- sf[] fixed at 150..5100 Hz (line 178); all log args positive
ff = (log(freqNow) - log(fmid)) / (log(f6) - log(f1));
```

Multiple codes on one line are allowed: `// rjdsp-eel: ignore EEL401, EEL402`.

### 2. Divisor-scoped: `// rjdsp-eel: ignore-divisor <NAME>[, <NAME> ...]`

Suppresses **EEL401** (unguarded division) for divisions by the named variable(s) anywhere in the file. Use this ONLY for denominators whose non-zero value is provable from the algorithm, and attach a proof comment at the declaration site.

```
// rjdsp-eel: ignore-divisor a0b, a0t -- RBJ cookbook biquad denominators.
// Proof: a0b/a0t = (A+1) ± (A-1)*cw + 2*sqrt(A)*al with A = exp(gain)>0,
// cw = cos(w0) in [-1,1], al >= 0 => a0 >= min(2, 2A) > 0. Never zero.
a0b = (A + 1) + (A - 1) * cw + 2 * sqA * al;
```

Rules of engagement:

- A suppression is a **documented claim**, not a license to disable checks. Every shipped script that uses one must show why the suppressed case is safe.
- There is deliberately **no file-wide blanket suppression**. If you believe a check is wrong, fix the check or add a conformance fixture instead — never silence it globally.
- Suppression comments are recognized by `lint` only; they are inert to the `check` validator and to the runtime/equivalence harnesses.

---

## Lifecycle Errors (EEL1xx)

| Code | Severity | Description | Typical Fix |
|------|----------|-------------|-------------|
| EEL101 | error | `desc:` missing, or first non-comment line is not `desc:` | Add `desc: Your Effect Name` as the first non-comment line |
| EEL102 | error | Missing mandatory section (e.g. `@sample`) | Add the missing lifecycle section |
| EEL103 | error | Parameter declaration found after `@init` marker | Move slider declarations before `@init` |
| EEL104 | error | Function defined before the first lifecycle marker (pre-`@init` regression) | Move the function inside `@init` for guaranteed visibility from `@sample` |
| EEL105 | error | Duplicate lifecycle section marker | Remove the duplicate — only one per script |
| EEL106 | error | Unknown lifecycle `@section` marker | Use only `@init`, `@slider`, `@block`, `@sample` |
| EEL107 | error | Lifecycle marker has leading whitespace — treated as code, not a marker | Remove leading whitespace; markers must start at column 0 |
| EEL108 | error | Nested function definition inside another function | Move inner functions to top level inside `@init` |
| EEL109 | error | Section order violation (must be `@init @slider @block @sample`) | Reorder sections |

## Parameter Errors (EEL2xx)

| Code | Severity | Description |
|------|----------|-------------|
| EEL201 | error | Slider default outside [min, max] range |
| EEL202 | error | Slider step is zero or negative |
| EEL203 | error | Enum index does not match option count |
| EEL204 | warning | Parameter count may exceed engine capabilities (limit TBD via engine source audit) |

## Syntax Errors (EEL3xx)

| Code | Severity | Description |
|------|----------|-------------|
| EEL301 | error | C-style braces `{ }` — use `( )` for EEL statement groups |
| EEL302 | error | `++`/`--` operator (not in EEL2); `while()` in `@sample`/`@block` (unbounded realtime risk). `while()` in `@init` is a warning |
| EEL303 | error | Scientific notation in executable code — use explicit decimal literals (e.g. `0.000001`, not `1e-6`) |
| EEL304 | error | JS identity operator `===` — not valid EEL2 |
| EEL305 | warning | Type coercion (`==` vs `!=`) in realtime — potential ambiguity |
| EEL306 | error | Hex literal (`0x...`) in a realtime section — pre-compute in `@init` |

## Safety Errors (EEL4xx)

| Code | Severity | Description |
|------|----------|-------------|
| EEL401 | error | Division by a variable without a zero guard in `@sample` |
| EEL402 | error | `log()` call without a positive-value guard |
| EEL403 | error | Direct recursive function call — unsafe in realtime DSP |

### EEL401 — Guard Recognition

`lint` performs a bounded value-flow analysis to decide whether a division is guarded. It recognizes the following **safe patterns** and will NOT flag them:

1. **Same-line guards**: `x != 0`, a preceding `x == 0` check, or a ternary `x ? (...) : (...)` where `x` is the divisor.
2. **Threshold guards**: the divisor was compared against a threshold on a nearby line, e.g.
   ```
   gEnv < 0.000001 ? (
     spl0 = spl0;
   ) : (
     spl0 = spl0 / gEnv;   // reached only when gEnv >= 1e-6
   );
   ```
3. **`abs()` block guards**: division sits inside `abs(x) > tiny ? ( ... )` and the divisor was assigned from the guarded variable, e.g.
   ```
   abs(rbSampleLA) > 1.18e-40 ? (
     rbDenom = rbSampleLA * 0.96;
     spl0 = spl0 / rbDenom;   // rbDenom nonzero inside this block
   );
   ```
4. **Clamped constant denominators**: divisor assigned `d = K - var` where `var` is clamped (`var > C ? var = C`) with `C <= K`, so `d >= K - C > 0`.
   ```
   density > 1 ? density = 1;
   nonLin = 5 - density;     // nonLin in [4, 5], never zero
   ```
5. **Never-zero functions**: divisor assigned from `exp(...)`, `pow(2, ...)`, or `K + floor(...)` with `K > 0` — recognized across `@init`/`@slider` → `@sample` boundaries (bounds are invalidated on later re-assignment).

### EEL402 — Log Guard Recognition

`log()` arguments are considered guarded when the argument was compared against a threshold nearby (`var < t ? (...)`), or when the line shows an explicit `> 0`/`max()` guard. Frequency-array values with fixed positive contents should be documented with a suppression (see above).

---

## Style / Portability (EEL5xx)

| Code | Severity | Description |
|------|----------|-------------|
| EEL501 | warning | Suspected shared left/right state without explicit crosstalk intent |
| EEL502 | warning | Possible memory read before initialization |

---

## Known Restrictions (RJDSP_EEL_xxx)

These are documented engine/host behaviors that are not syntax errors but constrain what a portable script may rely on.

| ID | Class | Description |
|----|-------|-------------|
| RJDSP_EEL_001 | function-visibility | Functions before the first lifecycle marker may not be visible from `@sample` (permanent regression fixture) |
| RJDSP_EEL_002 | parameter-rewrite | Parameter source rewrite may lose precision |
| RJDSP_EEL_003 | scientific-notation | Scientific notation unverified in target engine — prefer explicit decimals |
| RJDSP_EEL_004 | state-survival | DSP state may not survive a parameter change (depends on profile) |
| RJDSP_EEL_005 | uint32-emulation | 32-bit unsigned integers wrap negative in EEL — mask with `& 4294967295` |

---

## Diagnostics That Should Never Happen

If `lint` reports a diagnostic on code that is provably safe and none of the recognized guard patterns above apply, that is a **validator bug**, not a script problem. File it as a regression: add a minimal fixture under `tests/eel_conformance/`, fix the checker, and reference the fixture from this document.
