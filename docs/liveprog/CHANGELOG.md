# Changelog — RJDSP LiveProg EEL2 Validator

All notable changes to the validator and specification.

## [0.5.0-beta] — 2026-08-24
### Added
- Machine-readable profile with evidence status fields (`spec/rjdsp-liveprog-profile.json`)
- Profile JSON schema (`spec/rjdsp-liveprog-profile.schema.json`)
- EELVault effect manifest schema (`spec/eelvault-effect.schema.json`)
- Native validator gap analysis in AUDIT_V2.md
- Apply-storm detector (`tools/rjdsp_eel/storm.py`)
- Phase 4 runtime DSP safety harness (`tools/rjdsp_eel/runtime.py`, `signals.py`)
- 14 new documentation files under `docs/liveprog/`
- Conformance test expected-result model (10 fixtures: 3 valid, 6 invalid, 1 regression)
- CI workflow (`.github/workflows/ci.yml`) with conformance, lint, check, runtime, and audit jobs
- `pyproject.toml` with CLI entry point

### Changed
- Profile version: 1.0.0 → 0.5.0-beta (honest versioning)
- Removed invented 12-parameter portable maximum (no evidence)
- Removed "typically double" precision claim (replaced with honest "needs source audit")
- Added evidence status markers throughout profile
- Added category tagging (CORE_EEL, JAMESDSP_RUNTIME, RJDSP_HOST_REQUIRED, PORTABLE_PROFILE, STYLE_RECOMMENDATION)
- Conformance test command now parses `expected:` headers and reports success on expected-failure fixtures
- Division guard linter check upgraded from warning to error
- Scientific notation check upgraded from warning to error
- Function placement check uses correct source offset computation
- Section marker regex in checker uses `[ \t]` not `\s` (prevents newline matches)
- `desc:` classified as `RJDSP_HOST_REQUIRED` not `CORE_EEL`

### Fixed
- EEL401 (unguarded division) now fires on `x / min_val` pattern
- EEL104 (function placement) correctly detects pre-@init definitions
- Conformance suite self-passes (10/10)
- 12 of 15 declared diagnostic codes implemented in linter

### Known Limitations (documented honestly)
- Native NSEEL compiler validation requires JamesDSPManager build
- `@slider` reload vs live-update behavior needs on-device verification
- ViPER 2.5.1 full capability matrix needs S24 device access
- Editor audit needs app source tree
- Performance testing needs native NSEEL timing
- JamesDSP extension inventory needs source audit
- C/C++ comparison harness needs C++ reference builds