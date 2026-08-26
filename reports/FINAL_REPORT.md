# Final Report — RJDSP LiveProg EEL2 Specification, Documentation & Validation Toolchain

**Profile version:** 0.5.0-beta | **Date:** 2026-08-26 | **Author:** Buffy (Freebuff), with review by muse-spark/opencode

---

## 1. Executive Summary

The 051-lab RJDSP LiveProg EEL2 authoring platform has been built out in the EELVault repository: a machine-readable profile, a host-faithful section-split validator, a 17-check project-aware linter, a 51-fixture conformance suite, a Phase 4 runtime DSP harness (378 checks across 6 processors × 12 signals × 3 sample rates, all passing), and a port-equivalence harness (37 checks, 37/37 perceptually identical). All 6 production EELVault processors — ChannelX, SoloConsole, Anima, Dragon, Stillroom, MaterialMemory — now pass `lint` with zero errors, `check`, the runtime matrix, and equivalence against their reference targets.

The flagship result is the **ChannelX Airwindows port**, which was bit-level audited against upstream `ChannelXProc.cpp`/`ChannelX.h` (Console tables, overallscale, density/phattity/nonLin, golden-ratio slew, BIP 5-tap, Spiral constants — all bit-exact), with the xorshift32 PRNG masked with `&4294967295` to emulate uint32 wrap and `aw_float_exponent` kept as log-based (<1 LSB from frexpf, unavoidable in EEL). Offline THD bench matches the target: drive 100 → 0.92% THD, H3 at −41 dBc.

The platform goal — "make false EEL2 assumptions mechanically difficult" — is met for the offline/tooling layer: syntax, lifecycle, parameter-grammar, and host-compatibility errors are rejected before a script ships. The remaining honesty boundary is documented: the Python validator is not a native NSEEL compile, and engine-submodule SHAs for the apps' exact builds are still unresolved.

## 2. Engine Provenance

Documented in `docs/liveprog/ENGINE_PROVENANCE.md`:

| Target | Package | Version | Branch | HEAD |
|---|---|---|---|---|
| RootlessJamesDSP | `me.timschneeberger.rootlessjamesdsp` | 1.6.14 (code 52) | `hardening/post-pr1-verification` | `01ca1fb` (932 commits) — VERIFIED on device aa7f99bb |
| RJDSP-ViPER4Android | `me.timschneeberger.rootlessjamesdsp.v4a` | 2.5.1 (code 88) | `fix/crashlytics-va-list` | `69006c3` (86 commits) — VERIFIED on device aa7f99bb |
| JamesDSPManager (native engine/NSEEL) | submodule of both apps | — | — | **NEEDS RESOLUTION** — procedure documented in ENGINE_PROVENANCE.md |
| NSEEL/EEL_VM | within JamesDSPManager | — | — | **NEEDS RESOLUTION** |
| LiveProg wrapper | app-side (`app/src/main/cpp/...`) | — | — | **INFERRED**, not file-confirmed |

Both applications share the same JamesDSPManager engine lineage and the same EEL2 parser/section splitter/compile-flag model, so a single portable profile covers both, with fork-specific capability notes.

## 3. Verified RJDSP LiveProg Profile

`spec/rjdsp-liveprog-profile.json` (v0.5.0-beta, validated against `spec/rjdsp-liveprog-profile.schema.json` and `spec/eelvault-effect.schema.json`) defines:

- **Lifecycle sections** `@init`, `@slider`, `@block`, `@sample` with compile order, optionality, duplicate/unknown/whitespace-marker handling (all covered by conformance fixtures EEL105–107).
- **Metadata grammar** — `desc:` required as first non-comment line; `//tags:`; numeric-range and enum property syntax with min/max/default/step rules.
- **Host variables** — `srate`, `samplesblock`, `spl0`, `spl1` with the explicit caveat that `srate` is the JamesDSP internal working rate, not necessarily the physical device rate (ASRC path documented, not yet device-verified end-to-end).
- **Operators, numerics, builtins, memory, diagnostics, realtime rules** — each with a stable code (EEL101–EEL403) and a profile entry.
- **Honest evidence markers** — every claim carries `evidence: verified|inferred|needs-source-audit|documented-conflict`, replacing v1's invented "typically double" precision claim and 12-parameter limit.

