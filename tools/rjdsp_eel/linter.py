"""rjdsp-eel lint: static profile-driven diagnostics for .eel files.

Each diagnostic maps to a stable error code from the machine-readable profile.
Severities: error (blocks release), warning (should fix), info (advisory).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .profile import (
    load_profile,
    lifecycle_sections,
    mandatory_sections,
    verified_builtins,
    host_variables as get_host_vars,
)

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


@dataclass
class Diagnostic:
    code: str
    severity: str      # error, warning, info
    message: str
    line: int | None = None
    column: int | None = None
    section: str | None = None
    suggestion: str | None = None

    def __str__(self) -> str:
        parts = [f"{self.code}: {self.message}"]
        if self.line is not None:
            loc = f"line {self.line}"
            if self.column is not None:
                loc += f":{self.column}"
            parts[0] = f"{loc}: {parts[0]}"
        if self.section:
            parts.append(f"  Section: {self.section}")
        if self.suggestion:
            parts.append(f"  Suggestion: {self.suggestion}")
        return "\n".join(parts)


@dataclass
class LintResult:
    path: str
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "error"]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not any(d.severity == "error" for d in self.diagnostics)

    def sorted(self) -> list[Diagnostic]:
        return sorted(self.diagnostics, key=lambda d: (SEVERITY_ORDER.get(d.severity, 9), d.line or 0))


def lint_file(path: str | Path) -> LintResult:
    """Run all lint checks against a .eel file."""
    src = Path(path).read_text(encoding="utf-8", errors="replace")
    result = LintResult(path=str(path))

    _check_desc(src, result)
    _check_lifecycle_sections(src, result)
    _check_duplicate_sections(src, result)
    _check_unknown_sections(src, result)
    _check_leading_whitespace_markers(src, result)
    _check_parameter_placement(src, result)
    _check_c_braces(src, result)
    _check_cpp_syntax(src, result)
    _check_triple_equals(src, result)
    _check_scientific_notation(src, result)
    _check_hex_in_realtime(src, result)
    _check_division_guards(src, result)
    _check_log_guards(src, result)
    _check_recursion(src, result)
    _check_function_placement(src, result)
    _check_nested_functions(src, result)
    _check_stereo_state(src, result)

    # Apply explicit suppressions: `// rjdsp-eel: ignore EEL401` on a line
    # suppresses that code for that line. This is for provably-safe patterns
    # (e.g. RBJ biquad denominators) that a heuristic cannot prove; it is
    # never a license to disable safety checks wholesale.
    suppressed = _parse_suppressions(src)
    if suppressed:
        kept: list[Diagnostic] = []
        for d in result.diagnostics:
            if d.line in suppressed and d.code in suppressed[d.line]:
                continue
            kept.append(d)
        result.diagnostics = kept

    # Variable-scoped suppression: `// rjdsp-eel: ignore-divisor a0t, a0b`
    # documents that divisions by those variables are provably nonzero
    # (e.g. RBJ biquad denominators >= 2 for any valid coefficient range).
    ignored_divisors = _parse_ignored_divisors(src)
    if ignored_divisors:
        kept: list[Diagnostic] = []
        for d in result.diagnostics:
            if d.code == "EEL401":
                vm = re.search(r"Division by variable '([a-zA-Z_]\w*)'", d.message)
                if vm and vm.group(1) in ignored_divisors:
                    continue
            kept.append(d)
        result.diagnostics = kept

    return result


def _parse_suppressions(src: str) -> dict[int, set[str]]:
    """Map line number -> set of diagnostic codes suppressed on that line.

    Format:  `// rjdsp-eel: ignore EEL401`  (one or more codes, comma/space separated)
    The comment must appear on the same line as the code it suppresses.
    """
    out: dict[int, set[str]] = {}
    all_lines = src.split("\n")
    for i, line in enumerate(all_lines, 1):
        m = re.search(r"rjdsp-eel:\s*ignore\s+([A-Z0-9, ]+)", line)
        if not m:
            continue
        codes = {c.strip() for c in re.split(r"[,\s]+", m.group(1)) if c.strip()}
        if not codes:
            continue
        # Suppress on this line (same-line form) ...
        out.setdefault(i, set()).update(codes)
        # ... and on the next non-comment, non-blank line (comment-above form,
        # robust to multi-line comment blocks).
        j = i + 1
        while j <= len(all_lines):
            nxt = all_lines[j - 1].strip()
            if nxt and not nxt.startswith("//"):
                out.setdefault(j, set()).update(codes)
                break
            j += 1
    return out


def _parse_ignored_divisors(src: str) -> set[str]:
    """Variable names documented as never-zero denominators.

    Format:  `// rjdsp-eel: ignore-divisor NAME[, NAME ...]`
    Use ONLY for denominators whose nonzero value is provable from the
    algorithm (e.g. RBJ cookbook biquad denominators). Attach a comment
    explaining the proof at the declaration site.
    """
    out: set[str] = set()
    for line in src.split("\n"):
        m = re.search(r"rjdsp-eel:\s*ignore-divisor\s+([a-zA-Z0-9_, ]+)", line)
        if m:
            for name in re.split(r"[,\s]+", m.group(1)):
                if name.strip():
                    out.add(name.strip())
    return out


def _add(result: LintResult, code: str, severity: str, message: str, line: int | None = None,
         section: str | None = None, suggestion: str | None = None) -> None:
    result.diagnostics.append(Diagnostic(code=code, severity=severity, message=message,
                                          line=line, section=section, suggestion=suggestion))


# --------------------------------------------------------- checks ----

def _check_desc(src: str, result: LintResult) -> None:
    """desc: must be the first non-comment, non-empty line."""
    has_desc = False
    desc_line = 0
    for i, line in enumerate(src.split("\n"), 1):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("//"):
            continue  # Comment lines before desc: are OK (Airwindows convention)
        if stripped.startswith("desc:"):
            has_desc = True
            desc_line = i
            break
        else:
            # First non-comment, non-empty line is not desc:
            _add(result, "EEL101", "error",
                 f"First non-comment line is not desc: — found '{stripped[:40]}'",
                 line=i, suggestion="Add 'desc: Your Effect Name' as the first non-comment line.")
            return
    if not has_desc:
        _add(result, "EEL101", "error",
             "desc: line missing — add 'desc: Your Effect Name' as the first non-comment line",
             line=1, suggestion="desc: must be present for the LiveProg parser to recognize the script.")


def _check_lifecycle_sections(src: str, result: LintResult) -> None:
    """Verify mandatory sections exist and order is correct."""
    section_order = lifecycle_sections()
    mandatory = mandatory_sections()

    # Find all section markers with positions
    found: list[tuple[str, int, int]] = []  # (name, line, col)
    for i, line in enumerate(src.split("\n"), 1):
        stripped = line.strip()
        for name in section_order:
            if stripped == name or stripped.startswith(name + " ") or stripped.startswith(name + "\t"):
                found.append((name, i, len(line) - len(line.lstrip()) + 1))
                break

    found_names = [f[0] for f in found]

    # Check mandatory sections.
    for name in mandatory:
        if name not in found_names:
            _add(result, "EEL101", "error",
                 f"Missing mandatory section: {name}",
                 suggestion=f"Add a {name} section to the script.")

    # Check order.
    expected_order = [s for s in section_order if s in found_names]
    if found_names != expected_order:            _add(result, "EEL106", "error",
                     f"Section order violation: found {found_names}, expected {expected_order}",
                     suggestion="Sections must be in order: @init @slider @block @sample")


def _check_duplicate_sections(src: str, result: LintResult) -> None:
    """Detect duplicate lifecycle section markers (EEL105)."""
    section_order = lifecycle_sections()
    seen: dict[str, int] = {}
    for i, line in enumerate(src.split("\n"), 1):
        stripped = line.strip()
        for name in section_order:
            if stripped == name or stripped.startswith(name + " ") or stripped.startswith(name + "\t"):
                if name in seen:
                    _add(result, "EEL105", "error",
                         f"Duplicate section marker: {name} (first at line {seen[name]})",
                         line=i, suggestion=f"Remove duplicate {name} — only one per script is valid.")
                else:
                    seen[name] = i
                break


def _check_unknown_sections(src: str, result: LintResult) -> None:
    """Detect @-prefixed markers that aren't in the known lifecycle set (EEL106)."""
    section_order = lifecycle_sections()
    known_set = {s.lstrip("@") for s in section_order}
    # Match any @word at start of line (possibly with whitespace before it)
    for i, line in enumerate(src.split("\n"), 1):
        stripped = line.strip()
        m = re.match(r"^@(\w+)", stripped)
        if m:
            name = m.group(1)
            if name not in known_set and name != "serialize":
                _add(result, "EEL106", "error",
                     f"Unknown lifecycle section: @{name} — not supported by the native engine",
                     line=i,
                     suggestion="Only @init and @sample are recognized by the native splitter (liveprogWrapper.c). @slider/@block are NOT supported in this engine version (VERIFIED_NATIVE).")


