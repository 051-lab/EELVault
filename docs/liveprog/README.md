# RJDSP LiveProg EEL2 — Specification & Documentation

**Profile version:** 1.0.0 | **Engine:** RootlessJamesDSP 1.6.14 / ViPER 2.5.1

The authoritative development infrastructure for writing `.eel` LiveProg audio-DSP scripts for the [051-lab](https://github.com/051-lab) ecosystem.

## Quick Start

```bash
# Install: clone EELVault, the tools live here
# Lint a script:
python -m rjdsp_eel.cli lint dsp/your_effect/your_effect.eel

# Check section splitting:
python -m rjdsp_eel.cli check dsp/your_effect/your_effect.eel

# Inspect structure:
python -m rjdsp_eel.cli inspect dsp/your_effect/your_effect.eel

# Run conformance tests:
python -m rjdsp_eel.cli test tests/eel_conformance/
```

## Documents

| Document | Audience | Description |
|----------|----------|-------------|
| [AI_AUTHORING_RULES.md](AI_AUTHORING_RULES.md) | AI agents | Compact injectable rules for coding agents |
| [HOST_LIFECYCLE.md](HOST_LIFECYCLE.md) | Developers | Section flow, function visibility, reload semantics |
| [PORTING_CPP_TO_EEL2.md](PORTING_CPP_TO_EEL2.md) | Porters | C/C++ → EEL2 translation guide |
| [PORTING_AIRWINDOWS.md](PORTING_AIRWINDOWS.md) | Porters | Airwindows-specific patterns and verification |
| [COMPATIBILITY.md](COMPATIBILITY.md) | Maintainers | Rootless vs ViPER capability matrix |

## Profile

The canonical machine-readable specification lives at [`spec/rjdsp-liveprog-profile.json`](../../spec/rjdsp-liveprog-profile.json). All validator decisions flow from this file — it is the single source of truth.

## Tools

```
tools/rjdsp_eel/          # Validator CLI package
    cli.py                # Entry point: lint / check / inspect / test
    linter.py             # Static profile-driven diagnostics
    checker.py            # Section-split compilation validator
    profile.py            # Machine-readable profile loader

spec/
    rjdsp-liveprog-profile.json  # Canonical specification

tests/eel_conformance/    # Regression and fixture corpus
    valid/                # Scripts that should pass lint
    invalid/              # Scripts that should fail lint
    regressions/          # Known bug reproduction cases
```

## Hierarchy of Authority

1. **Exact native code** used by the target application build
2. **Automated conformance tests** against that code
3. **Android host/parser/UI implementation**
4. **Core EEL2/NSEEL implementation and reference**
5. **Bundled known-good LiveProg scripts** (dsp/ in EELVault)
6. **Canonical generated documentation** (this directory)
7. **Tutorials, examples, comments, syntax highlighting**

If two sources disagree, higher levels win. Conflicts are documented, not silently reconciled.

## Engine Provenance

| Application | Version | App Commit | Engine Submodule |
|-------------|---------|-----------|-------------------|
| RootlessJamesDSP | 1.6.14 | `01ca1fb` | JamesDSPManager (verify SHA) |
| ViPER4Android | 2.5.1 | `69006c3` | Same engine lineage |

Detailed provenance: see [docs/rjdsp-builds.md](../rjdsp-builds.md).

## Diagnostic Error Codes

| Code | Severity | Description |
|------|----------|-------------|
| EEL101 | error | Missing/invalid `desc:` or missing `@sample` |
| EEL102 | error | Missing `@sample` section |
| EEL103 | error | Parameter after `@init` marker |
| EEL104 | error | Undefined function referenced |
| EEL105 | error | Function outside valid section |
| EEL106 | warning | Unknown lifecycle section |
| EEL201 | error | Slider default out of range |
| EEL202 | error | Slider step ≤ 0 |
| EEL203 | error | Enum index mismatch |
| EEL204 | warning | Exceeds portable parameter limit |
| EEL301 | error | C-style braces detected |
| EEL302 | error/warning | `++`/`--`/`while()` detected |
| EEL303 | warning | Scientific notation in code |
| EEL401 | warning | Unguarded division in @sample |
| EEL402 | warning | Unguarded log() call |
| EEL501 | warning | Suspected shared L/R state |
| EEL502 | warning | Read-before-init memory access |