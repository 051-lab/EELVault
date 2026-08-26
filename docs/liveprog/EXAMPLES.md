# Examples — RJDSP LiveProg EEL2

## Stereo Gain (minimal)

```eel
desc: Stereo Gain
slider1:0<-24,24,0.1>Gain (dB)
@init
gain = 1;
@sample
gain = exp(slider1 * 0.11512925464970228);
spl0 *= gain;
spl1 *= gain;
```

## DC Blocker

```eel
desc: DC Blocker
@init
r = exp(-2 * $pi * 5 / srate);
xm1L = ym1L = xm1R = ym1R = 0;
@sample
y = spl0 - xm1L + r * ym1L; xm1L = spl0; ym1L = y; spl0 = y;
y = spl1 - xm1R + r * ym1R; xm1R = spl1; ym1R = y; spl1 = y;
```

## One-Pole Lowpass

```eel
desc: One-Pole LP
slider1:5000<20,20000,1>Frequency (Hz)
@init
a = 0; lastL = lastR = 0;
@sample
a = 1 - exp(-2 * $pi * slider1 / srate);
lastL += a * (spl0 - lastL); spl0 = lastL;
lastR += a * (spl1 - lastR); spl1 = lastR;
```

## Stereo Widener

```eel
desc: Stereo Widener
slider1:50<0,100,1>Width (%)
@init
w = 0.5;
@sample
w = slider1 * 0.01;
mid = 0.5 * (spl0 + spl1);
side = 0.5 * (spl0 - spl1);
spl0 = mid + w * side;
spl1 = mid - w * side;
```

## Full examples in the Vault

See `dsp/` for production-quality processors:
- `dsp/channelx/` — Airwindows ChannelX console saturation (5 models)
- `dsp/soloconsole/` — Oversampled console drive with 4 style modes
- `dsp/dragon/` — Cassette tape emulator with wow/flutter
- `dsp/stillroom/` — Spatial ambience with early reflections
- `dsp/anima/` — Vintage harmonic engine
- `dsp/materialmemory/` — Virtual material resonator