# Porting C/C++ to RJDSP EEL2

A systematic guide for translating C/C++ DSP code to the 051-lab RJDSP LiveProg EEL2 runtime.

## Equivalence Levels

State which level your port achieves. Do not overclaim.

| Level | Definition | Typical Use |
|-------|------------|-------------|
| 1. Topology-equivalent | Same signal flow, different math | Algorithm sketch |
| 2. Mathematically-equivalent | Same equations, minor numeric diffs | Functional port |
| 3. Numerically-close | RMS residual < -60 dB vs reference | Quality port |
| 4. Perceptually-equivalent | Blind-test indistinguishable | Production release |
| 5. Bit-identical | Output matches to last bit | Rare; requires identical precision |

Almost no EEL2 port can be level 5 — differences in `fma()`, `long double`, and floating-point order are unavoidable.

## Syntax Translations

| C/C++ | EEL2 | Notes |
|-------|------|-------|
| `{ ... }` | `( ... )` | C braces are NOT valid EEL blocks |
| `if (x) { ... }` | `x ? ... : ...` | Ternary is the preferred conditional |
| `else if` | Nested `?:` | `a ? (b ? x : y) : z` |
| `x++` / `x--` | `x += 1` / `x -= 1` | No increment/decrement |
| `x ^= y` | `x ~= y` | XOR-assign uses tilde, not caret |
| `// comment` | `// comment` | Same |
| `fabs(x)` | `abs(x)` | No floating-point-specific abs needed |
| `fmin(a,b)` | `min(a,b)` | Same |
| `fmax(a,b)` | `max(a,b)` | Same |
| `powf(x,y)` | `pow(x,y)` | Same, double precision |
| `M_PI` | `$pi` | EEL built-in constant |
| `uint32_t` | Normal int + mask | See integer section below |
| `&&` / `\|\|` / `!` | `&&` / `\|\|` / `!` | Same |
| `0xFF` | `0xFF` or `$xFF` | Hex literals OK |
| `1e-3` | `0.001` | **Prefer explicit decimal** |

## Integer and Bitwise Operations

EEL integers are **32-bit signed**. Values >= 2³¹ wrap to negative.

### uint32_t Emulation

```eel
// C++: uint32_t v;
//      v ^= v << 13; v ^= v >> 17; v ^= v << 5;

// EEL (correct):
function aw_xorshift32(v)
(
    v ~= v << 13; v &= 4294967295;  // mask after each xor
    v ~= (v >> 17) & 32767; v &= 4294967295;  // arithmetic >> needs masking
    v ~= v << 5; v &= 4294967295;
    v;
);

// To get the unsigned interpretation:
function aw_u32(v)
(
    v < 0 ? v + 4294967296 : v;
);
```

### Right Shift

EEL right shift (`>>`) is **arithmetic** (sign-extending), not logical. Mask the result to get the logical shift value:

```eel
// C++:  uint32_t result = v >> 17;
// EEL:  result = (v >> 17) & 32767;
```

## Floating-Point Differences

| Feature | C++ | EEL2 | Impact |
|---------|-----|------|--------|
| `fma(a,b,c)` | Yes | **No** | Expand to `a*b + c` — slightly different rounding |
| `long double` | 80-bit x86 | Usually 64-bit | Intermediate precision may differ |
| `frexpf()` | Yes | **No** | Use `log`-based workaround (see Airwindows guide) |
| Denormals | CPU-dependent | CPU-dependent | Add denormal guard at @sample entry |

## Function and State Mapping

### C++ `static` → EEL @init variables

```cpp
// C++:  static float fpdL = 1.0f;
//       static float lastSampleL;

// EEL @init:
fpdL = 1.0;
lastSampleL = 0.0;
```

### C++ class members → EEL prefixed globals

```cpp
// C++:  class ChannelX { float mGainL, mGainR; };
//
// EEL:
gainL = 1.0;  // left channel state
gainR = 1.0;  // right channel state
```

Always separate L/R state unless intentional crosstalk.

## PRNG Translation

```cpp
// Airwindows xorshift32:
uint32_t fpdL;
fpdL ^= fpdL << 13;
fpdL ^= fpdL >> 17;
fpdL ^= fpdL << 5;

// EEL2 (verified bit-identical for 15M+ iterations):
fpdL ~= fpdL << 13; fpdL &= 4294967295;
fpdL ~= (fpdL >> 17) & 32767; fpdL &= 4294967295;
fpdL ~= fpdL << 5; fpdL &= 4294967295;
```

## Loop Translation

```cpp
// C++:  for (int i = 0; i < N; i++) { ... }
//
// EEL:
i = 0;
loop(N,
    ...
    i += 1;
);
```

Avoid `while()` in `@sample`/`@block` — it risks unbounded realtime computation.

## Common Porting Pitfalls

1. **Scientific notation**: `1.18e-38` → write as `0.000000000000000000000000000000000000118`
2. **Function order**: C++ supports forward declarations; EEL requires definition before use
3. **Braces**: C++ uses `{}` for blocks; EEL uses `()`
4. **Ternary chains**: C++ `if/else if/else` chains become nested `?:` which can be hard to read — add comments
5. **Array access**: EEL uses flat memory with manual index arithmetic, not C++ arrays
6. **Namespace/instance**: EEL `instance()` for multi-instance, but rarely needed for LiveProg

## Verification Pipeline

After porting, run through the official toolchain:

```bash
rjdsp-eel lint your_port.eel     # static diagnostics
rjdsp-eel check your_port.eel    # section-split validation
# Then: offline Python render model vs C++ reference
# Then: on-device audio capture vs reference
```