from pathlib import Path

from rjdsp_eel.cli import cmd_test


VALID = """desc: Gain
@init
gain = 1;
@sample
spl0 *= gain;
spl1 *= gain;
"""


def test_policy_tag_overrides_stale_expected_tag(tmp_path: Path) -> None:
    fixture = tmp_path / "policy.eel"
    fixture.write_text(
        "// expected: FAIL\n// policy: PASS\n" + VALID,
        encoding="utf-8",
    )
    assert cmd_test([str(tmp_path)]) == 0


def test_untagged_native_probe_is_skipped(tmp_path: Path, capsys) -> None:
    fixture = tmp_path / "probe.eel"
    fixture.write_text("// native: PASS\n" + VALID, encoding="utf-8")
    assert cmd_test([str(tmp_path)]) == 0
    assert "1 skipped" in capsys.readouterr().out


def test_untagged_fixture_does_not_call_lint_file(tmp_path: Path, monkeypatch) -> None:
    fixture = tmp_path / "probe.eel"
    fixture.write_text("// native: PASS\n" + VALID, encoding="utf-8")

    def fail_if_called(_path):
        raise AssertionError("lint_file must not run for untagged fixtures")

    monkeypatch.setattr("rjdsp_eel.cli.lint_file", fail_if_called, raising=False)
    assert cmd_test([str(tmp_path)]) == 0
