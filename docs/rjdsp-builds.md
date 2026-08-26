# RJDSP Builds on OnePlus N200 — Version Verification (updated 2026-08-24)

Reference for device linking. Phone: OnePlus N200 (DE2117), root via adb.

## Installed on the phone right now

Verified 2026-08-24 with `device status --serial aa7f99bb`:

| Package | Version | VersionCode | Current state | Note |
|---|---|---:|---|---|
| me.timschneeberger.rootlessjamesdsp | 1.6.14-937 | 52 | Installed | **Base preview/release-like build**; `Liveprog/density.eel` remains enabled in slot 1 |
| me.timschneeberger.rootlessjamesdsp.rjdsp.debug | 1.6.14-937 | 52 | Installed | **Base repo debug build** |
| me.timschneeberger.rootlessjamesdsp.v4a | 2.5.1-94 | 88 | Installed | **V4A preview/release-like build** |
| me.timschneeberger.rootlessjamesdsp.debug | 2.5.1-94 | 88 | Installed | **V4A fork debug build** |

## Local Documents repos

| Repo | Branch checked out | HEAD commit | AndroidConfig |
|---|---|---|---|
| RootlessJamesDSP | hardening/post-pr1-verification | 01ca1fb (932 commits) | 1.6.14 / vc 51 |
| RootlessJamesDSP-ViPER4Android | fix/crashlytics-va-list | 69006c3 (86 commits) | 2.5.1 / vc 88 |

Uncommitted working-tree changes exist in both repos (build scripts, JamesDspWrapper.cpp,
build.gradle.kts). Neither HEAD is pushed to GitHub.

## GitHub (051-lab) vs local vs phone

| Repo on GitHub | Tags on GitHub | Branches on GitHub | vs local | vs phone |
|---|---|---|---|---|
| 051-lab/RootlessJamesDSP | none pushed (v1.6.14..v1.6.4 only local) | master @ 69f4bda | LOCAL is 2 commits ahead (b92dae2, 01ca1fb) on its own branch + uncommitted changes | Phone app 1.6.14 == local tag 1.6.14; GitHub has no tag for it |
| 051-lab/RootlessJamesDSP-ViPER4Android-Edition | v2.0.0, v1.2.0, v1.0.1, v1.0.0 (no 2.5.x) | debug/liveprog-x86_64-forensics, feature/liveprog-slider-block, viper-extras | LOCAL HEAD (69006c3) is 4 commits ahead of viper-extras; no local branch pushed | No GitHub tag corresponds to installed v2.5.1 app |

Verdict: the 051-lab GitHub repos have NOT been updated with the current local state.
v1.6.14 (base) and v2.5.1 (V4A) exist only locally, in working trees with uncommitted
changes. If other devices will install from GitHub, they will get older builds unless
local branches/tags are pushed or release APKs are attached.

## What the installed debug apps correspond to

- `rjdsp.debug` (1.6.14-932): produced by the BASE repo build.gradle — its
  androidComponents block renames the rootless-fdroid-debug variant to
  `me.timschneeberger.rootlessjamesdsp.rjdsp.debug`. Commit-count 932 == local base HEAD.
- V4A debug (`me...rootlessjamesdsp.debug`): produced by the V4A fork's debug build type
  (applicationIdSuffix ".debug"), versionName suffix "-<commitCount>".
  The current locally built V4A debug artifact is 2.5.1-94, vc 88; the installed package remains present and was verified in the 2026-08-24 status scan.

## Why the V4A debug app was not installed (answer to user's question)

- Checked `/data/system/packages.xml` and package records BEFORE installing: there was
  no record of `me.timschneeberger.rootlessjamesdsp.debug` ever being installed on this
  device, and `dumpsys package` returned "Unable to find package" — i.e. the debug V4A
  build had not survived on the phone (or was removed/wiped during re-setup on 08-10).
  No uninstall command was run by us during capture work. The "debug" app that WAS
  present (rjdsp.debug) is a debug build of the BASE repo, not of the V4A fork.
- Resolution: rebuilt the V4A debug from the local working tree and installed it.

## S24 current state

The Samsung S24 (`SM-S928U`) is connected through wireless debugging and has only the two release-like packages installed:

- `me.timschneeberger.rootlessjamesdsp`, version code 52
- `me.timschneeberger.rootlessjamesdsp.v4a`, version code 88

It is not rooted, so the OnePlus-only liveprog and audiogate operations are not expected to work there.

## Python workbench device capture (unrelated to linking, resume point)

See `docs/session-notes.md` — v0.3b RJDSP capture is still blocked on session
classification (USAGE_ASSISTANCE_SONIFICATION) and 0 effect chains in AudioFlinger.