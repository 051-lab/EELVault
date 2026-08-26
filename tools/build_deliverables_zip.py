"""Build the rjdsp-eel2 deliverables ZIP.

Mirrors the scope of rjdsp-eel2-deliverables-v2.zip (57 curated files) and
adds this session's new artifacts: the expanded conformance fixtures, the
Phase 4 runtime + equivalence reports, the FINAL_REPORT, the full dsp/ corpus,
and the fixed linter/runtime/signals/equivalence tooling.

Output: C:/Users/soloa/Downloads/rjdsp-eel2-deliverables-v3.zip
"""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(r"C:/Users/soloa/Downloads/rjdsp-eel2-deliverables-v3.zip")

EXCLUDE_DIRS = {"__pycache__", ".git", "equivalence_refs", "demo"}
EXCLUDE_SUFFIXES = {".pyc", ".pcm", ".wav", ".png", ".html", ".zip", ".tar.gz", ".pdf", ".txt"}

# Top-level / curated files always included.
CURATED = [
    "AUDIT_V2.md",
    "conftest.py",
    "LICENSE",
    "README.md",
    "SECURITY.md",
    "pyproject.toml",
    ".gitignore",
]

# Directories walked recursively (files filtered by EXCLUDE above).
TREES = [
    ".github",
    "docs",
    "dsp",
    "examples",
    "reports",
    "spec",
    "templates",
    "tests",
    "tools",
]

# Individual tool files that exist outside the walked trees (none currently,
# but kept explicit for clarity).
EXTRA_FILES: list[str] = []


def collect() -> list[tuple[Path, str]]:
    """Return (abs_path, zip_arcname) pairs."""
    items: list[tuple[Path, str]] = []
    for rel in CURATED:
        p = ROOT / rel
        if p.exists() and p.is_file():
            items.append((p, rel))
    for tree in TREES:
        base = ROOT / tree
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for fn in sorted(filenames):
                if any(fn.endswith(s) for s in EXCLUDE_SUFFIXES):
                    continue
                abs_p = Path(dirpath) / fn
                arc = abs_p.relative_to(ROOT).as_posix()
                items.append((abs_p, arc))
    for rel in EXTRA_FILES:
        p = ROOT / rel
        if p.exists() and p.is_file():
            items.append((p, rel))
    return items


def main() -> None:
    items = collect()
    seen: set[str] = set()
    deduped = []
    for abs_p, arc in items:
        if arc in seen:
            continue
        seen.add(arc)
        deduped.append((abs_p, arc))

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for abs_p, arc in deduped:
            z.write(abs_p, arc)

    size = OUT.stat().st_size
    print(f"Wrote {OUT}")
    print(f"Files: {len(deduped)} | Size: {size:,} bytes")
    print()
    print("Top-level entries:")
    top = sorted({a.split('/')[0] for a in seen})
    for t in top:
        cnt = sum(1 for _, a in deduped if a.split('/')[0] == t)
        print(f"  {t:20s} {cnt} file(s)")


if __name__ == "__main__":
    main()
