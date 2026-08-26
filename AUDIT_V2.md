# AUDIT_V2.md — RJDSP EEL2 Deliverables Second-Pass Audit

**Date:** 2026-08-24 | **Auditor:** Buffy (Freebuff)

## File Inventory from v1 ZIP

| File | Size | Classification | Notes |
|------|------|----------------|-------|
| `spec/rjdsp-liveprog-profile.json` | 13,320 | **REPAIR** | Invented claims (12-param limit, "typically double"), missing evidence status, placeholder provenance |
| `docs/liveprog/AI_AUTHORING_RULES.md` | 4,705 | **REPAIR** | Good content, needs CLI workflow command added |
| `docs/liveprog/COMPATIBILITY.md` | 4,221 | **REPAIR** | Needs real verified ViPER data, not TBDs |
| `docs/liveprog/HOST_LIFECYCLE.md` | 3,768 | **KEEP (minor repair)** | Section grammar needs re-verification per native source |
| `docs/liveprog/PORTING_AIRWINDOWS.md` | 5,075 | **KEEP** | Evidence-backed, ChannelX reference verified |
| `docs/liveprog/PORTING_CPP_TO_EEL2.md` | 4,742 | **KEEP** | Good translation table, needs fma note |
| `docs/liveprog/README.md` | 3,961 | **REPAIR** | Links to missing docs, needs updated index |
| `tests/eel_conformance/valid/*.eel` | 3 files | **KEEP** | Need expected-result metadata |
| `tests/eel_conformance/invalid/*.eel` | 6 files | **KEEP** | Need expected-result metadata |
| `tests/eel_conformance/regressions/*.eel` | 1 file | **KEEP** | Good EEL001 regression |
| `tools/rjdsp_eel/__init__.py` | 132 | **KEEP** | |
| `tools/rjdsp_eel/checker.py` | 5,725 | **REPLACE** | Section-splitter is regex-based; does NOT use native NSEEL compiler. Violates core requirement. |
| `tools/rjdsp_eel/cli.py` | 5,406 | **REPAIR** | Good CLI skeleton; needs storm-check, test-runtime, and expected-failure test model |
| `tools/rjdsp_eel/linter.py` | 13,945 | **REPAIR** | Good static checks; missing many declared diagnostic codes |
| `tools/rjdsp_eel/profile.py` | 1,729 | **KEEP** | Profile loader is sound |
| `tools/analysis/device.py` | 31,795 | **KEEP** | Pre-existing; not part of this deliverable scope |
| `tools/analysis/processors.py` | 63,575 | **KEEP** | Pre-existing; not part of this deliverable scope |

## Missing Files (required by spec, absent from v1)

| File | Required By |
|------|-------------|
| `docs/liveprog/QUICKSTART.md` | #14 |
| `docs/liveprog/CORE_EEL2.md` | #14 |
| `docs/liveprog/PARAMETERS.md` | #14 |
| `docs/liveprog/HOST_VARIABLES.md` | #14 |
| `docs/liveprog/BUILTINS.md` | #14 |
| `docs/liveprog/JAMESDSP_EXTENSIONS.md` | #14 |
| `docs/liveprog/MEMORY.md` | #14 |
| `docs/liveprog/REALTIME_DSP.md` | #14 |
| `docs/liveprog/TESTING.md` | #14 |
| `docs/liveprog/ERROR_REFERENCE.md` | #14 |
| `docs/liveprog/EXAMPLES.md` | #14 |
| `docs/liveprog/EDITOR_AUDIT.md` | #14, #18 |
| `docs/liveprog/ENGINE_PROVENANCE.md` | #5, #14 |
| `docs/liveprog/CHANGELOG.md` | #14 |
| `spec/rjdsp-liveprog-profile.schema.json` | #24 |
| `spec/eelvault-effect.schema.json` | #23 |
| `reports/SHIPPED_SCRIPT_CORPUS.md` | #16 |
| `reports/shipped-script-corpus.json` | #16 |
| `reports/EELVAULT_VALIDATION.md` | #17 |
| `reports/FINAL_VERIFICATION.md` | Mandatory |
| `tests/eel_conformance/` subdirectories | #2, #3, #4, #6 |
| `tools/rjdsp_eel/signals.py` | #19 |
| `tools/rjdsp_eel/runtime.py` | #19 |
| `tools/rjdsp_eel/storm.py` | #12 |
| `pyproject.toml` | Packaging |
| `.github/workflows/ci.yml` | #24 |
| `examples/manifests/` | #23 |

