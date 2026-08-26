# RootlessJamesDSP — ViPER4Android Edition v2.5.1

**Package:** `me.timschneeberger.rootlessjamesdsp.v4a` · versionCode **88** · debug-signed previews track the same key for seamless in-place upgrades.

## What's new in this release

- **Linear-phase toggle for the graphic & parametric EQs** — the previously dormant "minimum-phase" roadmap feature is now fully wired: the arbitrary-EQ coefficient generator is rebuilt in either mode, the switch lives on both EQ cards and stays in sync across their namespaces.
- **Speaker optimization retuned for compact drivers** — the curve now does its work in the presence and air bands a phone speaker can actually reproduce, and the wet/dry blend follows the dial.
- **Shutdown hardening** — the rootless processor releases its `AudioRecord`/`AudioTrack` before joining the recorder thread (interrupt alone does not unblock blocking I/O), and root-mode session dumps are torn down in a fixed order.
- **Reliable engine close** — the DSP handle is freed synchronously instead of on a 100 ms timer that could free a freshly recreated handle.
- **Release signing guard** — release/preview builds fail fast unless a keystore is provided via Gradle properties or `RELEASE_*` environment variables; the debug keystore is no longer silently reused.
- **CI improvements** — workflows run the JVM unit test suite, and the fork workflow builds a debug-signed preview instead of an unsigned release.

## Downloads

| ABI | Signed release APK |
|---|---|
| arm64-v8a | `RootlessViPER4Android-v2.5.1-rootless-fdroid-arm64-v8a-release.apk` |
| armeabi-v7a | `RootlessViPER4Android-v2.5.1-rootless-fdroid-armeabi-v7a-release.apk` |
| x86 | `RootlessViPER4Android-v2.5.1-rootless-fdroid-x86-release.apk` |
| x86_64 | `RootlessViPER4Android-v2.5.1-rootless-fdroid-x86_64-release.apk` |
| universal | `RootlessViPER4Android-v2.5.1-rootless-fdroid-universal-release.apk` |

If in doubt, install the **universal** build (contains all ABIs).