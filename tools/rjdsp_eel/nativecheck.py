"""Native NSEEL validator bridge for `rjdsp-eel check`.

This is the AUTHORITATIVE compiler gate. It shells out to the host-faithful
native validator (`native/build/eel_check.exe` on Windows), which links the
real NSEEL compiler + bison grammar from the pinned JamesDSPManager engine:

    repository : https://github.com/ThePBone/JamesDSPManager
    branch     : extensions
    commit     : 1b9f89dbd4b332a07724beb41d58bc2ffcb05395
    sources    : Main/libjamesdsp/jni/jamesdsp/jdsp/Effects/eel2/
                 nseel-compiler.c, nseel-ram.c, y.tab.c,
                 liveprogWrapper.c (splitter + load semantics)

If the native binary is unavailable, `check` must fail with a clear
validator-unavailable message. It MUST NOT silently fall back to the
heuristic linter and present that as an authoritative pass.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# Pinned engine provenance (Gate 2)
ENGINE_REPO = "https://github.com/ThePBone/JamesDSPManager"
ENGINE_BRANCH = "extensions"
ENGINE_SHA = "1b9f89dbd4b332a07724beb41d58bc2ffcb05395"
APP_REPO = "https://github.com/timschneeb/RootlessJamesDSP"
APP_SHA = "60d25ae"

# Error code -> checkErrorCode() strings (exact port of liveprogWrapper.c)
ERROR_CODES = {
    0: "@init section not found",
    -1: "Syntax error at @init section",
    -2: "@sample section not found",
    -3: "Syntax error at @sample section",
    -4: "Syntax error at @slider section",
    -5: "Syntax error at @block section",
}


COMPILE_SECTION = {-1: "init", -3: "sample", -4: "slider", -5: "block"}


@dataclass
class NativeCheckResult:
    ok: bool
    return_code: int
    error: str
    nseel_error: str | None
    sections: dict = field(default_factory=dict)
    # mapped source-line diagnostics
    diagnostics: list[str] = field(default_factory=list)
    validator: str = ""

    @property
    def section_of_failure(self) -> str:
        section = COMPILE_SECTION.get(self.return_code)
        return f"@{section}" if section else "?"


def find_validator() -> Path | None:
    """Locate the native validator binary.

    Order: $RJDSP_EEL_NATIVE_BIN, <repo-root>/native/build/eel_check.exe,
    eel_check.exe on PATH.
    """
    env = __import__("os").environ.get("RJDSP_EEL_NATIVE_BIN")
    if env:
        p = Path(env)
        if p.is_file():
            return p
    # repo root is tools/rjdsp_eel/../../
    repo_root = Path(__file__).resolve().parent.parent.parent
    cand = repo_root / "native" / "build" / ("eel_check.exe" if __import__("os").name == "nt" else "eel_check")
    if cand.is_file():
        return cand
    on_path = shutil.which("eel_check")
    if on_path:
        return Path(on_path)
    return None


def validator_available() -> bool:
    return find_validator() is not None


def _count_newlines_before(text: str, offset: int) -> int:
    """1-based line number for a byte offset (matches NSEEL's 1-based lines)."""
    return text.count("\n", 0, offset) + 1


def run_native(path: str | Path) -> NativeCheckResult:
    """Run the native validator on one .eel file and map errors to source lines."""
    exe = find_validator()
    if exe is None:
        raise FileNotFoundError(
            "native EEL validator not found. Build it first:\n"
            "  native\\build_msvc.bat   (Windows / MSVC)\n"
            "or set RJDSP_EEL_NATIVE_BIN to the eel_check binary."
        )
    proc = subprocess.run(
        [str(exe), str(path)],
        capture_output=True, text=True, timeout=60,
    )
    stdout = proc.stdout.strip()
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return NativeCheckResult(
            ok=False, return_code=-99,
            error=f"validator produced non-JSON output (exit {proc.returncode}): {stdout[:200]}",
            nseel_error=None, sections={}, validator=str(exe),
        )

    source = Path(path).read_text(encoding="utf-8", errors="replace")
    diags: list[str] = []

    # Map NSEEL section-relative line numbers back to the original file.
    # The splitter feeds the compiler text starting right after the marker
    # so the NSEEL line number counts lines from that point.
    if not data.get("ok") and data.get("nseel_error"):
        err = data["nseel_error"]
        # NSEEL format: "<line>: <message>" or "<line>: ... <!> <pos> ..."
        m = __import__("re").match(r"(\d+):", err)
        if m:
            nseel_line = int(m.group(1))
            rc = data.get("return_code", -1)
            section = COMPILE_SECTION.get(rc, "")
            marker = f"@{section}"
            sect = data.get("sections", {}).get(section, {})
            char_start = sect.get("char_start", -1)
            if char_start >= 0:
                # section body starts immediately after the marker text.
                skip = len(marker)
                body_offset = char_start + skip
                orig_line = _count_newlines_before(source, body_offset) + (nseel_line - 1)
                diags.append(
                    f"{path}:{orig_line}\n"
                    f"error RJDSP-EEL-1{native_code_for_rc(rc)}\n"
                    f"target: rootless\n"
                    f"section: {marker}\n"
                    f"engine: {ENGINE_SHA}\n"
                    f"NSEEL:\n{err}\n"
                    f"Suggested fix: correct the syntax in the {marker} section "
                    f"to valid EEL2 (see docs/CORE_EEL2.md)."
                )

    return NativeCheckResult(
        ok=bool(data.get("ok")),
        return_code=int(data.get("return_code", -99)),
        error=data.get("error", "unknown"),
        nseel_error=data.get("nseel_error"),
        sections=data.get("sections", {}),
        diagnostics=diags,
        validator=str(exe),
    )


def native_code_for_rc(rc: int) -> str:
    """Map return code to a stable diagnostic sub-code (RJDSP-EEL-1xx)."""
    return {
        0: "00",   # missing @init
        -1: "01",  # syntax error in @init
        -2: "02",  # missing @sample
        -3: "03",  # syntax error in @sample
        -4: "04",  # syntax error in @slider
        -5: "05",  # syntax error in @block
    }.get(rc, "99")


def check_and_print_native(path: str | Path, verbose: bool = True) -> int:
    """Run the native gate and print the mandated diagnostic format.

    Returns 0 on native PASS, 1 on native FAIL or validator-unavailable.
    """
    try:
        result = run_native(path)
    except FileNotFoundError as e:
        print(f"[UNAVAILABLE] {path}")
        print(str(e))
        return 1

    if result.ok:
        print(f"[PASS] {result.path if hasattr(result, 'path') else path} "
              f"(native NSEEL {ENGINE_SHA})")
        return 0

    print(f"[FAIL] {path} (native NSEEL {ENGINE_SHA})")
    print(f"  return_code={result.return_code}  {result.error}")
    if result.nseel_error:
        print(f"  NSEEL: {result.nseel_error}")
    for d in result.diagnostics:
        print(f"\n{d}")
    return 1