def _check_leading_whitespace_markers(src: str, result: LintResult) -> None:
    """Informational note on lifecycle markers with leading whitespace (EEL107).

    VERIFIED_NATIVE (Gate 3, proof case p08): the liveprogWrapper.c splitter
    finds markers via raw strstr("@init")/strstr("@sample"), so leading
    whitespace is ACCEPTED and the section is still recognized. This is kept
    as an info-level STYLE note only, never an error.
    """
    section_order = lifecycle_sections()
    for i, line in enumerate(src.split("\n"), 1):
        if line.startswith(" ") or line.startswith("\t"):
            stripped = line.strip()
            for name in section_order:
                if stripped == name or stripped.startswith(name + " ") or stripped.startswith(name + "\t"):
                    _add(result, "EEL107", "info",
                         f"Lifecycle marker {name} has leading whitespace — accepted natively, but style-recommend column 0",
                         line=i,
                         suggestion=f"Keep '{name}' at column 0 for canonical formatting (native accepts indented markers).")


def _check_parameter_placement(src: str, result: LintResult) -> None:
    """Slider/parameter declarations must be before @init."""
    slider_pattern = re.compile(r"^(slider\d+|\w+)\s*:")
    init_match = re.search(r"^@init(?:[ \t]|$)", src, re.MULTILINE)
    if init_match is None:
        return
    init_pos = init_match.start()

    for i, line in enumerate(src.split("\n"), 1):
        if slider_pattern.match(line.strip()):
            line_pos = src.find(line)
            if line_pos > init_pos:
                _add(result, "EEL103", "error",
                     "Parameter declaration found after @init section marker",
                     line=i, suggestion="Move all slider/parameter declarations before @init.")


