from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from tools.build_airwindows_chain import apply_defaults
from tools.rjdsp_eel.native_runtime import _render


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools" / "build_airwindows_chain.py"
AUDITOR = ROOT / "tools" / "audit_airwindows_chain.py"
CHAIN_MANIFEST = ROOT / "dsp" / "airwindows-listening-box" / "chain.json"
S10_CHAIN_MANIFEST = ROOT / "dsp" / "airwindows-listening-box" / "chain-s10.json"
FROZEN_RELEASE = ROOT / "releases" / "v1.1.0"
CANONICAL_SCRIPTS = [
    ROOT / "dsp" / "channelx" / "channelx.eel",
    ROOT / "dsp" / "totape9" / "totape9.eel",
    ROOT / "dsp" / "srsly3" / "srsly3.eel",
    ROOT / "dsp" / "x2buss" / "x2buss.eel",
]


def test_linux_native_build_contract_matches_msvc_sources() -> None:
    script = ROOT / "native" / "build_gcc.sh"
    assert script.is_file()
    index_entry = subprocess.run(
        ["git", "ls-files", "--stage", "--", "native/build_gcc.sh"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert index_entry.startswith("100755 ")
    source = script.read_text(encoding="utf-8")
    assert "JAMESDSP_REFERENCE_IMPL" in source
    assert "-lm" in source and "-lpthread" in source

    msvc = (ROOT / "native" / "build_msvc.bat").read_text(encoding="utf-8")
    msvc_matches = [
        path.replace("%EEL%\\", "").replace("%SRC%\\", "").replace("\\", "/")
        for path in re.findall(r'"%(?:EEL|SRC)%\\([^"\\]+(?:\\[^"\\]+)*)"', msvc)
    ]
    assert len(msvc_matches) == len(set(msvc_matches))
    msvc_paths = set(msvc_matches)
    gcc_matches = [
        path.replace("$EEL/", "").replace("$SRC/", "")
        for path in re.findall(r'"(?:\$EEL|\$SRC)/([^"$]+)"', source)
    ]
    assert len(gcc_matches) == len(set(gcc_matches))
    assert msvc_paths == set(gcc_matches)


def test_builder_patches_only_defaults_and_packages_verified_files() -> None:
    """Catch missing init patches or accidental edits to DSP statements."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        source = work / "source.eel"
        source.write_text(
            "desc: Fixture\n"
            "gain:0.5<0,1,0.001>Gain\n"
            "@init\n"
            "gain = 0.5;\n"
            "state = 7;\n"
            "@sample\n"
            "spl0 *= gain; spl1 *= gain;\n",
            encoding="utf-8",
        )
        manifest = work / "chain.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema": "eelvault-airwindows-chain/1",
                    "version": "test",
                    "preset": "conservative",
                    "stages": [
                        {
                            "id": "fixture",
                            "slot": 1,
                            "source": str(source),
                            "output": "01-Fixture.eel",
                            "parameters": {"gain": 0.25},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        output = work / "bundle.zip"

        proc = subprocess.run(
            [sys.executable, str(BUILDER), "--manifest", str(manifest), "--out", str(output), "--skip-validation"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

        assert proc.returncode == 0, proc.stdout + proc.stderr
        with zipfile.ZipFile(output) as archive:
            names = archive.namelist()
            assert names == ["01-Fixture.eel", "INSTALL.md", "SHA256SUMS", "manifest.json"]
            raw = archive.read("01-Fixture.eel")
            assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
            rendered = raw.decode()
            assert "gain:0.25<0,1,0.001>Gain" in rendered
            assert "gain = 0.25;" in rendered
            assert "state = 7;" in rendered
            assert "spl0 *= gain; spl1 *= gain;" in rendered
            sums = archive.read("SHA256SUMS").decode()
            assert "01-Fixture.eel" in sums
            assert "INSTALL.md" in sums
            assert "manifest.json" in sums


def test_repository_manifest_builds_the_locked_four_stage_order() -> None:
    """Catch missing stages, wrong slot order, or a preset wired to stock values."""
    with tempfile.TemporaryDirectory() as td:
        output = Path(td) / "bundle.zip"
        proc = subprocess.run(
            [sys.executable, str(BUILDER), "--manifest", str(CHAIN_MANIFEST), "--out", str(output), "--skip-validation"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

        assert proc.returncode == 0, proc.stdout + proc.stderr
        with zipfile.ZipFile(output) as archive:
            eel_names = [name for name in archive.namelist() if name.endswith(".eel")]
            assert eel_names == [
                "01-ChannelX-Conservative.eel",
                "02-ToTape9-Conservative.eel",
                "03-Srsly3-Conservative.eel",
                "04-X2Buss-Conservative.eel",
            ]
            channelx = archive.read(eel_names[0]).decode()
            totape9 = archive.read(eel_names[1]).decode()
            srsly3 = archive.read(eel_names[2]).decode()
            x2buss = archive.read(eel_names[3]).decode()
            assert json.loads(archive.read("manifest.json"))["version"] == "1.1.0"
            assert "consoleType:2<" in channelx and "drive:25<" in channelx
            assert "flutter:0.05<" in totape9 and "headBump:0.18<" in totape9
            assert "space:0.56<" in srsly3 and "wet:0.25<" in srsly3
            assert "thresh:1.0<" in x2buss and "fader:0.5<" in x2buss


def test_s10_bundle_compiles_and_matches_the_conservative_chain() -> None:
    """Catch missing low-power stages, packaging mistakes, or audible DSP drift."""
    signal = [
        (
            0.25 * math.sin(2.0 * math.pi * 1000.0 * i / 48000),
            0.125 * math.sin(2.0 * math.pi * 317.0 * i / 48000),
        )
        for i in range(1024)
    ]
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        output = work / "s10.zip"
        proc = subprocess.run(
            [sys.executable, str(BUILDER), "--manifest", str(S10_CHAIN_MANIFEST), "--out", str(output)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr

        manifest = json.loads(S10_CHAIN_MANIFEST.read_text(encoding="utf-8"))
        with zipfile.ZipFile(output) as archive:
            names = [name for name in archive.namelist() if name.endswith(".eel")]
            assert names == [stage["output"] for stage in manifest["stages"]]
            for stage in manifest["stages"]:
                optimized = work / stage["output"]
                optimized.write_bytes(archive.read(stage["output"]))
                canonical = work / f"canonical-{stage['id']}.eel"
                canonical.write_text(
                    apply_defaults(
                        (ROOT / stage["canonical"]).read_text(encoding="utf-8"),
                        stage["parameters"],
                    ),
                    encoding="utf-8",
                )
                expected = _render(canonical, 48000, signal)
                actual = _render(optimized, 48000, signal)
                assert expected.compile_ok, expected.error
                assert actual.compile_ok, actual.error
                residual = [
                    a - b
                    for expected_channel, actual_channel in (
                        (expected.left, actual.left),
                        (expected.right, actual.right),
                    )
                    for a, b in zip(actual_channel, expected_channel)
                ]
                rms = math.sqrt(sum(value * value for value in residual) / len(residual))
                assert rms <= 1e-7, f"{stage['id']} RMS residual: {rms}"


def test_x2buss_s10_caches_dynamics_basis_terms() -> None:
    """Catch repeated per-channel Bezier math in the X2Buss hot path."""
    source = (ROOT / "dsp" / "x2buss" / "low-power" / "s10.eel").read_text(encoding="utf-8")

    assert source.count("invX = 1.0 - X;") == 2
    assert source.count("bezCThresh > 0.0 ?") == 1


def test_frozen_v1_1_0_release_matches_the_builder() -> None:
    """Verify the frozen release predates only the no-op LiveProg slider hook."""
    with tempfile.TemporaryDirectory() as td:
        output = Path(td) / "bundle.zip"
        proc = subprocess.run(
            [sys.executable, str(BUILDER), "--manifest", str(CHAIN_MANIFEST), "--out", str(output)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        with zipfile.ZipFile(output) as archive:
            expected = {name: archive.read(name) for name in archive.namelist()}
        actual = {path.name: path.read_bytes() for path in FROZEN_RELEASE.iterdir() if path.is_file()}
        assert actual.keys() == expected.keys()
        hook = (
            b"@slider\r\n"
            b"// Accept LiveProg host control writes. The existing sample code applies the values.\r\n"
            b"0;\r\n\r\n"
        )
        for name, payload in expected.items():
            if name.endswith(".eel"):
                assert payload.count(hook) == 1
                assert actual[name] == payload.replace(hook, b"", 1)
            elif name != "SHA256SUMS":
                assert actual[name] == payload
        checksums = dict(reversed(line.split("  ", 1)) for line in actual["SHA256SUMS"].decode().splitlines())
        assert checksums == {
            name: hashlib.sha256(payload).hexdigest()
            for name, payload in actual.items() if name != "SHA256SUMS"
        }


def test_canonical_chain_is_lint_and_native_compile_clean() -> None:
    """Catch unsafe source constructs and scripts the pinned NSEEL host rejects."""
    for script in CANONICAL_SCRIPTS:
        for command in ("lint", "check"):
            proc = subprocess.run(
                [sys.executable, "-m", "tools.rjdsp_eel.cli", command, str(script)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            assert proc.returncode == 0, proc.stdout + proc.stderr


def test_canonical_chain_uses_signed_32_bit_bitwise_literals() -> None:
    """Catch scripts that RJDSP silently omits from its LiveProg picker."""
    for script in CANONICAL_SCRIPTS:
        for line in script.read_text(encoding="utf-8").splitlines():
            if not re.search(r"(?:<<|>>|&=|\|=|~=)", line.split("//", 1)[0]):
                continue
            literals = [int(value) for value in re.findall(r"\b\d+\b", line.split("//", 1)[0])]
            assert all(value <= 2_147_483_647 for value in literals), f"{script}: {line.strip()}"


def test_srsly3_caches_control_rate_coefficient_setup() -> None:
    """Keep transcendental coefficient setup out of the per-sample hot path."""
    source = (ROOT / "dsp" / "srsly3" / "srsly3.eel").read_text(encoding="utf-8")
    assert "cachedRate = cachedCenter = cachedSpace = -1;" in source
    assert "srate != cachedRate || center != cachedCenter || space != cachedSpace" in source


def test_reference_audit_runs_pinned_cpp_against_native_eel() -> None:
    """Catch a reference gate that never executes either real processor."""
    with tempfile.TemporaryDirectory() as td:
        report = Path(td) / "report.json"
        proc = subprocess.run(
            [
                sys.executable,
                str(AUDITOR),
                "--processor",
                "srsly3",
                "--sample-rate",
                "48000",
                "--frames",
                "2048",
                "--report",
                str(report),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )

        assert proc.returncode == 0, proc.stdout + proc.stderr
        data = json.loads(report.read_text(encoding="utf-8"))
        assert data["processor"] == "srsly3"
        assert data["cpp_executed"] is True
        assert data["eel_executed"] is True
        assert data["correlation"] >= 0.999
        assert data["rms_residual_db"] < -60.0


def test_reference_audit_all_reports_every_stage() -> None:
    """Catch a release audit that silently omits one processor."""
    with tempfile.TemporaryDirectory() as td:
        report = Path(td) / "all.json"
        proc = subprocess.run(
            [sys.executable, str(AUDITOR), "--all", "--sample-rate", "48000", "--frames", "256", "--report", str(report)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        data = json.loads(report.read_text(encoding="utf-8"))
        assert [item["processor"] for item in data] == ["channelx", "totape9", "srsly3", "x2buss"]
