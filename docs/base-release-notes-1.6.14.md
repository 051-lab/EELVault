# RootlessJamesDSP v1.6.14 (post-PR1 patch release)

**Package:** `me.timschneeberger.rootlessjamesdsp` · versionCode **52** (in-place upgrade from the 51 installs) · debug-key signed like all previous local builds.

## What's new

- **Native wrapper lifetime guards** — JNI wrappers are tracked in a live registry; every call verifies its handle is still live, and `free()` is now idempotent, closing the use-after-free window during engine release/close races.
- **Recorder shutdown timeout** — the rootless service waits at most 5 s for the recording thread and, if it stalls, deliberately retains the native engines instead of freeing them while the audio thread may still be inside JNI (failure is logged).
- **rjdsp.debug variant restored** — debug APKs of the F-Droid rootless flavor are named `me.timschneeberger.rootlessjamesdsp.rjdsp.debug` again so dev installs stay separate from the release app.
- **Sample-rate regression tests** — instrumented tests now probe the engine's native sampling state directly (test-only JNI) and assert that a same-rate route selection is a true no-op by checking the limiter's gain reduction survives.
- **Darwin packaging continued** — Airwindows Darwin filter packages from the post-PR1 line are included, with a consolidated CI matrix (API 34/35) and an enforced Python packaging test suite.

## Downloads

| ABI | Signed release APK |
|---|---|
| arm64-v8a | `JamesDSP-v1.6.14-52-rootless-fdroid-arm64-v8a-release.apk` |
| armeabi-v7a | `JamesDSP-v1.6.14-52-rootless-fdroid-armeabi-v7a-release.apk` |
| x86 | `JamesDSP-v1.6.14-52-rootless-fdroid-x86-release.apk` |
| x86_64 | `JamesDSP-v1.6.14-52-rootless-fdroid-x86_64-release.apk` |
| universal | `JamesDSP-v1.6.14-52-rootless-fdroid-universal-release.apk` |

If in doubt, install the **universal** build (contains all ABIs).