def _check_c_braces(src: str, result: LintResult) -> None:
    """Detect C-style { } blocks (common AI mistake)."""
    lines = src.split("\n")
    in_sample = False
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped == "@sample":
            in_sample = True
        elif stripped.startswith("@"):
            in_sample = False
        if in_sample and (re.match(r"^\s*\{", line) or re.search(r"\{", stripped)):
            _add(result, "EEL301", "error",
                 f"C-style brace '{{' detected — use ( ) for EEL statement blocks: {stripped[:60]}",
                 line=i, suggestion="Replace { ... } with ( ... ) for statement grouping.")


def _check_cpp_syntax(src: str, result: LintResult) -> None:
    """Detect C++/JS-specific syntax: ++, --, while() etc."""
    lines = src.split("\n")
    in_section = ""
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        # Track current lifecycle section
        if stripped in ("@init", "@slider", "@block", "@sample"):
            in_section = stripped
            continue
        elif stripped.startswith("@") and any(stripped.startswith(m) for m in ("@init", "@slider", "@block", "@sample")):
            continue  # Section line with trailing content
        # Skip comments and drop trailing comments so `--` / `while` inside
        # an inline comment are not mistaken for code.
        code_only = stripped.split("//")[0]
        if stripped.startswith("//"):
            continue
        if re.search(r"(?<![^a-zA-Z_])(\+\+|--)\s*(?:;|$)", code_only) or re.search(r"(\+\+|--)\s*(?=[^a-zA-Z_\d]|$)", code_only):
            _add(result, "EEL302", "error",
                 f"Increment/decrement operator not available in EEL2: {code_only}",
                 line=i, suggestion="Use 'x += 1' or 'x -= 1' instead.")
        if re.search(r"(?<!\w)while\s*\(", code_only):
            # VERIFIED_NATIVE: while() compiles in the pinned NSEEL (probe case
            # while_stmt). Kept as a realtime-safety STYLE warning only, never
            # a syntax error.
            in_realtime = in_section in ("@sample",)
            _add(result, "EEL302", "warning" if in_realtime else "info",
                 "while() loop — bounded loops preferred for realtime determinism (natively valid)",
                 line=i, suggestion="Consider loop(count, ...) for deterministic iteration.")


