# Airwindows Listening Box

This preset runs `ChannelX -> ToTape9 -> Srsly3 -> X2Buss` in four RootlessViPER4Android LiveProg slots. The canonical processor files retain Airwindows factory defaults; `chain.json` supplies the quieter listening preset used by the release builder.

## Build

```powershell
python tools/build_airwindows_chain.py --preset conservative --out "$env:USERPROFILE\Downloads\Airwindows_Listening_Box_RJDSP_V4A-v1.0.0.zip"
```

The builder changes only control declarations and matching initialization assignments. It then lints and compiles every generated script before creating the ZIP.

## S10 / low-power build

```powershell
python tools/build_airwindows_chain.py --manifest dsp/airwindows-listening-box/chain-s10.json --out "$env:USERPROFILE\Downloads\Airwindows_Listening_Box_S10_Low_Power.zip"
```

This separate build keeps the same four stages, controls, conservative defaults, and processing equations. It checks controls every 32 samples instead of every sample and removes repeated calculations from the hot path. At 48 kHz, control changes can take up to 0.67 ms to apply.

## Conservative preset

| Stage | Settings |
|---|---|
| ChannelX | SSL, Drive 25%, Output 1.0 |
| ToTape9 | Input .48, Flutter .05, Head Bump .18, Head Frequency .45, Output .42; remaining controls .50 |
| Srsly3 | Space .56, Q .42, Nonlin .18, Wet .25; Center .50 and Level 1.0 |
| X2Buss | Flat EQ, Threshold .95, Fader .50 |

Use the X2Buss fader as the only level-calibration control.

## Device rules

- Force-stop the normal RJDSP package before starting V4A. Both packages use the same AudioEffect UUID.
- On the unrooted S24, ADB can push and hash-check files but cannot edit the app's private slot preferences. Assign the four files in the V4A UI.
- Enable stages progressively. Stop if the engine PID changes, the effect disappears from AudioFlinger, or logcat records an AudioRecord exception.
- Four-stage processing does not require four host slots. If the repaired multi-slot host fails its stress gate, use a combined slot-1 build and leave slots 2 through 4 disabled.

## Reference gate

```powershell
python tools/audit_airwindows_chain.py --all --sample-rate 48000 --frames 4096 --report build\airwindows-reference-48k.json
```

The audit compiles the pinned MIT-licensed Airwindows sources, processes one frame per callback to match LiveProg host semantics, renders the real EEL scripts through the pinned NSEEL engine, and requires correlation of at least .999 with RMS residual below -60 dB.
