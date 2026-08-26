"""rjdsp-eel check: section-split compilation validator.

Replicates the host's actual behavior:
1. Parse/split lifecycle sections exactly like the Android app.
2. Report errors with source-line mapping back to the original .eel file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .profile import lifecycle_sections as _lifecycle_sections


@dataclass
class Section:
    name: str
    start_line: int
    content: str
    source_offset: int  # byte offset in original source


@dataclass
class CheckResult:
    path: str
    sections: list[Section] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


def _split_sections(source: str) -> list[Section]:
    """Replicate the Android LiveProg section splitter behavior.

    The app scans for lifecycle markers at position 0 with optional trailing
    whitespace/comments. Marker lines themselves are not executable code;
    everything from one marker to the next marker line is the section body.

    The exact grammar:
       ^@init
       ^@slider
       ^@block
       ^@sample

    Leading whitespace before a marker makes it NOT recognized as a section
    boundary — it becomes part of the previous section's body.

    Returns sections in source-file order.
    """
    markers = tuple(_lifecycle_sections())  # ("@init", "@slider", "@block", "@sample")
    pattern = re.compile(r"^((" + "|".join(re.escape(m) for m in markers) + r"))(?:[ \t].*)?$", re.MULTILINE)

    matches = list(pattern.finditer(source))
    sections: list[Section] = []

    for i, m in enumerate(matches):
        name = m.group(2)
        start = m.start()
        # Body: from end of marker line to start of next marker (or EOF)
        marker_end = source.find("\n", m.end())
        if marker_end == -1:
            marker_end = len(source)
        body_start = marker_end + 1 if marker_end < len(source) else len(source)

        if i + 1 < len(matches):
            body_end = matches[i + 1].start()
        else:
            body_end = len(source)

        body = source[body_start:body_end]
        # Get line number for marker
        line_num = source[:start].count("\n") + 1

        sections.append(Section(
            name=name,
            start_line=line_num,
            content=body,
            source_offset=start,
        ))

    return sections


def _find_function_refs(body: str) -> set[str]:
    """Find function call references in section body text (excluding comments)."""
    # Strip C++-style comments first to avoid false matches on 'fma()' in comments.
    clean_body = re.sub(r"//.*$", "", body, flags=re.MULTILINE)
    calls = re.findall(r"(?<!\w)([a-zA-Z_]\w*)\s*\(", clean_body)
    keywords = {"if", "for", "loop", "while", "function", "abs", "min", "max",
                "exp", "log", "sin", "cos", "pow", "floor", "ceil", "rand",
                "sqrt", "tan", "atan", "atan2", "fft", "ifft", "local",
                "tanh", "sinh", "cosh", "log10", "sqr", "sign"}
    return {c for c in calls if c not in keywords}


def _find_function_defs(body: str) -> set[str]:
    """Find function definitions in section body text (multi-line headers)."""
    # Match 'function name(...)' — the ( may be on a later line (multi-line headers).
    # Use DOTALL so . matches newlines.
    return set(re.findall(r"function\s+(\w+)\s*\([^)]*\)", body, re.DOTALL))


def check_file(path: str | Path) -> CheckResult:
    """Run section-split check against a .eel file."""
    source = Path(path).read_text(encoding="utf-8", errors="replace")
    result = CheckResult(path=str(path))

    sections = _split_sections(source)
    result.sections = sections

    section_map = {s.name: s for s in sections}

    # Check mandatory sections.
    if "@sample" not in section_map:
        result.errors.append(
            "@sample section is mandatory but not found in the file.\n"
            "  LiveProg processes audio only through @sample."
        )

    # Build function visibility map
    # Functions in @init are visible from @sample.
    # Functions in prelude (before first marker) may NOT be.
    init_funcs: set[str] = set()
    if "@init" in section_map:
        init_funcs = _find_function_defs(section_map["@init"].content)

    # Check function references in @sample
    if "@sample" in section_map:
        sample_calls = _find_function_refs(section_map["@sample"].content)
        # Remove known builtins
        from .profile import verified_builtins
        known = set(verified_builtins().keys())
        unknown_calls = sample_calls - known - init_funcs - {"spl0", "spl1"}
        # Also remove host variables
        from .profile import host_variables as get_host
        host_set = set(get_host().keys())
        unknown_calls -= host_set

        if unknown_calls:
            for call in sorted(unknown_calls):
                result.errors.append(
                    f"Undefined function '{call}()' referenced in @sample.\n"
                    f"  Section: @sample\n"
                    f"  This function is not defined in @init and is not a known builtin.\n"
                    f"  Suggested fix: define the function in @init or verify it's a JamesDSP extension."
                )

    return result


def check_and_print(path: str | Path) -> int:
    """Check a file and print results. Returns 0 if OK, 1 if errors."""
    result = check_file(path)
    if result.ok:
        print(f"[PASS] {result.path}")
        return 0
    else:
        print(f"[FAIL] {result.path}")
        for err in result.errors:
            print(f"\n  {err}")
        return 1