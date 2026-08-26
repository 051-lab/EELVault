# audiogate — AAudio bridge for post-DSP capture

Plays raw 32-bit float PCM through the Android audio pipeline (including
RootlessJamesDSP's EEL2 effects) and simultaneously captures the processed
output. The Python workbench wraps/unwraps WAV headers.

## Build

```bash
# Requires Android NDK. On Mac/Windows, adjust HOST_TAG in build.sh.
export ANDROID_NDK_HOME=$HOME/Android/Sdk/ndk/27.0.12077973
bash tools/audiogate/build.sh
```

Produces `tools/audiogate/audiogate` — a statically linked arm64 binary (~150 KB).

## Deploy

```bash
adb root
adb push tools/audiogate/audiogate /data/local/tmp/
adb shell chmod 755 /data/local/tmp/audiogate
```

## Usage (standalone)

```bash
# 1. Push raw 32-bit float interleaved PCM (no WAV header)
python tools/analysis/analyze.py tone --out tone.wav --kind sine --freq 1000 --dur 3
python -c "
import sys; sys.path.insert(0,'tools/analysis'); import wavio
sr, ch = wavio.read_wav('tone.wav')
import struct
with open('tone.pcm','wb') as f:
    for v in ch[0]: f.write(struct.pack('f', v))
    for v in ch[1] if len(ch)>1 else ch[0]: f.write(struct.pack('f', v))  # stereo
"
adb push tone.pcm /data/local/tmp/

# 2. Run audiogate on device
adb shell /data/local/tmp/audiogate \
    /data/local/tmp/tone.pcm \
    /data/local/tmp/captured.pcm \
    --sr 48000 --ch 2 --dur 3.0 --preset 0

# 3. Pull and wrap as WAV
adb pull /data/local/tmp/captured.pcm .
# ... Python wraps captured.pcm into captured.wav ...
```

## Capture presets

AAudio input presets map to Android AudioSource values. On a rooted device
with RJDSP, the processed audio may appear on different presets depending
on device firmware and audio policy. Probe them:

```bash
# Try each preset with a 1 kHz sine and diff the outputs
for preset in 0 1 2 3 4 5 6 7 8 9 10; do
    adb shell /data/local/tmp/audiogate \
        /data/local/tmp/tone.pcm \
        /data/local/tmp/cap_${preset}.pcm \
        --sr 48000 --ch 2 --dur 2.0 --preset $preset 2>/dev/null
done

# Look for non-silent captures (the RJDSP output will have harmonics)
adb shell "ls -la /data/local/tmp/cap_*.pcm"
```

| Preset | AudioSource | Likely on rooted? |
|---|---|---|
| 0 | DEFAULT | Usually internal mic or loopback |
| 1 | MIC | Internal mic |
| 3 | VOICE_COMMUNICATION | Voice call path |
| 5 | CAMCORDER | May capture internal mix on some devices |
| 8 | UNPROCESSED | Raw mic — NOT what we want |
| 9 | VOICE_PERFORMANCE | Performance-tuned capture |

If no preset works, try explicit device routing:

```bash
# Enumerate input devices
adb shell dumpsys media.audio_flinger | grep -A2 "Input devices"

# Try with --capture-device <id>
adb shell /data/local/tmp/audiogate \
    /data/local/tmp/tone.pcm \
    /data/local/tmp/captured.pcm \
    --sr 48000 --ch 2 --dur 2.0 --capture-device <id>
```

## Troubleshooting

### Binary fails with "cannot open shared object file"
Make sure `-static` was used in the build. Check with:
```bash
adb shell file /data/local/tmp/audiogate
# Should show: statically linked
```

### Capture is silent
- Ensure audio is actually playing through RJDSP (check `device status`)
- Try different `--preset` values
- Check if another app is holding the audio focus
- On some devices, the capture stream needs the screen on

### "Permission denied" on capture
Root the device: `adb root && adb wait-for-device`
If still failing, the device's audio policy may restrict input routing.
Try running as the RJDSP user:
```bash
adb shell su <rjdsp_uid> /data/local/tmp/audiogate ...
```