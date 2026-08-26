# Compatibility Matrix — RootlessJamesDSP vs RJDSP-ViPER4Android

**Profile version:** 1.0.0 | **Last verified:** 2026-08-24

## Target Applications

| | RootlessJamesDSP | RJDSP-ViPER4Android |
|---|---|---|
| Package | `me.timschneeberger.rootlessjamesdsp` | `me.timschneeberger.rootlessjamesdsp.v4a` |
| Version | 1.6.14 | 2.5.1 |
| Version Code | 52 | 88 |
| GitHub | `051-lab/RootlessJamesDSP` | `051-lab/RootlessJamesDSP-ViPER4Android-Edition` |
| Local HEAD | `01ca1fb` | `69006c3` |
| Engine | JamesDSPManager submodule | Same engine lineage |
| Verify Device | `adb shell dumpsys package <pkg> \| grep version` | Same |

## Lifecycle Sections

| Section | Rootless | ViPER | Portable Profile |
|---------|----------|-------|-----------------|
| `@init` | Supported, runs on load | Supported, runs on load | ✅ Use for initialization |
| `@slider` | Supported (may trigger reload) | Behavior TBD | ⚠️ Do not rely on state survival |
| `@block` | Supported, per-block | Behavior TBD | ✅ Use for block-rate work |
| `@sample` | **Mandatory** | **Mandatory** | ✅ Must write spl0/spl1 |

## Parameter Handling

| Capability | Rootless | ViPER | Portable |
|-----------|----------|-------|----------|
| `sliderN:` syntax | ✅ | ✅ | ✅ |
| Named `variable:` syntax | ✅ | TBD | ⚠️ Prefer `sliderN:` |
| Option lists `{A,B,C}` | ✅ | TBD | ✅ |
| Max slider count | 12+ | TBD | 12 (portable) |
| Parameter source rewrite | Yes | TBD | ⚠️ Precision loss possible |
| Live variable update | See @slider notes | TBD | ⚠️ May trigger full reload |

## Host Variables

| Variable | Rootless | ViPER | Notes |
|----------|----------|-------|-------|
| `srate` | ✅ Internal rate | ✅ Internal rate | NOT device rate |
| `samplesblock` | ✅ Block size | ✅ Block size | Internal block size |
| `spl0` | ✅ In/out | ✅ In/out | Write in @sample |
| `spl1` | ✅ In/out | ✅ In/out | Write in @sample |

## Built-in Functions (Verified on Rootless)

| Function | Rootless | ViPER | Notes |
|----------|----------|-------|-------|
| `abs`, `min`, `max` | ✅ | ✅ (assumed) | |
| `exp`, `log`, `pow` | ✅ | ✅ (assumed) | |
| `sin`, `cos` | ✅ | ✅ (assumed) | |
| `floor`, `ceil` | ✅ | ✅ (assumed) | |
| `rand` | ✅ | ✅ (assumed) | |
| `loop` | ✅ | ✅ (assumed) | |
| `$pi` | ✅ | ✅ (assumed) | |
| `sqrt` | ✅ (likely) | TBD | Not in current corpus |
| `while` | Not verified | Not verified | **Avoid** |
| `fft`/`ifft` | TBD | TBD | Unknown |
| JamesDSP extensions | TBD | TBD | Needs inventory |

## Multiple LiveProg Slots

| Capability | Rootless | ViPER |
|-----------|----------|-------|
| Slot count | TBD | TBD |
| Per-slot enable | ✅ | TBD |
| Slot interaction | Independent | TBD |

## Key Behavioral Differences

| Aspect | Rootless | ViPER | Impact |
|--------|----------|-------|--------|
| Parameter update | Source rewrite + maybe reload | TBD | State may not survive |
| Function visibility | @init → @sample OK | Same engine | ✅ |
| Functions before @init | May fail | Same engine risk | ❌ Place in @init |
| Sample rate | Internal via ASRC | Same engine | ✅ |
| Error reporting | App logcat | TBD | |

## Portable Profile Requirements

To ensure a script works on both targets:

1. `desc:` as first non-comment line
2. All parameters before `@init`
3. Functions defined in `@init`
4. `@sample` is present and writes `spl0`/`spl1`
5. Max 12 parameters
6. No scientific notation in executable code
7. No `while()` in `@sample`/`@block`
8. Denormal guard present
9. Division/log guards present
10. Separate L/R state
11. Design for full @init re-execution on reload

## Open Questions (needs device verification)

- [ ] Exact function visibility model on ViPER
- [ ] @slider native execution vs reload on ViPER
- [ ] Parameter rewrite precision on ViPER
- [ ] Multi-slot behavior on both variants
- [ ] JamesDSP extension inventory (FFT, convolution, sqrt helpers)
- [ ] while() support on both engines
- [ ] Scientific notation support in executable code
- [ ] Internal sample rate value on both variants
- [ ] Memory limits per variant
- [ ] @block timing precision

*This matrix should be updated whenever new device verification is performed.*