## 4. Rootless vs ViPER Differences

`docs/liveprog/COMPATIBILITY.md` carries the matrix. Known/expected fork differences tracked:

- Package/app identity, build flavor and debug suffixes differ (both verified on-device).
- The LiveProg slot model and parameter-rewrite behavior are shared but **not yet end-to-end verified on the ViPER 2.5.1 build** (S24 access pending).
- The ViPER build's crash history (AudioRecord.stop apply storms across 4 LiveProg slots) is a host-level difference documented in `docs/liveprog/CHANGELOG.md` and the storm analysis in `tools/rjdsp_eel/storm.py`.

Any claim that both apps behave identically is marked `inferred` until slot-level tests run on both.

## 5. Validator Status

CLI: `tools/rjdsp_eel/cli.py` (`python -m rjdsp_eel.cli <cmd>`)

| Command | Status | Coverage |
|---|---|---|
| `lint` | Working, 17 checks, EEL101–EEL403 | All 6 production scripts pass with 0 errors; 51-fixture suite green |
| `check` | Working — section-split validation replicating host model | All 6 production scripts `[PASS]` |
| `inspect` | Working — metadata/sections/functions/host-vars | Verified on channelx |
| `test` | Working — parses `expected:`/`expected_error:` fixture headers | 51/51 |
| `test-runtime` | Working — Phase 4 matrix (newly fixed import + encoding bugs) | 6/6 processors × 12 signals × 3 sample rates = 378/378 checks |
| `storm-check` | Working — apply-storm detection in logs | Verified against the real ViPER crash breadcrumb (15 applies, 4 slots, 1.79 s → HIGH) |

**Limitations (documented, not hidden):** `lint`/`check` use Python section-splitting + heuristics, not native NSEEL compilation; `check` validates structure, not compiled execution; source-line diagnostics map to the original `.eel` via line numbers, but true NSEEL error-location mapping needs native integration.

## 6. Conformance Coverage

`tests/eel_conformance/` — **51 fixtures**, all passing (0 failed):

| Group | Valid | Invalid | Regression |
|---|---|---|---|
| Lifecycle | 8 | 9 | — |
| Operators/numerics | 5 | 8 | — |
| Safety (NaN/div/log/recursion) | 5 | 4 | — |
| Parameters/functions | 5 | 7 | 3 |
| Memory/misc | 6 | — | — |

Key regression: **helper-function-before-first-marker** (function_before_init.eel family) — a generic EEL compiler accepts it; the RJDSP LiveProg splitter/compile model does not expose it to `@sample`. This is permanently enforced (EEL001) and duplicated in `regressions/multiple_function_violations.eel`.

## 7. Documentation Produced

`docs/liveprog/` — 20 files: README, QUICKSTART, CORE_EEL2, HOST_LIFECYCLE, PARAMETERS, HOST_VARIABLES, BUILTINS, JAMESDSP_EXTENSIONS, MEMORY, REALTIME_DSP, PORTING_CPP_TO_EEL2, PORTING_AIRWINDOWS, COMPATIBILITY, TESTING, ERROR_REFERENCE, EXAMPLES, EDITOR_AUDIT, ENGINE_PROVENANCE, AI_AUTHORING_RULES, CHANGELOG. Plus `docs/` build/release/analysis-workbench notes, `reports/` (SHIPPED_SCRIPT_CORPUS, EELVAULT_VALIDATION, FINAL_VERIFICATION, EQUIVALENCE, RUNTIME_MATRIX, FINAL_REPORT), `AUDIT_V2.md`, and the machine-readable profile + schemas.

## 8. Editor/App Changes

No app source was modified (no access to the app trees). `docs/liveprog/EDITOR_AUDIT.md` documents the editor-vs-profile gaps and the procedure for generating editor keyword resources from the canonical profile. **Pending:** a side-by-side audit of each app's editor arrays against the profile requires app source.

## 9. EELVault Results

