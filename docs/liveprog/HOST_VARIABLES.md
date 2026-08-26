# Host Variables — RJDSP LiveProg EEL2

## Registered Variables

| Variable | Type | Sections | Read/Write | Description |
|----------|------|----------|------------|-------------|
| `spl0` | float | `@sample` | Read+Write | Left channel sample |
| `spl1` | float | `@sample` | Read+Write | Right channel sample |
| `srate` | float | All | Read-only | JamesDSP internal processing rate |
| `samplesblock` | int | All | Read-only | Samples per processing block |

**Evidence:** VERIFIED_SOURCE — confirmed via shipped script corpus (41 scripts use spl0/spl1, 38+ use srate).

## srate Semantics

`srate` is the **JamesDSP internal processing rate**, NOT the physical Android device sample rate. The pipeline applies internal ASRC — `srate` reflects the post-ASRC rate.

## samplesblock Semantics

`samplesblock` reflects the block size at the internal processing rate, not the device's native audio block size.

## spl0 / spl1 Semantics

- Read: input sample for the current sample
- Write: output sample for the current sample
- Must be written in `@sample` — scripts that don't write spl0/spl1 produce silence
- Available **only** in `@sample` — not in `@init`, `@slider`, or `@block`

## Variables NOT Available

These do NOT exist in the RJDSP LiveProg host:

- `spl2` through `splN` — no multi-channel beyond stereo
- `mididef` / `midirecv` — no MIDI support
- `gfx_*` — no graphics/video variables
- `mouse_*` — no mouse input
- `play_state` / `play_position` — no transport info
- `tempo` / `ts_num` / `ts_denom` — no tempo info