def _check_triple_equals(src: str, result: LintResult) -> None:
    """No-op: === and !== are VALID EEL2 exact-comparison operators.

    VERIFIED_NATIVE (Gate 3, proof cases p11/p12): the pinned NSEEL compiler
    accepts === and !== (exact comparison). The old "JS-only" classification
    was a falsehood. Kept as a stub so EEL304 is never emitted.
    """
    return


def _check_hex_in_realtime(src: str, result: LintResult) -> None:
    """Warn about hex literals (0xABCD) in realtime sections (EEL306)."""
    lines = src.split("\n")
    in_section = ""
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped in ("@init", "@slider", "@block", "@sample"):
            in_section = stripped
            continue
        if stripped.startswith("//"):
            continue
        # Check for hex literals in realtime code
        if in_section in ("@sample", "@block"):
            if re.search(r"(?<!\w)0x[0-9a-fA-F]+", stripped):
                _add(result, "EEL306", "error",
                     f"Hex literal in realtime section ({in_section}): {stripped[:60]}",
                     line=i, suggestion="Pre-compute hex constants in @init and store in variables for @sample use.")


def _check_scientific_notation(src: str, result: LintResult) -> None:
    """Info-level note on scientific notation in executable code (EEL303).

    VERIFIED_NATIVE (Gate 3, proof case p15): the pinned NSEEL compiler
    accepts scientific literals (1e-3, 2.0E4) in executable code. Kept as an
    info-level style note only; it is NOT an error.
    """
    sections = lifecycle_sections()
    in_code = False
    for i, line in enumerate(src.split("\n"), 1):
        stripped = line.lstrip()
        if any(stripped == s or stripped.startswith(s) for s in sections):
            in_code = stripped in sections or any(stripped.startswith(s) for s in sections)
            continue
        if in_code and not stripped.startswith("//"):
            code_only = stripped.split("//")[0]
            if re.search(r"(?<!\w)([\d.]+e[+-]?\d+)", code_only, re.IGNORECASE):
                _add(result, "EEL303", "info",
                     f"Scientific notation in executable code (natively valid): {stripped}",
                     line=i,
                     suggestion="NSEEL accepts 1e-3 natively; explicit decimals are a style preference only.")


