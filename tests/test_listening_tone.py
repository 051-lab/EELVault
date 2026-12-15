"""Execute the listening processor in the real NSEEL engine."""

import math
import random
from pathlib import Path

import pytest

from tools.build_airwindows_chain import apply_defaults
from tools.rjdsp_eel.native_runtime import _render


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "dsp/listening-tone/listening-tone.eel"


def render(tmp_path, frames, sr=48000, **controls):
    candidate = tmp_path / "listening-tone.eel"
    candidate.write_text(apply_defaults(SCRIPT.read_text(encoding="utf-8"), controls), encoding="utf-8")
    result = _render(candidate, sr, frames)
    assert result.compile_ok, result.error
    assert len(result.left) == len(frames)
    assert len(result.right) == len(frames)
    assert all(math.isfinite(x) and abs(x) <= 1 for x in result.left + result.right)
    return result


@pytest.mark.parametrize("sr", [44100, 48000, 96000])
@pytest.mark.parametrize("mode", ["silence", "dc", "impulse", "sine", "noise", "fullscale"])
def test_native_safety_matrix(tmp_path, sr, mode):
    rng = random.Random(7)
    frames = []
    for i in range(sr // 4):
        value = {
            "silence": 0.0,
            "dc": 0.3,
            "impulse": float(i == 0),
            "sine": 0.5 * math.sin(2 * math.pi * 997 * i / sr),
            "noise": rng.uniform(-0.8, 0.8),
            "fullscale": 1.0 if i % 2 else -1.0,
        }[mode]
        frames.append((value, value))
    result = render(tmp_path, frames, sr, bassAmount=100, clarityAmount=100)
    assert result.left == result.right
    if mode == "silence":
        assert max(map(abs, result.left)) < 1e-15


@pytest.mark.parametrize("controls", [{"bypassFx": 1}, {"bassAmount": 0, "clarityAmount": 0}])
def test_bypass_and_neutral_are_trimmed_input(tmp_path, controls):
    frames = [(0.3 * math.sin(i * 0.1), 0.2 * math.cos(i * 0.13)) for i in range(4096)]
    result = render(tmp_path, frames, **controls)
    gain = 10 ** (-6 / 20)
    for pair, left, right in zip(frames, result.left, result.right):
        assert left == pytest.approx(pair[0] * gain, abs=5e-8)
        assert right == pytest.approx(pair[1] * gain, abs=5e-8)


def test_separate_channels_and_bad_input_recovery(tmp_path):
    frames = [(0.0, 0.0)] * 2048
    frames[0] = (0.5, 0.0)
    frames[10] = (float("nan"), float("inf"))
    frames[20] = (101.0, -101.0)
    result = render(tmp_path, frames)
    assert max(map(abs, result.right)) < 1e-15
    assert max(map(abs, result.left[-128:])) < 0.01


def test_bass_character_changes_tone_and_match_preserves_level(tmp_path):
    sr = 48000
    frames = [(0.15 * math.sin(2 * math.pi * 70 * i / sr)
               + 0.1 * math.sin(2 * math.pi * 7000 * i / sr),) * 2
              for i in range(sr * 3)]
    soft = render(tmp_path, frames, bassAmount=100, bassCharacter=-100, clarityAmount=100)
    tight = render(tmp_path, frames, bassAmount=100, bassCharacter=100, clarityAmount=100)
    assert max(abs(a - b) for a, b in zip(soft.left, tight.left)) > 0.005
    dry_rms = math.sqrt(sum(x[0] ** 2 for x in frames[-sr:]) / sr) * 10 ** (-6 / 20)
    for output in (soft.left, tight.left):
        wet_rms = math.sqrt(sum(x * x for x in output[-sr:]) / sr)
        assert abs(20 * math.log10(wet_rms / dry_rms)) < 0.15


def test_max_controls_leave_default_headroom(tmp_path):
    rng = random.Random(23)
    frames = [(rng.uniform(-1, 1), rng.uniform(-1, 1)) for _ in range(24000)]
    result = render(tmp_path, frames, bassAmount=100, clarityAmount=100)
    assert max(map(abs, result.left + result.right)) < 0.99


@pytest.mark.parametrize("sr", [44100, 48000, 96000])
def test_live_control_changes_settle_to_trimmed_bypass(tmp_path, sr):
    source = SCRIPT.read_text(encoding="utf-8")
    source = source.replace("@sample\n", """@sample
testTick += 1;
testTick === 2048 ? (bassAmount = 100; bassCharacter = 100; clarityAmount = 100;);
testTick === 8192 ? (outputDb = -12; bypassFx = 1;);
""")
    candidate = tmp_path / "live-changes.eel"
    candidate.write_text(source, encoding="utf-8")
    frames = [(0.3 * math.sin(i * 0.1), 0.2 * math.cos(i * 0.13)) for i in range(sr)]
    result = _render(candidate, sr, frames)
    assert result.compile_ok, result.error
    assert all(math.isfinite(x) and abs(x) < 1 for x in result.left + result.right)
    for pair, left, right in zip(frames[-128:], result.left[-128:], result.right[-128:]):
        assert left == pytest.approx(pair[0] * 10 ** (-12 / 20), abs=5e-8)
        assert right == pytest.approx(pair[1] * 10 ** (-12 / 20), abs=5e-8)


def test_version_snapshot_matches_source():
    archive = SCRIPT.parent / "versions/v0.1.0-listening-tone.eel"
    assert archive.read_bytes() == SCRIPT.read_bytes()
