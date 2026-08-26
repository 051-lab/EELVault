# Error Reference — RJDSP LiveProg EEL2

Stable diagnostic IDs for the validator and linter. Each code is permanent — new codes are added but existing codes are never renumbered.

## Lifecycle Errors (EEL1xx)

| Code | Severity | Description | Typical Fix |
|------|----------|-------------|-------------|
| EEL101 | error | `desc:` missing or invalid | Add `desc: Your Name` as first non-comment line |
| EEL102 | error | Missing mandatory `@sample` | Add `@sample` section writing `spl0`/`spl1` |
| EEL103 | error | Parameter after `@init` marker | Move slider declarations before `@init` |
| EEL104 | error | Undefined function referenced | Define function in `@init` or verify builtin |
| EEL105 | error | Function defined outside valid section | Move function definition into `@init` |
| EEL106 | warning | Unknown lifecycle `@section` | Use only `@init`, `@slider`, `@block`, `@sample` |
| EEL107 | warning | Duplicate lifecycle section | Remove duplicate section marker |

## Parameter Errors (EEL2xx)

| Code | Severity | Description |
|------|----------|-------------|
| EEL201 | error | Slider default outside [min, max] |
| EEL202 | error | Slider step is zero or negative |
| EEL203 | error | Enum index does not match option count |
| EEL204 | warning | Exceeds portable parameter count limit |

## Syntax Errors (EEL3xx)

| Code | Severity | Description |
|------|----------|-------------|
| EEL301 | error | C-style braces `{ }` — use `( )` for EEL blocks |
| EEL302 | error | `++`/`--` or `while()` in @sample — use `loop()` |
| EEL303 | error | Scientific notation in executable code — use explicit decimal |

## Safety Warnings (EEL4xx)

| Code | Severity | Description |
|------|----------|-------------|
| EEL401 | error | Division by variable without zero guard in @sample |
| EEL402 | warning | `log()` call without positive-value guard |
| EEL403 | warning | Missing denormal protection |

## Style / Portability (EEL5xx)

| Code | Severity | Description |
|------|----------|-------------|
| EEL501 | warning | Suspected shared left/right state |
| EEL502 | warning | Possible read-before-initialize memory access |

## Known Restrictions (RJDSP_EEL_xxx)

| ID | Class | Description |
|----|-------|-------------|
| RJDSP_EEL_001 | function-visibility | Functions before first lifecycle marker may not be visible |
| RJDSP_EEL_002 | parameter-rewrite | Parameter source rewrite loses precision |
| RJDSP_EEL_003 | scientific-notation | Scientific notation unverified in target engine |
| RJDSP_EEL_004 | state-survival | DSP state may not survive parameter change |
| RJDSP_EEL_005 | uint32-emulation | 32-bit unsigned ints wrap negative in EEL |