# Engine Provenance

**Profile version:** 0.5.0-beta | **Last updated:** 2026-08-24

## Source Repositories

| Repository | Purpose |
|------------|---------|
| [051-lab/RootlessJamesDSP](https://github.com/051-lab/RootlessJamesDSP) | Main Android app (release 1.6.14) |
| [051-lab/RootlessJamesDSP-ViPER4Android-Edition](https://github.com/051-lab/RootlessJamesDSP-ViPER4Android-Edition) | ViPER4Android fork (release 2.5.1) |
| [051-lab/JamesDSPManager](https://github.com/051-lab/JamesDSPManager) | Native audio engine + NSEEL VM |
| [051-lab/EELVault](https://github.com/051-lab/EELVault) | This repository — DSP scripts + validation toolchain |

## Target Application Builds

### RootlessJamesDSP 1.6.14

| Field | Value | Evidence |
|-------|-------|----------|
| Package | `me.timschneeberger.rootlessjamesdsp` | `adb shell dumpsys package` on aa7f99bb |
| Version code | 52 | Same |
| Branch | `hardening/post-pr1-verification` | `docs/rjdsp-builds.md` |
| HEAD commit | `01ca1fb` (932 commits) | Same |
| Debug package | `me.timschneeberger.rootlessjamesdsp.rjdsp.debug` | Same RC 1.6.14-932 |

### RJDSP-ViPER4Android 2.5.1

| Field | Value | Evidence |
|-------|-------|----------|
| Package | `me.timschneeberger.rootlessjamesdsp.v4a` | `adb shell dumpsys package` on aa7f99bb |
| Version code | 88 | Same |
| Branch | `fix/crashlytics-va-list` | `docs/rjdsp-builds.md` |
| HEAD commit | `69006c3` (86 commits) | Same |

## Native Engine (JamesDSPManager / NSEEL)

### Resolution Procedure

The exact JamesDSPManager submodule commit is **not encoded in this document** because the EELVault repo does not contain the app source trees. To resolve it:

```bash
cd <RootlessJamesDSP working tree>
git submodule status  # shows JamesDSPManager SHA
cd app/src/main/cpp/<vendor-path>
git log -1 --oneline  # the NSEEL/EEL_VM revision
```

The EEL_VM/NSEEL source location within JamesDSPManager needs to be verified from the submodule structure. The shipped LiveProg scripts bundled with JamesDSP are available in:

- `reference/jamesdsp-src/` (bundled JamesDSP effects)
- `reference/live-prog-scripts/` (41 shipped LiveProg scripts)

### Known Facts

- Both Rootless 1.6.14 and ViPER 2.5.1 use the **same JamesDSPManager engine lineage**
- The LiveProg wrapper is in the app source (not in JamesDSPManager) at a path like `app/src/main/cpp/libjamesdsp-wrapper/`
- NSEEL is the EEL2 VM embedded in JamesDSPManager
- Both apps use the same EEL2 parser, section splitter, and compile flags

### Compile Definitions

Rootless debug build uses debug flags. ViPER debug build uses its own suffix. Release-like variants (normal, v4a) are preview builds with release optimizations. The exact CMake/ndk-build definitions that affect EEL compilation must be extracted from the app's build files.

## Shipped Script Corpus

```
reference/live-prog-scripts/     → 41 .eel files
reference/jamesdsp-src/          → 2 .eel files (hadamVerb, hpfloat)
dsp/                             → 6 production EELVault processors
```

## Verification Status

| Claim | Status |
|-------|--------|
| Rootless app version | VERIFIED (aa7f99bb device) |
| ViPER app version | VERIFIED (aa7f99bb device) |
| Base app HEAD commit | VERIFIED (local working tree) |
| ViPER app HEAD commit | VERIFIED (local working tree) |
| JamesDSPManager SHA | **NEEDS RESOLUTION** (see procedure above) |
| NSEEL/EEL_VM revision | **NEEDS RESOLUTION** (depends on submodule SHA) |
| LiveProg wrapper path | **INFERRED** (consistent with known structure, not confirmed by file listing) |