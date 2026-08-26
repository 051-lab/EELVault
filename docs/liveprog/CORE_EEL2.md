# Core EEL2 — Language Reference

Profile-targeted reference of verified EEL2 syntax as implemented by the 051-lab JamesDSP/NSEEL runtime.

**Evidence status:** Unless marked otherwise, claims are VERIFIED_SOURCE (confirmed in shipped script corpus) or INFERRED (consistent across all 41 shipped scripts).

## Statement Groups

```
// EEL uses parentheses for grouping — NOT C braces
(
    x = a + b;
    y = x * 2;
);
```

## Conditionals

```eel
// Ternary (preferred)
result = condition ? true_val : false_val;

// Binary conditional (returns 0 for false)
result = condition ? true_val;

// Nested
result = a ? (b ? x : y) : z;
```

## Approximate vs Exact Comparison

```eel
a == b    // approximate equality (tolerant)
a != b    // approximate inequality
a === b   // exact equality (bitwise)
a !== b   // exact inequality
```

## Operators

| Op | Meaning |
|----|---------|
| `+ - * / %` | Arithmetic |
| `& | ~` | Bitwise |
| `<< >>` | Shift (right-shift is arithmetic/sign-extending) |
| `~=` | XOR-assign |
| `< > <= >=` | Relational |
| `&& || !` | Logical |

## Assignment

```eel
x = value;
x += 1;  x -= 1;  x *= 2;  x /= 2;
x ~= mask;   // XOR-assign
x |= flag;   // OR-assign
x &= mask;   // AND-assign
```

No `++` or `--`. Use `x += 1`.

## Functions

```eel
function my_func(arg) local(temp)
(
    temp = arg * 2;
    temp;  // last expression is return value
);
```

- Functions must be defined before use
- Place shared functions in `@init` for guaranteed @sample visibility
- `local()` declares per-call temporary variables
- No recursion support

## Loops

```eel
i = 0;
loop(count,
    // body
    i += 1;
);
```

`while()` is not verified for the target engine. Prefer `loop()`.

## Memory

```eel
buf_start = 0;      // allocate by assigning a base index
buf_start[0] = 1.0; // access by offset
```

Flat array, no bounds checking, out-of-bounds read returns 0.

## Constants

```eel
$pi       // 3.14159...
0xFF      // hexadecimal
0.001     // decimal (prefer over 1e-3)
```

## Comments

```eel
// single line comment
```