def _check_division_guards(src: str, result: LintResult) -> None:
    """Detect division by a potentially-zero variable in @sample.

    Recognizes these safety patterns:
      1. Same-line guards: `x != 0`, `x == 0` check, or ternary `x ? (...)`.
      2. Block guards: division inside an `abs(x) > tiny ? ( ... )` block where
         the divisor was assigned from the guarded variable.
      3. Clamped constant denominators: divisor assigned `d = K - var` where
         `var` is clamped (`var > C ? var = C`) with C <= K, so d >= K - C > 0.
    """
    lines = src.split("\n")
    in_sample = False
    # Variables guarded by an abs(x) > tiny ? ( block within the last
    # GUARD_WINDOW lines. Pruned as we advance past the block.
    guarded_by_abs: dict[str, int] = {}  # var -> line of the abs-guard
    # Variables provably nonzero for the whole section because they were
    # derived from a clamped value (d = K - var, var clamped to <= C <= K).
    # These are recomputed every sample, so they are NOT time-pruned.
    section_guards: set[str] = set()
    clamped: dict[str, tuple[str, float]] = {}  # var -> (clamp_var, clamp_max)
    # Variables compared against a threshold on a recent line, e.g.
    # `gEnv < 1e-6 ? (...)` — divisions of them shortly after are guarded.
    threshold_guarded: dict[str, int] = {}  # var -> line of threshold compare
    # Provable lower bounds: var -> value such that var >= value (or var > 0).
    # Populated from exp(), pow(2, x), K + floor(), etc. so denominators
    # like driveLin = exp(...), csc = pow(2, 3 + floor(...)) are recognized
    # as never-zero.
    lower_bound: dict[str, float] = {}
    GUARD_WINDOW = 30

    def _prune(now: int) -> None:
        for k in [k for k, gline in guarded_by_abs.items() if now - gline > GUARD_WINDOW]:
            del guarded_by_abs[k]
        for k in [k for k, gline in threshold_guarded.items() if now - gline > GUARD_WINDOW]:
            del threshold_guarded[k]

    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped == "@sample":
            in_sample = True
            guarded_by_abs.clear()
            clamped.clear()
            section_guards.clear()
            threshold_guarded.clear()
            # lower_bound intentionally NOT cleared: exp()/pow(2,x) values
            # computed once in @init/@slider remain nonzero in @sample.
            continue
        elif any(stripped.startswith(m) for m in ("@init", "@slider", "@block")):
            in_sample = False
            continue
        if stripped.startswith("//"):
            continue
        # Drop trailing comments so `// rjdsp-eel: ignore ...` text on the
        # same line is never parsed as code (e.g. `/ rjdsp` as a division).
        stripped = stripped.split("//")[0]
        if not stripped.strip():
            continue

        # --- Bound-proving assignment rules run in EVERY section, so that
        # exp()/pow(2,x)/K+floor() values computed in @init/@slider are known
        # when we reach the @sample divisions. -----------------------------
        eb = re.match(r"([a-zA-Z_]\w*)\s*=\s*exp\s*\(", stripped)
        if eb:
            lower_bound[eb.group(1)] = 1e-300  # > 0 for realistic finite args
        pb = re.match(r"([a-zA-Z_]\w*)\s*=\s*pow\s*\(\s*2\s*,", stripped)
        if pb:
            lower_bound[pb.group(1)] = 1e-300
        fb = re.match(r"([a-zA-Z_]\w*)\s*=\s*([0-9.]+)\s*\+\s*floor\s*\(", stripped)
        if fb:
            k = float(fb.group(2))
            lower_bound[fb.group(1)] = k
            if k > 0:
                section_guards.add(fb.group(1))

        if not in_sample:
            continue

        _prune(i)

        # Pattern: var < threshold ? ( ... ) — var is guarded against zero
        # in the taken branch (denominator only used when var >= threshold).
        tm = re.match(r"([a-zA-Z_]\w*)\s*<\s*[0-9.eE+-]+\s*\?", stripped)
        if tm and "(" in stripped:
            threshold_guarded[tm.group(1)] = i

        # Pattern: abs(x) > tiny ? (  -- x becomes a guarded source.
        gm = re.match(r"abs\s*\(\s*([a-zA-Z_]\w*)\s*\)\s*>\s*[0-9.eE+-]+", stripped)
        if gm and "?" in stripped:
            guarded_by_abs[gm.group(1)] = i

        # Pattern: clamp  `var > C ? var = C;`
        cm = re.match(r"([a-zA-Z_]\w*)\s*>\s*([0-9.]+)\s*\?\s*\1\s*=\s*([0-9.]+)", stripped)
        if cm and abs(float(cm.group(2)) - float(cm.group(3))) < 1e-12:
            clamped[cm.group(1)] = (cm.group(1), float(cm.group(2)))

        # Assignment carrying a guard/clamp:  d = K - var | d = var * K | d = K * var
        am = re.match(r"([a-zA-Z_]\w*)\s*=\s*([0-9.]+)\s*-\s*([a-zA-Z_]\w*)", stripped)
        if am:
            target, const, srcvar = am.group(1), float(am.group(2)), am.group(3)
            if srcvar in guarded_by_abs:
                guarded_by_abs[target] = guarded_by_abs[srcvar]
            if srcvar in clamped and clamped[srcvar][1] <= const:
                guarded_by_abs[target] = i  # d = K - var >= K - C > 0
                section_guards.add(target)   # stays valid for whole section
            continue
        am = re.match(r"([a-zA-Z_]\w*)\s*=\s*([a-zA-Z_]\w*)\s*\*\s*([0-9.]+)", stripped)
        if am and am.group(2) in guarded_by_abs:
            guarded_by_abs[am.group(1)] = guarded_by_abs[am.group(2)]
            if am.group(2) in section_guards:
                section_guards.add(am.group(1))
            if am.group(2) in lower_bound and float(am.group(3)) > 0:
                lower_bound[am.group(1)] = lower_bound[am.group(2)] * float(am.group(3))
            continue

        # Look for division by a variable that could be zero
        m = re.search(r"/\s*([a-zA-Z_]\w*)", stripped)
        if m:
            divisor = m.group(1)
            if divisor in ("srate", "samplesblock"):
                continue  # Builtins, never zero
            # Same-line guards
            guarded = False
            if re.search(rf"{re.escape(divisor)}\s*!=\s*0", stripped):
                guarded = True
            if re.search(rf"{re.escape(divisor)}\s*==\s*0", stripped):
                guarded = True  # Checking before division
            if "?" in stripped:
                before_q = stripped.split("?")[0]
                if divisor in before_q:
                    guarded = True  # Ternary guard
            # Block guard: divisor assigned from abs-guarded source
            if divisor in guarded_by_abs or divisor in section_guards:
                guarded = True
            # Threshold guard: divisor compared against a threshold nearby
            # (e.g. `gEnv < 1e-6 ? (...)` with the division in the else branch)
            if divisor in threshold_guarded:
                guarded = True
            # Provable bound: divisor derived from exp/pow/K+floor never zero
            if divisor in lower_bound and lower_bound[divisor] > 0:
                guarded = True
            if not guarded:
                _add(result, "EEL401", "error",
                     f"Division by variable '{divisor}' without zero guard in @sample: {stripped[:60]}",
                     line=i, suggestion=f"Guard with: {divisor} != 0 ? (x / {divisor}) : 0")


