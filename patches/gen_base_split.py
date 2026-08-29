"""
Split the base repo's JamesDspWrapper.cpp uncommitted diff into two patches:
  p1: native wrapper lifetime guards (all hunks except the StateProbe one)
  p2: the test-only sampling-state probe hunk
"""
import os
import re
import subprocess
import sys

REPO = r"C:/Users/soloa/Documents/RootlessJamesDSP-Dev/RootlessJamesDSP"
OUT = os.path.dirname(os.path.abspath(__file__)) + os.sep

PATH = "app/src/main/cpp/libjamesdsp-wrapper/JamesDspWrapper.cpp"


def git_diff(path):
    r = subprocess.run(
        ["git", "-C", REPO, "diff", "--", path],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if r.returncode != 0:
        sys.exit(f"git diff failed: {r.stderr}")
    return r.stdout


def parse_hunks(diff):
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


def write_patch(name, path, hunks):
    lines = [f"--- a/{path}", f"+++ b/{path}"]
    for old_start, old_count, hlines in hunks:
        lines.append(hlines[0])
        lines.extend(hlines[1:])
    with open(OUT + name, "w", newline="") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {name}: {len(hunks)} hunks")


def main():
    hunks = parse_hunks(git_diff(PATH))
    print("hunk index -> first content line:")
    for i, h in enumerate(hunks):
        first = next((l for l in h[2] if l and l[0] in "+- "), "")
        print(f"  [{i}] {h[0]} {first[:60]}")
    probe = None
    rest = []
    for h in hunks:
        if any("JamesDspStateProbe_getSamplingState" in l for l in h[2]):
            probe = h
        else:
            rest.append(h)
    if probe is None:
        sys.exit("probe hunk not found")
    if rest:
        write_patch("base-p1-wrapper-lifetime.patch", PATH, rest)
    write_patch("base-p2-state-probe.patch", PATH, [probe])


if __name__ == "__main__":
    main()