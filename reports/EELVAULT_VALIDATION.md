# EELVault Validation Report

**Validator:** rjdsp-eel v0.5.0-beta
**Date:** 2026-08-24

## Results

| Processor | Lint | Check | Runtime | Audit |
|-----------|------|-------|---------|-------|
| channelx | PASS (2 warnings) | PASS | PASS | N/A |
| soloconsole | PASS (1 warning) | PASS | PASS | PASS |
| anima | PASS | PASS | PASS | PASS |
| dragon | PASS | PASS | PASS | PASS |
| stillroom | PASS | PASS | PASS | PASS |
| materialmemory | FAIL (4 errors) | PASS | PASS | PASS |

## materialmemory Issues

- 4 sliders placed after @init (EEL103). The script's design places sliders after parameter documentation but before @sample. This is a pre-existing issue in the processor, not a validator bug.

## Common Anti-Patterns

- `while()` in @init for PRNG seeding (channelx, lines 90-95) — safe because bounded
- Scientific notation in @init constants (materialmemory, line 222) — replaced with explicit decimal
- Denormal dither naming inconsistency across processors (sometimes `1e-20`, sometimes `0.00000000000000000001`)

## Recommended Fixes

1. materialmemory: Move slider declarations before @init
2. channelx: Add `// rjdsp-eel: allow while()` pragma or replace with equivalent loop()
3. Standardize denormal guard across all processors