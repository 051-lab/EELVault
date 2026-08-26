# Security

This document describes the security model of the EELVault toolchain, with
particular attention to any operations that require elevated trust.

## Trust Model

EELVault contains four categories of code:

| Category | Risk | Description |
|----------|------|-------------|
| `.eel` DSP scripts | None | Data files loaded by the user's audio engine. No executable code on the host. |
| `tools/rjdsp_eel/` | None | Pure-Python static analysis. Reads `.eel` files, writes nothing. No subprocess calls. |
| `tools/analysis/` | Low | Offline rendering, measurement, and comparison. Reads WAV files, writes CSV/Markdown reports. No shell execution unless the user runs `analyze.py device ...` commands. |
| `tools/analysis/device.py` | **Moderate** | Wraps ADB for on-device deployment and capture. Can escalate the connected Android device to root. |

## Device Access (`tools/analysis/device.py`)

The device module is the only component that interacts with external hardware.
It is **opt-in**: nothing in this repository communicates with a device unless
the user explicitly runs one of these commands:

```bash
python tools/analysis/analyze.py device status    # read-only device info
python tools/analysis/analyze.py device deploy    # push .eel to device
python tools/analysis/analyze.py device capture   # play + capture audio
```

### Root Escalation

Before running `deploy` or `capture`, the tool calls `ensure_root()`, which
runs `adb root` on the connected Android device. This:

- Restarts the ADB daemon as root on the device (takes ~2 seconds).
- Is scoped to the device — the host does not gain root.
- Requires a **rooted device** with **USB debugging enabled**.
- Fails early and reports the error if the device is not rooted.

You can verify what commands will run without executing them by using the
`--dry-run` flag:

```bash
python tools/analysis/analyze.py device deploy --dry-run channelx
python tools/analysis/analyze.py device capture --dry-run --require-media-path
```

### Temporary Files

- Audio capture creates temporary `.pcm` files in the system temp directory.
  These are read and deleted immediately. If the process crashes mid-capture, a
  leftover `.pcm` file may remain — it contains raw audio samples and is
  automatically cleaned up on the next run.

### What Device Access Does NOT Do

- Does not read or modify personal files on the device
- Does not install or uninstall applications
- Does not access the network (ADB is local USB or LAN)
- Does not interact with any server or cloud service

## What EELVault Does NOT Contain

- No network clients or servers
- No credential storage
- No background services or daemons
- No auto-executing hooks (the `.githooks/pre-commit` gate must be installed
  manually via `git config core.hooksPath .githooks`)
- No third-party dependencies beyond Python stdlib and ANSI C

## Reporting

To report a security concern, open an issue on the repository with the
`security` label, or contact the maintainer directly.

## Build Provenance

The EELVault repository does not distribute pre-built binaries. The only
compiled artifact (`tools/audiogate/audiogate.c`) must be built locally from
source using the Android NDK via `tools/audiogate/build.sh`. The source is
small (~200 lines), auditable, and documented in its README.