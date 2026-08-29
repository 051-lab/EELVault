# Testing — RJDSP LiveProg EEL2

## Linter

```bash
python -m rjdsp_eel.cli lint path/to/effect.eel
```

`lint` runs 16 static checks (EEL101–EEL403) against the portable profile. Full diagnostic reference: `docs/liveprog/ERROR_REFERENCE.md`.

### Suppressing false positives

Suppressions are line- or divisor-scoped — there is no blanket file-wide suppression.

```eel
// Same line, or a comment line directly above the code:
spl0 = spl0 / denom;  // rjdsp-eel: ignore EEL401 -- denom provably >= 4

// Divisor-scoped (suppresses EEL401 for divisions by these variables):
// rjdsp-eel: ignore-divisor a0b, a0t -- RBJ biquad denominators, >= min(2, 2A) > 0
a0b = (A + 1) + (A - 1) * cw + 2 * sqA * al;
```

Every suppression must carry a comment explaining why the construct is safe. A suppression that hides a real defect is a bug.

### Guard recognition

EEL401 (division) and EEL402 (log) perform bounded value-flow analysis and accept these safe patterns without suppression:

- same-line guards (`x != 0`, ternary `x ? (...) : (...)`, preceding `x == 0` check)
- threshold guards (`gEnv < 0.000001 ? (...) : ( ... / gEnv )`)
- `abs(x) > tiny ? (...)` block guards with the divisor derived from `x`
- clamped constants (`d = K - var` with `var` clamped so `d > 0`)
- never-zero functions: `exp(...)`, `pow(2, ...)`, `K + floor(...)` with `K > 0` (tracked across `@init`/`@slider` into `@sample`)

Example — provably safe and NOT flagged:

```eel
density > 1 ? density = 1;
nonLin = 5 - density;              // nonLin in [4, 5]
scale = abs(2 - ((spl0 + nonLin) / nonLin));   // no EEL401
```

Covered by fixtures `tests/eel_conformance/valid/threshold_guarded_division.eel` and `tests/eel_conformance/valid/suppressed_division.eel`.

## Native NSEEL validator

The authoritative compiler gate uses the pinned NSEEL sources. Build it with
MSVC on Windows or GCC on Linux/WSL:

```bat
native\build_msvc.bat
set RJDSP_EEL_NATIVE_BIN=%CD%\native\build\eel_check.exe
python -m rjdsp_eel.cli test-native tests\eel_conformance\native_proof
```

```bash
bash native/build_gcc.sh
RJDSP_EEL_NATIVE_BIN="$PWD/native/build/eel_check" \
  python -m rjdsp_eel.cli test-native tests/eel_conformance/native_proof
```

The Linux build uses quote-only vendored include paths so the system
`<dirent.h>` is not shadowed by the Windows compatibility header.

## Conformance Suite

```bash
python -m rjdsp_eel.cli test tests/eel_conformance/
```

Fixtures declare expected results in header comments:
```
// expected: PASS
// expected: FAIL
// expected_error: syntax
```

The suite passes when all fixtures match their declared expectations.

## Runtime Safety Matrix

```bash
python -m rjdsp_eel.cli test-runtime
```

Tests all processors with: silence, DC, impulse, sine, noise, full-scale at 44.1k/48k/96k. Checks: finite output, peak bounds, DC offset, THD, stereo crosstalk.

## Single-Processor Testing

```bash
python -m rjdsp_eel.cli test-runtime --processor channelx --sr 48000 --quiet
```

## Audit Harnesses

```bash
python tools/audit_soloconsole.py   # Per-processor bit-exact verification
python tools/audit_dragon.py
python tools/audit_anima.py
python tools/audit_stillroom.py
python tools/audit_materialmemory.py
```

Each harness verifies: lifecycle sections, parameter structure, numerical reference model, and target compatibility.

## CI

```bash
# All CI checks locally:
python -m rjdsp_eel.cli test tests/eel_conformance/
python -m rjdsp_eel.cli test-runtime --quiet
for p in channelx soloconsole anima dragon stillroom materialmemory; do
    python -m rjdsp_eel.cli lint dsp/$p/$p.eel
    python -m rjdsp_eel.cli check dsp/$p/$p.eel
done
python tools/audit_anima.py
# ... etc.
```