"""rjdsp-eel CLI — 051-lab RJDSP LiveProg EEL2 Validator

Commands:
    lint <file>       Static diagnostics against the portable profile
    check <file>      Section-split validation (replicates host behavior)
    inspect <file>    Display metadata, sections, functions, host usage
    test <dir>        Run conformance fixture tests
    test-runtime      Run Phase 4 DSP safety matrix on all processors
    storm-check       Detect apply-storm patterns in RJDSP logs
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    if not argv:
        return _usage()

    cmd = argv[0]
    args = argv[1:]

    if cmd == "lint":
        return cmd_lint(args)
    elif cmd == "check":
        return cmd_check(args)
    elif cmd == "inspect":
        return cmd_inspect(args)
    elif cmd == "test":
        return cmd_test(args)
    elif cmd == "test-runtime":
        return cmd_test_runtime(args)
    elif cmd == "test-native":
        return cmd_test_native(args)
    elif cmd == "test-runtime-native":
        return cmd_test_runtime_native(args)
    elif cmd == "storm-check":
        return cmd_storm_check(args)
    elif cmd in ("--help", "-h", "help"):
        return _usage()
    else:
        print(f"rjdsp-eel: unknown command '{cmd}'")
        return _usage()


def _usage() -> int:
    print(__doc__)
    print("Usage: rjdsp-eel <command> [args]")
    print()
    print("Commands:")
    print("  lint <file>       Static profile-driven diagnostics")
    print("  check <file>      Section-split validation")
    print("  inspect <file>    Metadata and structure inspection")
    print("  test <dir>        Run conformance fixture tests (policy/linter)")
    print("  test-runtime      Run DSP safety matrix on all processors")
    print("  test-native <dir> Run conformance fixtures through the REAL NSEEL compiler")
    print("  test-runtime-native <file> Actual-EEL runtime matrix on a compiled script")
    print("  storm-check       Detect apply-storm patterns in RJDSP logs")
    return 1


def cmd_lint(args: list[str]) -> int:
    if not args:
        print("rjdsp-eel lint: missing file argument")
        return 1

    path = args[0]
    from .linter import lint_file, SEVERITY_ORDER

    result = lint_file(path)
    if not result.diagnostics:
        print(f"[PASS] {path}")
        return 0

    for d in result.sorted():
        prefix = {"error": "ERROR", "warning": "WARN", "info": "INFO"}.get(d.severity, "?")
        print(f"  {prefix} {d}")

    if not result.ok:
        print(f"\n[FAIL] {path} — {len(result.errors)} error(s)")
        return 1
    else:
        print(f"\n[PASS] {path} — {len(result.warnings)} warning(s), 0 errors")
        return 0


def cmd_check(args: list[str]) -> int:
    """Native compiler gate: run the real NSEEL/LiveProg validation path.

    This is the authoritative gate (V4 requirement). If the native
    validator is not built, check FAILS with validator-unavailable — it
    never silently falls back to the heuristic linter.
    """
    if not args:
        print("rjdsp-eel check: missing file argument")
        return 1

    path = args[0]
    from .nativecheck import check_and_print_native, validator_available
    if not validator_available():
        print("rjdsp-eel check: native NSEEL validator unavailable.")
        print("  Build it with:  native\\build_msvc.bat   (Windows/MSVC)")
        print("  or set RJDSP_EEL_NATIVE_BIN to the eel_check binary.")
        print("  NOTE: heuristic lint results are NOT an authoritative pass.")
        return 1
    return check_and_print_native(path)


def cmd_inspect(args: list[str]) -> int:
    if not args:
        print("rjdsp-eel inspect: missing file argument")
        return 1

    path = args[0]
    source = Path(path).read_text(encoding="utf-8", errors="replace")

    # desc
    first_line = source.strip().split("\n")[0] if source.strip() else ""
    print(f"desc:       {first_line}")

    # tags
    import re
    tags = re.search(r"//tags:\s*(.+)", source)
    if tags:
        print(f"tags:       {tags.group(1)}")

    # Parameters
    slider_pat = re.compile(r"^(slider\d+|[\w]+)\s*:\s*(-?[\d.]+)\s*<\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*>(.*)", re.MULTILINE)
    sliders = slider_pat.findall(source)
    print(f"parameters: {len(sliders)}")
    for s in sliders:
        name, default, smin, smax, step, label = s
        label = label.strip()
        opts = re.search(r"\{([^}]+)\}", label)
        if opts:
            label_clean = label[:label.index("{")].strip()
            print(f"  {name}: {default} [{smin},{smax}] step={step} {label_clean}")
            print(f"         options: {opts.group(1)}")
        else:
            print(f"  {name}: {default} [{smin},{smax}] step={step} {label}")

    # Sections
    from .checker import _split_sections
    sections = _split_sections(source)
    print(f"sections:   {len(sections)}")
    for s in sections:
        lines = s.content.strip().count("\n") + 1 if s.content.strip() else 0
        # Count function defs (multi-line header aware)
        funcs = re.findall(r"function\s+(\w+)\s*\([^)]*\)", s.content, re.DOTALL)
        print(f"  {s.name} (line {s.start_line}): {lines} lines, {len(funcs)} functions")
        for f in funcs:
            print(f"    function {f}()")

    # Host variables used
    host_vars = {"srate", "samplesblock", "spl0", "spl1"}
    used = set()
    for var in host_vars:
        if re.search(rf"\b{var}\b", source):
            used.add(var)
    print(f"host vars:  {', '.join(sorted(used)) if used else 'none'}")

    return 0


def cmd_test(args: list[str]) -> int:
    if not args:
        print("rjdsp-eel test: missing directory argument")
        return 1

    from pathlib import Path
    import re
    from .linter import lint_file

    root = Path(args[0])
    if not root.is_dir():
        print(f"rjdsp-eel test: '{root}' is not a directory")
        return 1

    eel_files = sorted(root.rglob("*.eel"))
    if not eel_files:
        print(f"rjdsp-eel test: no .eel files found in '{root}'")
        return 1

    passed = 0
    failed = 0
    for f in eel_files:
        src = f.read_text(encoding="utf-8", errors="replace")
        # Parse expected result from header comment
        expected = "unknown"
        m = re.search(r"//\s*expected:\s*(PASS|FAIL)", src)
        if m:
            expected = m.group(1)
        expected_error = ""
        m = re.search(r"//\s*expected_error:\s*(\S+)", src)
        if m:
            expected_error = m.group(1)

        result = lint_file(f)
        actual = "PASS" if result.ok else "FAIL"

        if expected == "unknown":
            # No expected declaration — treat as PASS=success, FAIL=failure
            if result.ok:
                passed += 1
            else:
                failed += 1
                rel = f.relative_to(root)
                print(f"  [FAIL] {rel}: {len(result.errors)} error(s) (no expected: tag)")
                for d in result.sorted():
                    if d.severity == "error":
                        print(f"    {d.code}: {d.message} (line {d.line})")
        elif expected == actual:
            passed += 1
        else:
            # Mismatch: expected PASS but got FAIL, or expected FAIL but got PASS
            failed += 1
            rel = f.relative_to(root)
            if expected == "FAIL" and actual == "PASS":
                print(f"  [FAIL] {rel}: expected FAIL but got PASS (false negative missing)")
                if expected_error:
                    print(f"    expected error: {expected_error}")
            else:
                print(f"  [FAIL] {rel}: expected PASS but got FAIL")
                for d in result.sorted():
                    if d.severity == "error":
                        print(f"    {d.code}: {d.message} (line {d.line})")

    print(f"\n{'='*40}")
    print(f"Results: {passed} passed, {failed} failed, {passed + failed} total")
    return 0 if failed == 0 else 1


def cmd_test_runtime(args: list[str]) -> int:
    """Run the Phase 4 DSP safety matrix on all processors."""
    import argparse
    p = argparse.ArgumentParser(prog="rjdsp-eel test-runtime",
                                 description="Run DSP safety matrix on all processors")
    p.add_argument("--sr", type=int, nargs="+", default=None,
                   help="sample rates to test (default: 44100 48000 96000)")
    p.add_argument("--processor", type=str, nargs="+", default=None,
                   help="specific processors to test (default: all)")
    p.add_argument("--report", type=str, default=None,
                   help="write Markdown report to this path")
    p.add_argument("--quiet", action="store_true",
                   help="suppress detail, show summary only")
    opts = p.parse_args(args)

    from .runtime import run_all_processors, run_processor, format_table, format_summary, _make_processors
    from .signals import TEST_SAMPLE_RATES

    rates = opts.sr if opts.sr else TEST_SAMPLE_RATES

    # Select processors
    all_procs = _make_processors()
    if opts.processor:
        selected = {}
        for name in opts.processor:
            if name in all_procs:
                selected[name] = all_procs[name]
            else:
                print(f"Unknown processor: {name}")
                print(f"Available: {', '.join(sorted(all_procs))}")
                return 1
        procs_to_run = selected
    else:
        procs_to_run = all_procs

    print(f"Running Phase 4 runtime matrix: {len(procs_to_run)} processor(s) x {len(rates)} sample rates x 12 signal types")
    print()

    results = []
    for name, cls in procs_to_run.items():
        sys.stdout.write(f"  {name:16s} ... ")
        sys.stdout.flush()
        pr = run_processor(name, cls, rates=rates)
        results.append(pr)
        status = "PASS" if pr.all_passed else f"FAIL ({pr.total_checks - pr.passed_checks} checks)"
        print(status)

    print()
    print(format_summary(results))

    if opts.report:
        Path(opts.report).write_text(format_table(results), encoding="utf-8")
        print(f"\nMarkdown report written to {opts.report}")
    elif not opts.quiet:
        print()
        print(format_table(results))

    return 0 if all(r.all_passed for r in results) else 1


def cmd_test_native(args: list[str]) -> int:
    """Run conformance fixtures through the REAL NSEEL compiler (Gate 3).

    Each fixture may declare:
      // native: PASS|FAIL      (expected real-compiler result)
      // policy: PASS|FAIL      (expected portable-policy/linter result)
    If `native:` is absent the fixture is counted as native-untested.
    Returns 0 if all declared native expectations match, else 1.
    """
    if not args:
        print("rjdsp-eel test-native: missing directory argument")
        return 1
    from pathlib import Path
    import re
    from .nativecheck import run_native, find_validator, ENGINE_SHA

    if find_validator() is None:
        print("rjdsp-eel test-native: native validator unavailable (build native\\build_msvc.bat)")
        return 1

    root = Path(args[0])
    if not root.is_dir():
        print(f"rjdsp-eel test-native: '{root}' is not a directory")
        return 1

    eel_files = sorted(root.rglob("*.eel"))
    if not eel_files:
        print(f"rjdsp-eel test-native: no .eel files found in '{root}'")
        return 1

    passed = failed = untested = 0
    mismatches: list[str] = []
    for f in eel_files:
        src = f.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"//\s*native:\s*(PASS|FAIL)", src)
        if not m:
            untested += 1
            continue
        expected = m.group(1)
        try:
            result = run_native(f)
        except FileNotFoundError:
            print(f"  [UNAVAILABLE] {f}")
            return 1
        actual = "PASS" if result.ok else "FAIL"
        rel = f.relative_to(root)
        if actual == expected:
            passed += 1
            print(f"  [ok] {rel}: native {actual} (rc={result.return_code})")
        else:
            failed += 1
            mismatches.append(str(rel))
            print(f"  [FAIL] {rel}: expected native {expected} but got {actual} "
                  f"(rc={result.return_code}, {result.error})")
            if result.nseel_error:
                print(f"         NSEEL: {result.nseel_error[:90]}")

    print(f"\nnative conformance (engine {ENGINE_SHA[:12]}): "
          f"{passed} passed, {failed} failed, {untested} without native: tag")
    if mismatches:
        print("mismatched:", ", ".join(mismatches))
    return 1 if failed else 0


def cmd_test_runtime_native(args: list[str]) -> int:
    """Run the actual-EEL runtime matrix (Gate 4): feed the signal matrix
    through REAL compiled .eel scripts and report a pass/fail table."""
    if not args:
        print("rjdsp-eel test-runtime-native: missing .eel file argument")
        return 1
    from pathlib import Path
    from .native_runtime import run_native_matrix, identity_script
    from .nativecheck import find_validator

    if find_validator() is None:
        print("rjdsp-eel test-runtime-native: native validator unavailable")
        return 1

    paths = [Path(a) for a in args]
    ok = True
    for p in paths:
        if not p.is_file():
            print(f"  [SKIP] {p}: not a file")
            continue
        res = run_native_matrix(p)
        s = res["summary"]
        status = "PASS" if s["all_passed"] else "FAIL"
        if not s["all_passed"]:
            ok = False
        print(f"  [{status}] {p}: {s['passed_checks']}/{s['total_checks']} checks")
        for f in s["failures"]:
            print(f"       {f}")
    return 0 if ok else 1


def cmd_storm_check(args: list[str]) -> int:
    """Detect apply-storm patterns in RJDSP logcat or breadcrumb logs."""
    import argparse
    p = argparse.ArgumentParser(prog="rjdsp-eel storm-check",
                                 description="Detect apply-storm patterns in RJDSP logs")
    p.add_argument("--file", type=str, default=None,
                   help="read log from this file (e.g. crash breadcrumb)")
    p.add_argument("--device", action="store_true",
                   help="pull live logcat from connected device")
    p.add_argument("--serial", type=str, default=None,
                   help="target device serial for --device")
    p.add_argument("--threshold", type=float, default=2.0,
                   help="storm detection window in seconds (default: 2.0)")
    p.add_argument("--report", type=str, default=None,
                   help="write Markdown report to this path")
    opts = p.parse_args(args)

    from .storm import parse_events, analyze, format_report, check_device

    if opts.file:
        text = Path(opts.file).read_text(encoding="utf-8", errors="replace")
        events = parse_events(text)
        report = analyze(events, storm_threshold_s=opts.threshold,
                        source=opts.file)
    elif opts.device:
        report = check_device(serial=opts.serial)
        if report is None:
            print("Failed to connect to device.")
            return 1
    else:
        print("rjdsp-eel storm-check: specify --file <path> or --device")
        return 1

    output = format_report(report)

    if opts.report:
        Path(opts.report).write_text(output, encoding="utf-8")
        print(f"Report written to {opts.report}")
    else:
        print(output)

    return 1 if report.is_storm else 0


if __name__ == "__main__":
    sys.exit(main())