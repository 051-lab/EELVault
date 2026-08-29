"""
Split the V4A repo's uncommitted diffs into per-commit patches.
Parses `git diff` hunks and renumbers offsets for staged-index application.
"""
import os
import re
import subprocess
import sys

REPO = r"C:/Users/soloa/Documents/RootlessJamesDSP-Dev/RootlessJamesDSP-ViPER4Android"
OUT = os.path.dirname(os.path.abspath(__file__)) + os.sep

HDR = "app/src/main/cpp/libjamesdsp/Main/libjamesdsp/jni/jamesdsp/jdsp/jdsp_header.h"
ENG = "app/src/main/java/me/timschneeberger/rootlessjamesdsp/interop/JamesDspLocalEngine.kt"


def git_diff(path):
    r = subprocess.run(
        ["git", "-C", REPO, "diff", "--", path],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if r.returncode != 0:
        sys.exit(f"git diff failed: {r.stderr}")
    return r.stdout


def parse_hunks(diff):
    """Return list of (old_start, old_count, lines) hunks (lines include @@ header)."""
    hunks = []
    cur = None
    for line in diff.splitlines():
        if line.startswith("@@"):
            m = re.match(r"@@ -(\d+),(\d+)", line)
            if m:
                if cur is not None:
                    hunks.append(cur)
                cur = [int(m.group(1)), int(m.group(2)), [line]]
                continue
        if cur is not None:
            cur[2].append(line)
    if cur is not None:
        hunks.append(cur)
    return hunks


def shift(hunks, deltas):
    return [[h[0] + d, h[1], h[2]] for h, d in zip(hunks, deltas)]


def write_patch(name, path, hunks):
    lines = [f"--- a/{path}", f"+++ b/{path}"]
    for old_start, old_count, hlines in hunks:
        # Renumber the @@ header to a 1-line context tail for cleanliness.
        lines.append(hlines[0])
        lines.extend(hlines[1:])
    with open(OUT + name, "w", newline="") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {name}: {len(hunks)} hunks")


def extract_hunk(hunks, needle):
    for h in hunks:
        if any(needle in l for l in h[2]):
            return h
    sys.exit(f"needle not found: {needle}")


def main():
    # ---- jdsp_header.h: hunk1 = speaker (air fields), hunks 2-3 = eq phase ----
    hunks = parse_hunks(git_diff(HDR))
    if len(hunks) != 3:
        sys.exit(f"expected 3 hunks in {HDR}, got {len(hunks)}")
    speaker, eqh1, eqh2 = hunks

    # ---- JamesDspLocalEngine.kt: phase-override hunk vs close/imports hunks ----
    ehunks = parse_hunks(git_diff(ENG))
    phase = extract_hunk(ehunks, "setEqPhaseMode")
    close = [h for h in ehunks if h is not phase]
    if len(phase) != 3 or not any("setEqPhaseMode" in l for l in phase[2]):
        sys.exit(f"phase hunk unexpected in {ENG}: {phase}")

    write_patch("v4a-commit-p1-speaker-hdr.patch", HDR, [speaker])
    # p1 applied first adds 2 lines before these hunks; linearPhase adds 1 more
    write_patch("v4a-commit-p2-eqhdr.patch", HDR, shift([eqh1, eqh2], [2, 3]))
    write_patch("v4a-commit-p3-localengine-phase.patch", ENG, [phase])
    # Both teardown hunks precede the phase hunk (line 228), so no shift
    write_patch("v4a-commit-p4-localengine-close.patch", ENG, [h for h in close])


if __name__ == "__main__":
    main()