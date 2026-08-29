#!/usr/bin/env python3
"""Build a validated RJDSP Airwindows chain bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ZIP_TIME = (1980, 1, 1, 0, 0, 0)


def _number(value: int | float) -> str:
    return str(value).lower()


def apply_defaults(source: str, parameters: dict[str, int | float]) -> str:
    """Replace each declared control default and its first init assignment."""
    rendered = source
    for name, value in parameters.items():
        escaped = re.escape(name)
        declaration = re.compile(rf"(?m)^(\s*{escaped}:)[^<\r\n]+(<)")
        assignment = re.compile(rf"(?m)^(\s*{escaped}\s*=\s*)[^;\r\n]+(;)")
        rendered, decl_count = declaration.subn(rf"\g<1>{_number(value)}\g<2>", rendered, count=1)
        rendered, init_count = assignment.subn(rf"\g<1>{_number(value)}\g<2>", rendered, count=1)
        if decl_count != 1 or init_count != 1:
            raise ValueError(f"parameter {name!r} must have one declaration and init assignment")
    return rendered


def _validate(path: Path) -> None:
    for command in ("lint", "check"):
        proc = subprocess.run(
            [sys.executable, "-m", "tools.rjdsp_eel.cli", command, str(path)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        if proc.returncode:
            raise RuntimeError(f"{command} failed for {path.name}\n{proc.stdout}{proc.stderr}")


def _zip_write(archive: zipfile.ZipFile, name: str, payload: bytes) -> None:
    info = zipfile.ZipInfo(name, ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    archive.writestr(info, payload)


def build(manifest_path: Path, output: Path, validate: bool = True) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != "eelvault-airwindows-chain/1":
        raise ValueError("unsupported chain manifest schema")

    files: list[tuple[str, bytes]] = []
    with tempfile.TemporaryDirectory() as td:
        temp = Path(td)
        for stage in sorted(manifest["stages"], key=lambda item: item["slot"]):
            source_path = Path(stage["source"])
            if not source_path.is_absolute():
                source_path = ROOT / source_path
            rendered = apply_defaults(
                source_path.read_text(encoding="utf-8"), stage["parameters"]
            ).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n").encode("utf-8")
            name = stage["output"]
            if validate:
                candidate = temp / name
                candidate.write_bytes(rendered)
                _validate(candidate)
            files.append((name, rendered))

    mapping = "\n".join(
        f"- Slot {stage['slot']}: `{stage['output']}`" for stage in sorted(manifest["stages"], key=lambda item: item["slot"])
    )
    install = (
        "# Airwindows Listening Box installation\n\n"
        "Target: RootlessJamesDSP-ViPER4Android 2.5.1-94 on SM-S928U.\n\n"
        "1. Verify the files with `SHA256SUMS`.\n"
        "2. Force-stop the normal RJDSP variant so it cannot claim the same AudioEffect UUID:\n"
        "   `adb shell am force-stop me.timschneeberger.rootlessjamesdsp`\n"
        "3. Copy the numbered EEL files to a user-visible folder such as "
        "`Download/EELVault-Airwindows/`. Do not copy them directly into the app's Liveprog directory.\n"
        "4. Open each RootlessViPER4Android LiveProg card, tap `Liveprog script`, then `Import` "
        "and select the matching EEL file:\n\n"
        f"{mapping}\n\n"
        "5. Enable one slot at a time, confirm audio, then enable the next slot. "
        "If the app restarts or AudioRecord throws, disable slots 2 through 4 and use the documented single-slot fallback.\n"
    ).encode()
    files.append(("INSTALL.md", install))
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode()
    sums = "".join(
        f"{hashlib.sha256(payload).hexdigest()}  {name}\n"
        for name, payload in [*files, ("manifest.json", manifest_bytes)]
    ).encode()
    files.append(("SHA256SUMS", sums))
    files.append(("manifest.json", manifest_bytes))

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w") as archive:
        for name, payload in files:
            _zip_write(archive, name, payload)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "dsp" / "airwindows-listening-box" / "chain.json")
    parser.add_argument("--preset", default="conservative", choices=["conservative"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--skip-validation", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        build(args.manifest, args.out, validate=not args.skip_validation)
    except (OSError, ValueError, KeyError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
