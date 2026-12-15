# Listening Tone

Version 0.1.0. Experimental stereo bass and clarity processor for LiveProg.

An original processor inspired by the bass-character and clarity controls of the SPL Vitalizer. It is not a circuit model or a verified reproduction of the hardware. The first version is intended for listening to complete songs with gentle settings.

## Controls

| Control | Default | Behavior |
|---|---|---|
| Bass Amount | 20% | Adds the selected bass contour. Zero disables bass shaping. |
| Bass Character | 0 | Blends between Soft at -100 and Tight at +100. Soft adds a broad low-frequency lift. Tight adds a narrower bass contour with a small lower-mid reduction. |
| Clarity | 15% | Adds a gentle high-frequency lift and small midrange reduction. Zero disables it. |
| Output Trim | -6 dB | Shared headroom adjustment for processed and bypass audio. Range -18 to 0 dB. |
| Compare | Process | Bypass selects the unprocessed signal with the same output trim. |

## Signal flow

Stereo input -> invalid-input guard -> separate left/right tone filters -> stereo-linked RMS matching -> smoothed process/bypass blend -> output trim -> emergency sample ceiling.

Four one-pole filters per channel provide the contours, at 80, 140, 350, and 3500 Hz. There is no intentional crossfeed, stereo widening, saturation, compressor, delay, or reverb. Gain matching links the channels while keeping separate filter states.

The level matcher follows stereo energy over about half a second, then smooths its correction over about 100 ms. Correction is bounded to 0.5–2 times. It approximately matches RMS after settling; it is not a perceived-loudness or LUFS matcher. Gain can move when the music changes. Both paths retain the output trim, so bypass is not unity-gain host bypass.

## Try it

1. Import `listening-tone.eel` through the LiveProg script picker in RootlessJamesDSP or the ViPER variant. Use a single slot.
2. Initially disable other LiveProg effects so you can hear this processor alone. Start playback at a comfortable low volume.
3. Keep Output Trim at -6 dB. Start with the supplied gentle defaults.
4. Let a passage play for a few seconds, then use Compare to switch between Process and Bypass. Listen for preference rather than extra volume.
5. Try Bass Character near -60 and +60. Raise Bass Amount or Clarity only if the track benefits.
6. For a neutral check, set Bass Amount and Clarity to zero. The result should equal the input with Output Trim applied.

For JDSP4Linux, load the same EEL file with its LiveProg file selector. Android and Linux application playback have not been tested for this release. Some hosts reload scripts on parameter edits, which resets the matcher and filter states and can cause an audible transition despite internal smoothing.

## Validation

Run from the EELVault root:

```powershell
python -m pytest tests/test_listening_tone.py -q
python -m tools.rjdsp_eel.cli lint dsp/listening-tone/listening-tone.eel
python -m tools.rjdsp_eel.cli check dsp/listening-tone/listening-tone.eel
```

The tests render the actual script through the pinned native NSEEL engine. They cover silence, DC, impulse, sine, noise, and full-scale signals at 44.1, 48, and 96 kHz, separate channel state, invalid input recovery, neutral/bypass gain, bass-character differences, level matching after settling, live control changes, and default output headroom at maximum tone controls.

## Limits

- Uncalibrated tonal approximation. Hardware measurements and listening comparisons are still needed before making any fidelity claim.
- A final clamp bounds samples to -1..1. It can distort if driven into clipping and does not prevent intersample peaks. Keep headroom, especially when chaining processors.
- No physical-device listening or CPU-load test yet. Native-engine checks do not prove compatibility with every app build.
- This is an optional sound coloration. It cannot recover information missing from a recording or guarantee that every song sounds better.

Reference: [SPL Vitalizer Mk3-T manual](https://spl.audio/wp-content/uploads/Manual-Vitalizer-Mk3-T_web-1.pdf). This release uses its own equations and no SPL source code.
