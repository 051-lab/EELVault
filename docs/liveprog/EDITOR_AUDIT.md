# Editor Audit — Android App Syntax Highlighting

**Status:** Needs app source access for complete audit.

## Audit Procedure

The RootlessJamesDSP and ViPER Android apps include built-in text editors for `.eel` files with syntax highlighting and autocomplete. To audit them:

```bash
# 1. Extract keyword/resource lists from app source
grep -r "keyword\|highlight\|autocomplete" --include="*.xml" --include="*.kt" --include="*.java"

# 2. Common locations:
# Rootless: app/src/main/res/values/*.xml (arrays of keywords)
# ViPER:    app/src/main/res/values/*.xml

# 3. Compare against verified runtime support from spec/rjdsp-liveprog-profile.json
```

## Known Issues

| Issue | Evidence |
|-------|----------|
| Editor may list `while()` | Not verified in engine — shouldn't be offered as autocomplete |
| Editor may list `fft()` | Needs confirmation it's a JamesDSP extension |
| Editor may omit `tanh()` | Present in dragon.eel — engine supports it |
| ViPER editor may differ from Rootless editor | Fork-specific UI code |
| `$pi` constant highlighting | Should be in both editors |
| `===` vs `==` distinction | Neither editor distinguishes approximate vs exact comparison |

## Resolution

Until a full audit is performed:
- Trust the machine-readable profile over editor suggestions
- Verify any unfamiliar keyword against BUILTINS.md before using
- Report editor discrepancies as issues on the 051-lab repos