# Local RJDSP Build Workflow

The workbench owns the repeatable commands; the Android repositories remain in
`%USERPROFILE%/Documents` on Windows or `$HOME/Documents` on macOS/Linux.

## Toolchain

Run the doctor command first:

```bash
python tools/build.py doctor
```

The helper detects the Android SDK and the pinned local JDK 21 at
`~/jdk21/jdk-21.0.12.1+1`. Environment variables are scoped to the Gradle
process, so the shell's global Java installation does not need to change.

## Build all local APKs

```bash
python tools/build.py build
```

This builds the local `rootlessFdroid` `preview` and `debug` variants in both
repositories. Preview is the locally installable, debug-key-signed release-like
artifact used for device installs; the Gradle `release` output is unsigned in
these working trees and is not treated as an installable release APK.

The command prints each APK's path, size, SHA-256, package id, version name,
and version code. To inspect only installable arm64 artifacts without rebuilding:

```bash
python tools/build.py artifacts --build-type preview --abi arm64-v8a
python tools/build.py certs
```

To stage the two arm64 preview APKs in a folder for copying to Google Drive:

```bash
python tools/build.py publish \
  --destination "G:/My Drive" \
  --build-type preview \
  --abi arm64-v8a
```

Publishing never rebuilds or installs anything. It refuses to overwrite an
existing file unless `--overwrite` is supplied. Preview APKs are explicitly
named with `-preview`; they are locally signed development artifacts, not
official release builds.

## Device connection

With Wireless debugging already paired:

```bash
python tools/analysis/analyze.py device connect --reconnect
```

If more than one wireless device is advertised, the command prompts for a
selection. A stable selector avoids the prompt:

```bash
python tools/analysis/analyze.py device connect --reconnect --select SM-S928U
```

Use `device status --serial <adb-serial>` for operations after both phones are
connected. Wireless IP ports rotate; use `adb mdns services` or the reconnect
command rather than saving an old port.

## Capture status

`tools/audiogate/audiogate` is already built for arm64 and the OnePlus capture
transport has been exercised end to end. Check whether a real media session
and DSP effect chain are currently active:

```bash
python tools/analysis/analyze.py device audio-check --serial aa7f99bb
```

A capture is not evidence of DSP processing by itself. For a guarded capture,
start playback in Poweramp or FiiO Music first, then require the verified path:

```bash
python tools/analysis/analyze.py device capture tools/audiogate/probe.wav \
  --out captured.wav --serial aa7f99bb --require-media-path
```

The guard requires a playing media session and at least one nonzero
AudioFlinger effect chain before pushing or running audiogate. Rebuild it when
the C source changes:

```bash
bash tools/audiogate/build.sh
python tools/analysis/analyze.py device capture tools/audiogate/probe.wav --out captured.wav --serial aa7f99bb
```

The capture binary measures the audio path but does not by itself guarantee
that RJDSP is in the effect chain. Validate with `device cpu` and an
AudioFlinger effect-chain check while a real media player is playing.

## Signing policy

Local preview and debug APKs are development artifacts. Keep each repository's
keystore stable when updating an installed package; otherwise Android reports a
signature mismatch and requires uninstalling the old package. Do not rename a
preview APK to imply it is an official signed release. Before sharing an APK,
run `tools/build.py certs` and record the certificate fingerprint alongside the
artifact.