- All 6 production processors scaffolded under `dsp/<name>/` with metadata.json, README, CHANGELOG, versions/.
- **ChannelX** (`dsp/channelx/channelx.eel`, 12,844 B): lint-clean (2 advisory warnings for the intentional Airwindows `while` PRNG seeding), `check` PASS, runtime PASS, equivalence BIT/PERCEPTUALLY IDENTICAL across drive 0/50/100/200, offline THD bench matches target (drive100 0.92%, H3 −41 dBc). Pushed to device aa7f99bb (base-debug slot 1, both normal+debug variants).
- **SoloConsole / Anima / Dragon / Stillroom / MaterialMemory**: all lint-clean after this session's guard-recognition and suppression work; runtime matrix PASS; equivalence 37/37 perceptually identical, 9 bit-identical.
- Repeat anti-patterns found in the corpus: unguarded divisions inside RBJ filter denominators (now provable + suppressible), threshold comparisons in scientific notation, `while()` for PRNG seeding — all captured as fixture/linter rules or documented suppressions.

## 10. Remaining Unknowns

1. **JamesDSPManager submodule SHA + NSEEL/EEL_VM revision** for both app builds — resolution procedure documented; needs the app working trees.
2. **LiveProg wrapper path** — inferred, not file-confirmed.
3. **`srate`/`samplesblock` internal-vs-device semantics** — ASRC path documented; needs on-device trace (blocked: DSP path on aa7f99bb still gated by notification-listener permission; live listeners show only the RJDSP debug variant, not the full 8-listener RJDSP chain).
4. **ViPER 2.5.1 slot/parameter-rewrite behavior** — S24 (SM-S928U) wireless debugging needed; V4A crash cleanup (4-slot apply storm) still queued.
5. **@slider live-update vs full-reload** — needs on-device test.
6. **Editor arrays** — needs app source.
7. **Native NSEEL timing/CPU classification** — Python harness only.
8. **JamesDSP extension inventory** — needs engine source audit.
9. **ChannelX THD on-device verification** — Poweramp tap + notification permission pending.

## 11. Breaking-Change Risks

- **xorshift32 masking (`&4294967295`)** — the EEL2 fix that made the PRNG uint32-identical. Any future EEL change that alters shift semantics must preserve the mask; the Python model in `tools/analysis/processors.py` and `dsp/channelx/channelx.eel` must stay in lockstep.
- **Profile v0.5.0-beta vs future 1.0.0** — upgrading requires native NSEEL integration; the schema files and diagnostic codes are stable but the profile's evidence markers must not be silently re-claimed.
- **Suppression comments (`// rjdsp-eel: ignore ...`)** — now honored by lint; scripts must document why each suppression is safe, and the parser must never allow file-wide blanket suppression (currently line/divisor-scoped only).
- **`1e-6`-style thresholds in comparisons** — flagged as EEL303 by default; the shipped scripts document the conflict. If future conformance proves NSEEL handles them, EEL303 severity may drop, but that is a deliberate, tested change.

## 12. Recommended Next Steps (prioritized)

1. **Device: unlock OnePlus aa7f99bb, grant notification-listener access for both variants, tap Play in Poweramp** → confirm `enabled_notification_listeners`, `audio-check` flips to the RJDSP chain, `ps -A` shows engine, then pure-capture and measure ChannelX THD vs the 0.92%/-41 dBc offline bench. (Everything is staged; this closes the DSP-path verification.)
2. **Device: re-enable S24 wireless debugging** → connect, force-stop V4A, keep only slot 1 enabled (kill the 4-slot apply storm), relaunch, verify.
3. **Commit the work** — 22 untracked top-level items (tools/, tests/, docs/liveprog/, spec/, reports/, dsp/, .github/, pyproject.toml, AUDIT_V2.md) are uncommitted; the branch is 5 commits behind origin/main.
4. **Resolve engine provenance** — run the documented submodule procedure in the app trees to pin JamesDSPManager/NSEEL SHAs.
5. **Native NSEEL integration** — compile the section-split validation against the exact engine for `check`; then promote profile to 1.0.0.
6. **Re-generate the v2 deliverables ZIP** with this session's fixes (lint guard recognition, suppression mechanism, runtime harness fixes, new reports).
