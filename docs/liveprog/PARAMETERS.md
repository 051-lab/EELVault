# Parameters — Slider and Control Declaration

## Grammar

```eel
// Numeric slider
slider1:0<-18,18,0.1>Input (dB)

// Named variable
drive:100<0,200,1>Drive (%)

// Option list (dropdown)
style:0<0,3,1{Polysoft,Foldback,Asymmetric,Bitcrush}>Style
```

## Rules

- **Position:** Between `desc:` and the first `@` section marker
- **Category:** `RJDSP_HOST_REQUIRED` — the Android parser validates these; NSEEL ignores them
- **Naming:** Unique, alphanumeric + underscore. `slider1` through `sliderN` or named variables
- **Ranges:** min, max, default, step must be finite. step > 0. Default within [min, max]
- **Option lists:** Default must be a valid index within the option count
- **Count:** No hard portable limit verified. Rootless accepts at least 11 (SoloConsole). The shipped corpus rarely exceeds 6.

## Update Semantics

| Target | Behavior | Evidence |
|--------|----------|----------|
| Rootless 1.6.14 | Source file may be rewritten on slider change. Behavior varies by host VM — some may trigger full reload, some may execute `@slider` natively. | INFERRED from corpus patterns |
| ViPER 2.5.1 | Multi-slot apply can trigger parallel AudioRecord restarts (apply-storm crash risk). See storm-check tool. | VERIFIED_TEST (crash log analysis) |

**Portable policy:** Design scripts so `@init` fully reconstructs all state. Do not depend on state surviving a parameter change.

## Precision Loss

The Android app rewrites parameter values into the source file as formatted floats. Avoid extremely small or high-precision defaults. Use `0.001` not `0.0000000001`.