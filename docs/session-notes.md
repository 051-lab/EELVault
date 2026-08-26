# Session Notes — Device Capture (v0.3b) Investigation

Status: **ON HOLD for user verification of RJDSP app versions/installs.**
Resume point: the RJDSP post-DSP capture work described below.

Last updated: 2026-08-24

## Goal (unblocked task)
Capture audio processed by RJDSP on the OnePlus N200 (DE2117) and verify it
against the workbench render models (SoloConsole THD+N ~12% at default drive).

## Current state of the pipeline

- `tools/audiogate/audiogate` — built (arm64, NDK auto-detected), deployed at
  `/data/local/tmp/audiogate` on the phone (9840 bytes, root).
- `analyze.py device capture` works end-to-end: pushes PCM, runs audiogate,
  pulls, wraps as WAV. Capture presets 0/5/9 all return audio.
- Pure PC-side tests: 90+ pass (`python -m unittest discover -s tools/analysis/tests`).

## The blocker found (why device numbers never matched the render model)

- audiogate uses AAudio, which creates its own audio session. RJDSP hooks
  AudioEffect on player sessions only — AAudio output is digitized but **never
  processed by RJDSP's DSP chain** (engine process never spawns).
- Verified two ways:
  - `dumpsys media.audio_flinger`: every output thread shows `0 Effect Chains`
    during audiogate playback.
  - THD+N measured with RJDSP processing OFF ≈ 2.7% vs ON ≈ 2.1% — i.e.
    identical within noise. No RJDSP coloring.
- RJDSP's own log shows why it ignores our sessions:
  `RootlessSessionDatabase: Skipped session NICE due to usage (....);
  usage=USAGE_ASSISTANCE_SONIFICATION; ... isUsageRecordable=false`
  adb `am start ... -t audio/wav` intents create sonification-classified
  sessions; RJDSP only processes recordable MEDIA sessions.
  Also enabled notification listener is a hard requirement for the app to see
  sessions at all (it was null on the phone; now enabled).

## Planned next step (when resumed)

1. On the phone, open Poweramp (`com.maxmpz.audioplayer`) or FiiO Music
   (`com.fiio.music`), navigate to `/sdcard/Music/probe.wav`, press play —
   creates a real USAGE_MEDIA session with notification metadata.
2. While it is playing, run:
   `python tools/analysis/analyze.py device capture /sdcard/live capture.wav`
   (audiogate in pure-capture mode).
3. Measure the capture: `measure captured.wav --f0 1000 --harmonics`.
   SoloConsole at default drive should show ~12% THD+N. Near 0% means RJDSP
   still not in the path.
4. Confirm `dumpsys media.audio_flinger | grep -i 'effect'` no longer shows
   0 effect chains.

## Verified facts about the phone (2026-08-23)

- RJDSP packages installed (see `rjdsp-builds.md`):
  - me.timschneeberger.rootlessjamesdsp v1.6.14 (vc 51)
  - me.timschneeberger.rootlessjamesdsp.rjdsp.debug v1.6.14-932 (vc 51)
    (this is a debug build of the BASE repo at local commit 932 and it is
    the "debug" app currently on the device)
  - me.timschneberger.rootlessjamesdsp.v4a v2.5.1 (vc 87) — the V4AP release
- RootlessJamesDSP debug (V4A fork debug build,
  `me.timschneeger...rootlessjamesdsp.debug`) NOT installed. No package
  record exists for it (checked packages.xml) — it was removed before or
  during setup on 08-10; no uninstaller ran in our session.
- Device: OnePlus N200, root available via `adb root`, audio HAL Qualcomm.

## Related todos seen later

- Record which RJDSP builds are on the phone + whether the local Documents
  repos match them (two repos: RootlessJamesDSP, RootlessJamesDSP-ViPER4Android)
- Check the 051-lab GitHub repos match the local ones.
- Optionally reinstall the V4A debug build from the local repo.

## Files of the investigation

- `tools/audiogate/` — C binary + build.sh + README (README has full build/deploy
  instructions).
- `tools/analysis/device.py` — `capture()`, `install_audiogate()`,
  `audiogate_installed()`.- `docs/analysis-workbench.md` — the plan doc; v0.3b section = this work.