## Discovered Inaccuracies (v1 Package)

1. **"12-parameter portable maximum"** — No evidence in any source. Invented.
2. **"Android NSEEL is typically double (64-bit)"** — Vague, unsupported. Must come from NSEEL source.
3. **"JamesDSPManager (verify SHA)"** — Placeholder provenance. Real SHAs exist in docs/rjdsp-builds.md.
4. **Section marker grammar "column 1 only"** — Not verified against native splitter. May accept leading whitespace.
5. **Duplicate sections "undefined"** — Not tested. Native may return a specific error code.
6. **desc: labeled as native requirement** — NSEEL does not require desc:. It's an Android parser requirement.
7. **@slider "may trigger full reload" on Rootless** — Needs re-verification against current Rootless 1.6.14.
8. **ViPER parameter update "TBD"** — Should be testable against ViPER 2.5.1.

## Validator Limitations

| Issue | Severity | Fix |
|-------|----------|-----|
| `check` is regex-based, not NSEEL-compiler-based | **Critical** | Need native validation harness linking against JamesDSP/NSEEL |
| Conformance tests count expected failures as suite failures | **High** | Add expected-result metadata to fixtures |
| 8 of 15 declared diagnostic codes have no linter implementation | **High** | Implement or defer explicitly |
| Section grammar regex uses `[ \t]` — may miss other whitespace variants | **Medium** | Verify against native source |
| No source-line mapping for compiler errors | **High** | Implement section-offset tracking |
| No native EEL runtime for deterministic DSP testing | **High** | Build or document limitation clearly |

## Planned Corrections (what v2 will change)

1. Repair profile.json: evidence status fields, real SHAs, remove invented claims
2. Add expected-result metadata to all conformance fixtures
3. Fix test command to report success when expected-failure fixtures fail correctly
4. Implement all 15 declared diagnostic codes in linter
5. Create all 20 missing documentation files with evidence-backed content
6. Create engine provenance doc with real SHAs from rjdsp-builds.md
7. Create schema files for profile and EELVault effects
8. Add signals.py, runtime.py, storm.py to CLI (already built)
9. Build CI workflow
10. Create shipped-script corpus and EELVault validation reports
11. Add pyproject.toml
12. Document native validator gap honestly — real NSEEL integration requires engine source access

## Remaining Limitations (after v2, documented honestly)

- **Native NSEEL compiler validation:** Requires building against JamesDSPManager/EEL_VM C source. Python `check` command uses section-split + syntax heuristics as best-effort until the native harness is built.
- **@slider reload behavior:** Exact Rootless 1.6.14 behavior needs on-device test. Current docs state "may trigger reload" as a conservative portable-policy statement.
- **ViPER 2.5.1 capabilities:** Partially verified from crash log analysis. Full capability matrix needs device access.
- **Editor audit:** Needs Android app source tree to verify keyword lists against runtime.
- **Runtime DSP tests against real NSEEL:** Python processor models are line-by-line ports and pass all signal matrix checks, but they are Python, not the actual NSEEL VM. Full native runtime verification requires the native harness.
- **Performance testing:** Requires native NSEEL timing on target hardware. Python render times are not representative.
- **C/C++ comparison harness:** Python reference models exist for all 6 processors. A formal diff harness using the same deterministic inputs and comparing Python model output is feasible now; comparing against actual C++ compiled reference requires building the original Airwindows/standalone C++ sources.