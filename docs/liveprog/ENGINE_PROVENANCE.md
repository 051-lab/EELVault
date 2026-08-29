# Engine Provenance

**Profile version:** 0.6.0-beta | **Last updated:** 2026-08-26 | **Evidence:** VERIFIED_SOURCE + VERIFIED_NATIVE

This document pins the exact native engine source the EELVault toolchain
validates against. The native validator (`native/build/eel_check.exe`) is
compiled from the pinned sources below, so `rjdsp-eel check` is a
host-faithful compiler gate, not a regex emulation.

## Source Repositories (pinned)

| Repository | Branch | HEAD commit | Purpose |
|------------|--------|-------------|---------|
| [timschneeb/RootlessJamesDSP](https://github.com/timschneeb/RootlessJamesDSP) | `master` | `60d25ae` | Android app (normal + debug variants) |
| [ThePBone/JamesDSPManager](https://github.com/ThePBone/JamesDSPManager) | `extensions` | `1b9f89dbd4b332a07724beb41d58bc2ffcb05395` | Native audio engine + NSEEL EEL2 VM |
| [051-lab/RootlessJamesDSP-ViPER4Android-Edition](https://github.com/051-lab/RootlessJamesDSP-ViPER4Android-Edition) | (fork) | see `docs/rjdsp-builds.md` | ViPER4Android UI fork (same engine lineage) |

## How the pins were resolved

1. `reference/rjdsp-src/` is a full clone of `timschneeb/RootlessJamesDSP`
   at `60d25ae` (verified: `git log -1`).
2. Its `.gitmodules` pins the JamesDSPManager submodule to
   `app/src/main/cpp/libjamesdsp`; the checked-out gitlink SHA is
   `1b9f89dbd4b332a07724beb41d58bc2ffcb05395` (verified:
   `git ls-tree HEAD app/src/main/cpp/libjamesdsp`).
3. The submodule content is vendored under
   `reference/rjdsp-src/app/src/main/cpp/libjamesdsp/` and a copy of the
   EEL2 sources used by the native validator lives in `native/vendor/eel2/`.

## Native engine source paths

| Component | Path (in JamesDSPManager 1b9f89d) |
|-----------|-------------------------------------|
| LiveProg section splitter + load | `Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/liveprogWrapper.c` |
| NSEEL compiler | `Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/eel2/nseel-compiler.c` |
| NSEEL runtime | `Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/eel2/nseel-ram.c` |
| Bison grammar (nseelparse) | `Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/eel2/y.tab.c` |
| String runtime | `Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/eel2/s_str.c` |
| Public API | `Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/eel2/ns-eel.h` |
| Internal types (compileContext, float vars) | `Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/eel2/ns-eel-int.h` |
| JNI wrapper (setLiveprog entry) | `app/src/main/cpp/libjamesdsp-wrapper/JamesDspWrapper.cpp` |

## Relevant compile definitions

- `NSEEL_CODE_COMPILE_FLAG_COMMONFUNCS` (=1) passed to
  `NSEEL_code_compile_ex(vm, initCode, 0, 1)` for `@init` (allows shared
  functions to be used by later sections).
- `NSEEL_code_compile(vm, sampleCode, 0)` (flags 0) for `@sample`.
- Host variables registered: `srate`, `spl0`, `spl1` via
  `NSEEL_VM_regvar` (source: `LiveProgConstructor`/`LiveProgLoadCode`).

## Numeric type (resolved from source, not inferred)

| Layer | Type | Source |
|-------|------|--------|
| NSEEL VM variable | `float` (32-bit IEEE-754 single precision) | `ns-eel-int.h`: `varTable_Values` is `float **`, `nseel_createCompiledValue(compileContext*, float)` |
| Host variable pointer | `float *` | `ns-eel.h`: `float *NSEEL_VM_regvar(...)` |
| JamesDSP audio buffer | `float` | `liveprogWrapper.c LiveProgProcess`: `jdsp->tmpBuffer[...]` is float |
| Cast path | `float*` -> sample -> `(float)*eel->input1`, NaN/Inf sanitized to 0 | `liveprogWrapper.c LiveProgProcess` |

## Splitter semantics (VERIFIED_NATIVE)

The `LiveProgStringParser` splitter is raw substring search:

- `strstr(eelCode, "@init")` and `strstr(eelCode, "@sample")` — the marker
  is found ANYWHERE (including inside comments/desc lines). Leading
  whitespace is accepted. Trailing whitespace/comments are accepted.
- ONLY `@init` and `@sample` are recognized. `@slider`/`@block` are NOT
  handled by this engine version; their marker text is absorbed into the
  surrounding recognized section and typically fails to compile.
- Unknown markers between `@init` and `@sample` become part of the `@init`
  body and fail with `syntax error: '@<name>'`.
- Empty `@init` fails rc=-1; empty `@sample` fails rc=-3.
- Duplicate `@sample`: second occurrence lands in the sample body and fails
  with `syntax error: '@sampl'`.

These behaviors are demonstrated by the 15 native proof fixtures in
`tests/eel_conformance/native_proof/` and reproduced by
`rjdsp-eel test-native`.
