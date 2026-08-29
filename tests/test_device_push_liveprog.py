from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch


ANALYSIS = Path(__file__).resolve().parents[1] / "tools" / "analysis"
sys.path.insert(0, str(ANALYSIS))

import device  # noqa: E402


def test_push_liveprog_verifies_remote_hash() -> None:
    """Catch a successful-looking ADB push whose remote bytes do not match."""
    with tempfile.TemporaryDirectory() as td:
        source = Path(td) / "01-test.eel"
        source.write_text("desc: test\n@sample\nspl0=spl0; spl1=spl1;\n", encoding="utf-8")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()

        def fake_adb(*args: str, **kwargs):
            if args[:2] == ("shell", "mkdir"):
                return 0, "", ""
            if args[0] == "push":
                return 0, "1 file pushed", ""
            if args[:2] == ("shell", "sha256sum"):
                return 0, f"{digest}  {args[2]}\n", ""
            raise AssertionError(args)

        with patch.object(device, "adb", side_effect=fake_adb):
            result = device.push_liveprog_files([source], "v4a")

        assert result["ok"] is True
        assert result["files"] == [
            {
                "local": str(source),
                "remote": "/storage/emulated/0/Android/data/me.timschneeberger.rootlessjamesdsp.v4a/files/Liveprog/01-test.eel",
                "sha256": digest,
                "verified": True,
            }
        ]
