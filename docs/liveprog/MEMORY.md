# Memory Model — RJDSP LiveProg EEL2

**Evidence:** VERIFIED_SOURCE (confirmed via 41-script shipped corpus).

## Flat Memory Array

EEL2 uses a single flat memory space indexed from 0:

```eel
bufL = 0;       // allocate left delay buffer at index 0
bufR = 4096;    // allocate right delay buffer at index 4096

bufL[0] = 1.0;  // write to buffer
x = bufL[100];  // read from buffer
```

## Allocation Convention

1. Assign sequential index pointers in `@init`
2. Zero freshly allocated buffers with `loop()`
3. Track total memory used to stay within engine limits

```eel
@init
DELAY_SIZE = 2048;
bufL = 0;           // starts at index 0
bufR = DELAY_SIZE;  // starts at index 2048
total_mem = DELAY_SIZE * 2;

i = 0;
loop(total_mem,
    i[0] = 0;   // index 0 + offset i
    i += 1;
);
```

## Bounds Behavior

- **Read past end:** Returns 0 silently (no crash, no error)
- **Write past end:** Undefined — may corrupt other state
- No bounds checking by the VM

## Indexing Pattern Portability

```eel
// WRONG on EEL — negative index wraps unexpectedly:
bufL[(pos - 1) % SIZE]

// CORRECT — use addition to stay positive:
bufL[(pos + SIZE - 1) % SIZE]

// Ring buffer with power-of-2 size:
bufL[(pos - 1) & MASK]  // ONLY safe when pos >= 1
bufL[(pos + SIZE - 1) & MASK]  // Always safe
```

## Memory Limits

- Engine-dependent, not yet quantified for Rootless/ViPER builds
- 41-script shipped corpus: typical usage 1K-256K samples (4 KB - 2 MB)
- EELVault processors: 4K-16K samples typical
- Portable policy: stay under ~1M samples (8 MB) of declared memory

## Do Not

- Allocate memory in `@sample` or `@block`
- Access uninitialized buffers — zero them first
- Use negative indices
- Assume bounds checking will catch errors