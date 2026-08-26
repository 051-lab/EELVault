# Testing — RJDSP LiveProg EEL2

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