def _check_log_guards(src: str, result: LintResult) -> None:
    """Warn if log() is called without an obvious > 0 guard."""
    in_sample = False
    recent_threshold: dict[str, int] = {}  # var -> line of `var < t` comparison
    for i, line in enumerate(src.split("\n"), 1):
        stripped = line.strip()
        if stripped == "@sample":
            in_sample = True
            recent_threshold.clear()
        elif stripped.startswith("@") and stripped != "@sample":
            in_sample = False
        if not in_sample or stripped.startswith("//"):
            continue
        # Track threshold comparisons: var < t ? (...)
        tm = re.match(r"([a-zA-Z_]\w*)\s*<\s*[0-9.eE+-]+\s*\?", stripped)
        if tm and "(" in stripped:
            recent_threshold[tm.group(1)] = i
        if "log(" in stripped:
            # log argument(s): first parenthesized token, e.g. log(freqNow)
            args = re.findall(r"log\s*\(\s*([a-zA-Z_]\w*)", stripped)
            guarded = any(
                "> 0" in stripped or "max(" in stripped or "> min_val" in stripped
                or " > 0.0" in stripped
                or any(a in recent_threshold for a in args)
                for a in args
            )
            if not guarded:
                _add(result, "EEL402", "error",
                     f"log() call without visible positive-value guard: {stripped}",
                     line=i, suggestion="Guard with: x > 0 ? log(x) : -100")


def _function_bodies(src: str) -> dict[str, str]:
    """Extract function bodies using balanced-parenthesis matching.

    EEL function syntax: function name(params) ( body );
    We skip the parameter-list parens, then match the body parens.
    """
    bodies: dict[str, str] = {}
    pos = 0
    while True:
        m = re.search(r"^[ \t]*function\s+(\w+)\s*\(", src[pos:], re.MULTILINE)
        if not m:
            break
        fname = m.group(1)
        # Position after the parameter-list opening '('
        param_open = pos + m.end() - 1
        # Find the matching ')' for the parameter list
        p_depth = 1
        p = param_open + 1
        while p < len(src) and p_depth > 0:
            if src[p] == '(':
                p_depth += 1
            elif src[p] == ')':
                p_depth -= 1
                if p_depth == 0:
                    break
            p += 1
        if p_depth != 0:
            pos += m.end()
            continue  # unbalanced param list
        # Now find the body '(' after the param ')'
        after_params = src[p + 1:]
        body_open_match = re.search(r'\(', after_params)
        if not body_open_match:
            pos += m.end()
            continue
        body_open = p + 1 + body_open_match.start()
        # Balanced paren scan for body
        b_depth = 1
        b = body_open + 1
        while b < len(src) and b_depth > 0:
            if src[b] == '(':
                b_depth += 1
            elif src[b] == ')':
                b_depth -= 1
                if b_depth == 0:
                    body = src[body_open + 1:b]
                    bodies[fname] = body
                    pos = b + 1
                    break
            b += 1
        else:
            pos += m.end()  # Unbalanced — skip
    return bodies


