# JamesDSP Extensions

**Status:** Needs source audit. The exact JamesDSP-registered extensions beyond core NSEEL must be inventoried from the EEL_VM source in JamesDSPManager.

## Known / Presumed Extensions

The shipped script corpus references patterns consistent with these extensions but source verification is needed:

| Extension | Evidence | Notes |
|-----------|----------|-------|
| `fft()` / `ifft()` | Shipped scripts (fftConvolution, stftFilter, etc.) | FFT-based processing confirmed by 8+ scripts |
| `convolve()` | fftConvolution scripts | Likely a JamesDSP wrapper |
| `firFilter()` / `firlsProc()` | Named scripts | FIR filter extensions |
| Polyphase filterbank | polyphaseFilterbank scripts | Multi-band processing |
| `hadamVerb()` | hadamVerb script | Reverb extension |

## Resolution Procedure

```bash
cd <JamesDSPManager working tree>
# Search for NSEEL extension registration:
grep -r "nseel_addfunc\|NSEEL_addfunc\|registerFunction" --include="*.c" --include="*.cpp"
grep -r "fft\|convolve\|fir" --include="*.c" --include="*.cpp" | head -30
```

## Portable Policy

Until extensions are verified:
- Only use extensions present in the shipped script corpus
- Do not assume any extension not listed in BUILTINS.md
- Prefer core EEL2 math over unverified extensions