## Reliability workflow verification (2026-08-24)

The repeatable workbench workflow is now implemented and verified:

- `python tools/build.py doctor` selects JDK 21 at `~/jdk21/jdk-21.0.12.1+1`, finds the Android SDK, adb, apksigner, and the V4A local preview keystore.
- `python tools/build.py build` successfully builds base and V4A `rootlessFdroid` preview and debug APKs for all configured ABIs. Current version codes are base 52 and V4A 88.
- Preview artifacts are development-signed, not official releases. The base preview/debug certificate SHA-256 is `a0f87f3d3173d90aee935aea1a16918e86cf48e7e601b0e91e96f69465f56375`; V4A preview/debug uses its repository keystore and SHA-256 `dfc8c77e9f4ec2b8ff5d133320df6f51eb2440fa32cb07f5d1a910199e3f9675`.
- `python tools/analysis/analyze.py device connect --reconnect --select SM-S928U` successfully reconnects the S24 through adb mDNS and its current rotating port. An explicit unknown selector is rejected; a sole unselected mDNS service may be used when adb has not yet listed the device.
- OnePlus status verification: `DE2117`, Android 16 / SDK 36, root yes; all four packages are present and `Liveprog/density.eel` remains enabled in slot 1 of the normal variant.
- S24 status verification: `SM-S928U`, Android 16 / SDK 36, root no; the two release packages (`me.timschneeberger.rootlessjamesdsp` and `.v4a`) are present.
- `device capture` was exercised on the rooted OnePlus with `probe.wav`: 97,344 frames captured, peak sample 0.4336. This validates the transport/capture pipeline; it does not by itself prove that RJDSP processed the stream. See the session blocker above regarding media-session classification and AudioFlinger effect chains.
- Full Python test suite: 98 tests passing after the final selector regression fix.

## Follow-up workflow (2026-08-24)

- `python tools/build.py publish --destination "G:/My Drive" --build-type preview --abi arm64-v8a` stages only the two arm64 preview APKs. It refuses to overwrite existing files unless `--overwrite` is supplied and preserves the `-preview` filename so local development artifacts are not mistaken for official releases.
- `python tools/analysis/analyze.py device audio-check --serial aa7f99bb` is a read-only preflight for the real-media experiment. Current result: media packages include FiiO and Poweramp, playback is stopped, and all four AudioFlinger output threads report `0 Effect Chains`.
- `device capture --require-media-path` refuses to run unless a playing media session and at least one nonzero AudioFlinger effect chain are present. This prevents a successful AAudio transport capture from being misreported as proof that RJDSP processed the signal.
- The physical playback experiment was completed on the OnePlus. Poweramp reached `PLAYING(3)` and AudioFlinger reported one active effect chain, so the guarded capture ran successfully: 144,000 frames at 48 kHz, peak sample 1.0000. The active chain was Qualcomm's `Volume listener for Music`, not RootlessJamesDSP; no RJDSP/V4A/EEL process appeared and the normal variant CPU probe found no running engine. Therefore the experiment verifies real media playback plus audiogate transport, but does **not** prove RJDSP processed the captured signal.

## Real-media capture verification (2026-08-23)

- The probe WAV was temporarily copied to `/sdcard/Download` and `/sdcard/Music`, indexed by FiiO, and removed after testing.
- Poweramp (`com.maxmpz.audioplayer`) was used for the stable long-form media session. The media session reported `PLAYING(3)` while the capture guard ran.
- `device audio-check` reported effect-chain counts `[0, 1, 0, 0]`; AudioFlinger identified the one chain as Qualcomm `Volume listener for Music`.
- Guarded capture succeeded with `tools/audiogate/probe.wav`: 144,000 frames, 48 kHz stereo, peak sample 1.0000. The temporary WAV and analysis reports were removed after inspection.
- `ps -A`, the AudioFlinger chain details, and `device cpu --variant normal` showed no active RootlessJamesDSP process or RJDSP-named effect. The result is **not** evidence of DSP processing.
- Next investigation: determine why the installed normal RJDSP variant does not create an engine/effect for the Poweramp media session—likely app activation/session database/notification-listener configuration—before attempting another audio comparison.
