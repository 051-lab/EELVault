"""RJDSP LiveProg EEL2 profile loader — reads the machine-readable spec.

All validation decisions flow from the canonical profile, not from
hard-coded assumptions. This is the single source of truth for what
the target engines actually support.
"""

from __future__ import annotations

import json
from pathlib import Path

_PROFILE_CACHE: dict | None = None


def _find_profile() -> Path:
    """Locate the profile from the project root."""
    for candidate in (
        Path("spec/rjdsp-liveprog-profile.json"),
        Path(__file__).resolve().parent.parent.parent / "spec/rjdsp-liveprog-profile.json",
    ):
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Cannot locate spec/rjdsp-liveprog-profile.json")


def load_profile() -> dict:
    """Load the machine-readable RJDSP LiveProg profile (cached)."""
    global _PROFILE_CACHE
    if _PROFILE_CACHE is None:
        path = _find_profile()
        _PROFILE_CACHE = json.loads(path.read_text(encoding="utf-8"))
    return _PROFILE_CACHE


def profile_version() -> str:
    return load_profile()["profile_version"]


def target_profiles() -> list[str]:
    return list(load_profile()["targets"].keys())


def lifecycle_sections() -> list[str]:
    return load_profile()["sections"]["lifecycle_markers"]


def mandatory_sections() -> list[str]:
    return load_profile()["sections"]["mandatory"]


def verified_builtins() -> dict:
    return load_profile()["builtins"]["verified"]


def diagnostic_codes() -> dict:
    return load_profile()["diagnostics"]["error_codes"]


def known_restrictions() -> dict:
    return load_profile()["known_restrictions"]


def host_variables() -> dict:
    return load_profile()["host_variables"]