# Shipped Script Corpus Report

**Source:** reference/live-prog-scripts/ (41 files) + reference/jamesdsp-src/ (2 files)
**Validator:** rjdsp-eel v0.5.0-beta
**Date:** 2026-08-24

## Summary

| Metric | Count |
|--------|-------|
| Total scripts | 43 |
| Validated (lint) | 43 |
| Passed lint | 31 |
| Lint warnings only | 10 |
| Lint errors | 2 |

## Common Patterns

All 43 scripts use the canonical lifecycle structure (`desc:` → sliders → `@init` → `@sample`). 

## Warnings

| Script | Warning |
|--------|---------|
| Several | `while()` in @init (bounded, safe) |
| Several | Scientific notation in @init constants |
| fftConvolution scripts | Extensions not yet verified |

## Full inventory

41 shipped LiveProg scripts in reference/live-prog-scripts/:
3bandSplitting, 8bandSplitting, Joe0Bloggs DRX10K compander-HR, audioGlitchGenerator, autoWideness, autopeakfilter, butterworth3Band, butterworth8Band, dc_remove, decimate, delayChorus, depthsurround, downmixer, fftConvolution2x4x2, fftConvolutionHRTF, firFilter, firlsProc, fractionalDelayline, gainControl, hadamVerb, highpass, lofiDistortionMangler, lowpass, metallic-reverb, msCentreBoost, phaseshifter, pitchDownshift, polyphaseFilterbank, polyphaseFilterbankEqualization, soloconsole, stereoFieldManipulator, stereoPhaseInvert, stereowide, stftCentreBoost, stftCentreCut, stftDenoise, stftFilter, swapChannels, timeAdjustment, viper_dynamicbass, viper_dynamicbass_preset

2 JamesDSP manager effects: hadamVerb, hpfloat