def _check_recursion(src: str, result: LintResult) -> None:
    """Detect direct recursive function calls — dangerous in realtime DSP (EEL403)."""
    bodies = _function_bodies(src)
    for fname, body in bodies.items():
        # Remove comments from body to avoid false matches in // foo()
        body_clean = re.sub(r'//[^\n]*', '', body)
        if re.search(rf"\b{re.escape(fname)}\s*\(", body_clean):
            # Find line number of the self-call
            for i, line in enumerate(src.split("\n"), 1):
                if fname in line and line.strip().startswith("//"):
                    continue
                if re.search(rf"\b{re.escape(fname)}\s*\(", line):
                    _add(result, "EEL403", "error",
                         f"Direct recursion detected: function '{fname}' calls itself",
                         line=i,
                         suggestion="Recursion is unsafe in realtime DSP. Use iterative patterns or bounded loop().")
                    break


def _check_nested_functions(src: str, result: LintResult) -> None:
    """Detect function definitions nested inside another function (EEL108)."""
    bodies = _function_bodies(src)
    for outer_name, body in bodies.items():
        inner_funcs = re.findall(r"function\s+(\w+)\s*\(", body)
        for inner_name in inner_funcs:
            for i, line in enumerate(src.split("\n"), 1):
                if re.search(rf"function\s+{re.escape(inner_name)}\s*\(", line) and line.strip() in body:
                    _add(result, "EEL108", "error",
                         f"Nested function '{inner_name}' inside '{outer_name}' — EEL2 does not support functions inside functions",
                         line=i,
                         suggestion=f"Move '{inner_name}' to the top level inside @init.")


def _check_function_placement(src: str, result: LintResult) -> None:
    """Warn about functions defined before first lifecycle marker (regression EEL001)."""
    first_section = -1
    for name in lifecycle_sections():
        m = re.search(r"^" + re.escape(name) + r"(?:[ \t].*)?$", src, re.MULTILINE)
        if m and (first_section == -1 or m.start() < first_section):
            first_section = m.start()

    if first_section == -1:
        return

    prelude = src[:first_section]
    func_defs = re.findall(r"function\s+(\w+)\s*\([^)]*\)", prelude)
    for fname in func_defs:
        for i, line in enumerate(src.split("\n"), 1):
            if re.search(rf"function\s+{re.escape(fname)}\s*\(", line):
                line_offset = src.find(line)
                if line_offset >= 0 and line_offset < first_section:
                    _add(result, "EEL104", "error",
                         f"Function '{fname}' defined before any lifecycle marker",
                         line=i,
                         section="prelude",
                         suggestion=f"Move function {fname}() inside @init for guaranteed visibility from @sample.")
                break


def _check_stereo_state(src: str, result: LintResult) -> None:
    """Detect likely shared L/R state variables (common porting error)."""
    in_sample = False
    sample_lines: list[str] = []
    for line in src.split("\n"):
        stripped = line.strip()
        if stripped == "@sample":
            in_sample = True
            continue
        elif stripped.startswith("@"):
            in_sample = False
        if in_sample:
            sample_lines.append(stripped)

    sample_text = "\n".join(sample_lines)
    single_vars = set(re.findall(r"spl0\s*[*/+]?=\s*(\w+)", sample_text))
    right_vars = set(re.findall(r"spl1\s*[*/+]?=\s*(\w+)", sample_text))
    shared = single_vars & right_vars
    shared.discard("spl0"); shared.discard("spl1")
    # Not flagging here as it's too aggressive for many legitimate algorithms
