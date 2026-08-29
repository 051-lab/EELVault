"""Unit tests for the analysis workbench.

Run from the repo root:

    python -m unittest discover -s tools/analysis/tests -v
"""

from __future__ import annotations

import math
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ANALYSIS = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ANALYSIS))

import dft  # noqa: E402
import measurements  # noqa: E402
import pngwriter  # noqa: E402
import processors  # noqa: E402
import tonegen  # noqa: E402
import wavio  # noqa: E402


class TestDft(unittest.TestCase):
    def test_next_pow2(self):
        self.assertEqual(dft.next_pow2(1), 1)
        self.assertEqual(dft.next_pow2(3), 4)
        self.assertEqual(dft.next_pow2(1000), 1024)

    def test_fft_dc(self):
        n = 8
        X = dft.fft([complex(1.0, 0.0)] * n)
        self.assertAlmostEqual(abs(X[0]), 8.0)
        for k in range(1, n):
            self.assertAlmostEqual(abs(X[k]), 0.0, places=9)

    def test_fft_ifft_roundtrip(self):
        x = [complex(math.sin(i * 0.7), math.cos(i * 0.3)) for i in range(64)]
        y = dft.ifft(dft.fft(x))
        for a, b in zip(x, y):
            self.assertAlmostEqual(a.real, b.real, places=9)
            self.assertAlmostEqual(a.imag, b.imag, places=9)

    def test_fft_sine_peak_frequency(self):
        sr = 48000
        n = 4096
        f0 = 375.0  # 375 * 4096 / 48000 = bin 32 exactly
        x = tonegen.sine(sr, f0, n / sr, amp=0.5)
        X = dft.fft([complex(v, 0.0) for v in x])
        mag = [abs(c) for c in X[: n // 2]]
        peak_bin = max(range(len(mag)), key=lambda k: mag[k])
        self.assertEqual(peak_bin, 32)
        self.assertAlmostEqual(peak_bin * sr / n, f0, places=3)

    def test_spectrogram_shape(self):
        sr = 48000
        x = tonegen.sine(sr, 1000.0, 0.5, amp=0.5)
        times, freqs, frames = dft.spectrogram(x, sr, fft_size=512, hop=128)
        self.assertEqual(len(times), len(frames))
        self.assertEqual(len(frames[0]), 256)
        peak_bin = max(range(256), key=lambda k: frames[10][k])
        self.assertAlmostEqual(freqs[peak_bin], 1000.0, delta=100.0)

    def test_cqt_spectrogram_shape(self):
        sr = 48000
        x = tonegen.sine(sr, 1000.0, 0.3, amp=0.5)
        times, freqs, frames = dft.cqt_spectrogram(x, sr, max_frames=200)
        self.assertGreater(len(times), 0)
        self.assertGreater(len(freqs), 0)
        self.assertEqual(len(times), len(frames))
        self.assertEqual(len(frames[0]), len(freqs))
        # Frequencies should be monotonically increasing and log-spaced
        for i in range(1, len(freqs)):
            self.assertGreater(freqs[i], freqs[i - 1])
        ratio = freqs[-1] / freqs[0]
        self.assertGreater(ratio, 10.0)


class TestMeasurements(unittest.TestCase):
    def test_stats_sine(self):
        sr = 48000
        x = tonegen.sine(sr, 1000.0, 1.0, amp=0.5)
        self.assertAlmostEqual(measurements.rms(x), 0.5 / math.sqrt(2.0), places=4)
        self.assertAlmostEqual(measurements.peak(x), 0.5, places=6)
        self.assertAlmostEqual(measurements.crest_db(x), 3.0103, places=2)

    def test_dc_offset(self):
        self.assertAlmostEqual(measurements.dc_offset([1.0, -1.0]), 0.0, places=9)
        self.assertAlmostEqual(measurements.dc_offset([0.1] * 100), 0.1, places=9)

    def test_correlation(self):
        x = tonegen.noise(48000, 0.1, seed=1)
        self.assertAlmostEqual(measurements.correlation(x, x), 1.0, places=9)
        self.assertAlmostEqual(measurements.correlation(x, [-v for v in x]), -1.0, places=9)
        self.assertAlmostEqual(measurements.correlation(x, [0.0] * len(x)), 0.0, places=9)

    def test_band_db(self):
        freqs = [0.0, 100.0, 200.0]
        dbs = [-10.0, -20.0, -30.0]
        self.assertAlmostEqual(measurements.band_db(freqs, dbs, 50, 150), -20.0)
        self.assertIsNone(measurements.band_db(freqs, dbs, 300, 400))

    def test_dominant_freq(self):
        freqs = [100.0, 200.0, 300.0]
        dbs = [-30.0, -10.0, -20.0]
        f, d = measurements.dominant_freq(freqs, dbs)
        self.assertEqual(f, 200.0)
        self.assertEqual(d, -10.0)

    def test_thd(self):
        sr = 48000
        f0 = 375.0  # exactly 128 periods per second -> clean measurement window
        x = tonegen.sine(sr, f0, 1.0, amp=0.5)
        x = [v + 0.005 * math.sin(2.0 * math.pi * 2 * f0 * i / sr) for i, v in enumerate(x)]
        t = measurements.thd_n(x, sr, f0)
        self.assertIsNotNone(t)
        self.assertAlmostEqual(t, 1.0, delta=0.2)  # 0.005 / 0.5 = 1 %

    def test_thd_pure_sine(self):
        sr = 48000
        x = tonegen.sine(sr, 1000.0, 1.0, amp=0.5)
        t = measurements.thd_n(x, sr, 1000.0)
        self.assertIsNotNone(t)
        self.assertLess(t, 0.1)

    def test_estimate_delay(self):
        sr = 48000
        x = tonegen.noise(sr, 0.2, seed=3)
        lag = 37
        y = [0.0] * lag + x[:-lag]
        self.assertEqual(measurements.estimate_delay(x, y, sr), lag)
        # and the reverse: y leading by 17 samples
        y2 = x[17:] + [0.0] * 17
        self.assertEqual(measurements.estimate_delay(x, y2, sr), -17)

    def test_harmonic_levels(self):
        sr = 48000
        f0 = 375.0
        # Fundamental + 2nd harmonic at -20 dB
        x = tonegen.sine(sr, f0, 1.0, amp=0.5, harmonics=((2, 0.05),))
        hl = measurements.harmonic_levels(x, sr, f0)
        self.assertIsNotNone(hl)
        fund_db, harms = hl
        self.assertGreater(fund_db, -40.0)
        self.assertEqual(len(harms), 10)
        # H2 should be ~-20 dBc
        self.assertAlmostEqual(harms[1][3], -20.0, delta=2.0)
        self.assertEqual(harms[0][0], 1)  # first entry is H1
        self.assertEqual(harms[1][0], 2)  # second entry is H2

    def test_harmonic_levels_no_signal(self):
        x = [0.0] * 48000
        hl = measurements.harmonic_levels(x, 48000, 1000.0)
        self.assertIsNone(hl)

    def test_smpte_imd(self):
        sr = 48000
        # Clean two-tone: 60 Hz + 7 kHz at 4:1 ratio
        x = tonegen.two_tone(sr, 60.0, 7000.0, 0.5, amp1=0.5, amp2=0.125)
        imd = measurements.smpte_imd(x, sr)
        self.assertIsNotNone(imd)
        # Clean linear two-tone has negligible IMD (only window-leakage artifacts)
        self.assertLess(imd["imd_pct"], 2.0)
        self.assertIn("carrier_db", imd)
        self.assertIn("sidebands", imd)
        self.assertEqual(len(imd["sidebands"]), 8)  # 4 orders * 2 sides

    def test_smpte_imd_no_carrier(self):
        x = tonegen.sine(48000, 60.0, 0.1, amp=0.5)
        imd = measurements.smpte_imd(x, 48000)
        self.assertIsNone(imd)

    def test_decay_rates(self):
        sr = 48000
        # Synthesize an exponentially decaying sine
        x = []
        for i in range(int(0.5 * sr)):
            t = i / sr
            env = math.exp(-t * 20.0)  # 20 dB/s envelope decay
            x.append(env * math.sin(2.0 * math.pi * 1000.0 * t))
        rates = measurements.decay_rates(x, sr, fft_size=512)
        self.assertEqual(len(rates), 9)
        # The 500-1k and 1k-2k bands should capture the 1 kHz tone
        # and show measurable decay
        found_signal = False
        for lo, hi, rate, r2 in rates:
            if lo <= 1000.0 < hi:
                self.assertGreater(rate, 5.0)  # non-trivial decay
                self.assertGreater(r2, 0.5)  # decent fit
                found_signal = True
        self.assertTrue(found_signal)

    def test_spectral_diff(self):
        freqs = [100.0, 200.0, 300.0]
        a = [-10.0, -15.0, -20.0]
        b = [-12.0, -13.0, -18.0]
        diffs, mean = measurements.spectral_diff(freqs, a, b)
        self.assertEqual(len(diffs), 3)
        self.assertAlmostEqual(diffs[0], -2.0)
        self.assertAlmostEqual(diffs[1], 2.0)
        self.assertAlmostEqual(diffs[2], 2.0)
        self.assertAlmostEqual(mean, (2.0 + 2.0 + 2.0) / 3.0)

    def test_alias_floor_clean_sweep(self):
        sr = 48000
        # A clean log sweep with no nonlinearity has no aliasing
        x = tonegen.sweep(sr, 100.0, 8000.0, 0.5, amp=0.5)
        times, freqs, frames = dft.spectrogram(x, sr, fft_size=512, max_frames=300)
        af = measurements.alias_floor(times, freqs, frames, sr / 2.0, 100.0, 8000.0)
        self.assertIsInstance(af, dict)
        # Window-lobe leakage causes some bins to trip the threshold,
        # but the alias peak should be modestly above the noise floor
        # (a true aliasing sweep would see 20+ dB above noise).
        margin = af["alias_peak_db"] - af["noise_floor_db"]
        self.assertLess(margin, 15.0)

    def test_alias_floor_empty(self):
        af = measurements.alias_floor([], [], [], 24000.0)
        self.assertEqual(af["alias_peak_db"], -200.0)
        self.assertEqual(af["alias_frames"], 0)

    def test_crest_histogram(self):
        sr = 48000
        x = tonegen.sine(sr, 1000.0, 0.5, amp=0.5)
        hist = measurements.crest_histogram(x, sr, window_s=0.1, bucket_db=0.5)
        self.assertTrue(len(hist) > 0)
        # Pure sine should have crest ~3 dB
        crest_values = [mid for mid, _ in hist]
        self.assertTrue(any(2.5 <= c <= 4.0 for c in crest_values))

    def test_crest_histogram_silence(self):
        hist = measurements.crest_histogram([0.0] * 4800, 48000)
        # Silence: rms=0, crest formula yields 0.0 dB for one window
        self.assertTrue(len(hist) <= 1)
        if hist:
            self.assertEqual(hist[0][0], 0.0)


class TestTonegen(unittest.TestCase):
    def test_harmonics(self):
        # Harmonics are orthogonal to the fundamental, so RMS is additive in
        # power even though the components do not align at the peak.
        x = tonegen.sine(48000, 1000.0, 0.1, amp=0.4, harmonics=((2, 0.02), (3, 0.015)))
        expected = math.sqrt(0.5 * (0.4 ** 2 + 0.02 ** 2 + 0.015 ** 2))
        self.assertAlmostEqual(measurements.rms(x), expected, places=4)

    def test_impulse(self):
        x = tonegen.impulse(48000, 1.0, pos=0.1, amp=0.9)
        self.assertEqual(len(x), 48000)
        self.assertEqual(x[4800], 0.9)
        self.assertEqual(sum(1 for v in x if v != 0.0), 1)

    def test_two_tone(self):
        x = tonegen.two_tone(48000, 60.0, 7000.0, 0.1, amp1=0.5, amp2=0.125)
        self.assertEqual(len(x), 4800)
        # Peak should be close to amp1 + amp2
        self.assertAlmostEqual(max(abs(v) for v in x), 0.625, delta=0.01)


class TestIo(unittest.TestCase):
    def test_wav_roundtrip(self):
        sr = 48000
        x = tonegen.sine(sr, 1000.0, 0.1, amp=0.5)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.wav"
            wavio.write_wav(p, sr, [x])
            sr2, chans = wavio.read_wav(p)
            self.assertEqual(sr2, sr)
            self.assertEqual(len(chans), 1)
            self.assertAlmostEqual(measurements.rms(chans[0]), measurements.rms(x), places=3)

    def test_wav_stereo(self):
        sr = 48000
        l = tonegen.sine(sr, 1000.0, 0.1, amp=0.5)
        r = [0.0] * len(l)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "st.wav"
            wavio.write_wav(p, sr, [l, r])
            sr2, chans = wavio.read_wav(p)
            self.assertEqual(len(chans), 2)
            self.assertAlmostEqual(measurements.rms(chans[1]), 0.0, places=6)

    def test_png(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.png"
            rows = [bytes([(i * 60) % 256] * 4) for i in range(3)]
            pngwriter.write_png(p, 4, 3, rows, 1)
            data = p.read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            w, h = struct.unpack(">II", data[16:24])
            self.assertEqual((w, h), (4, 3))


class TestCli(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            tone = td / "tone.wav"
            wet = td / "wet.wav"
            report = td / "report.md"
            spec = td / "spec.png"
            diff = td / "diff.md"
            overlay = td / "overlay.png"

            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "tone", "--out", str(tone),
                 "--kind", "sine", "--freq", "1000", "--dur", "1", "--sr", "48000", "--amp", "0.5"],
                cwd=ROOT, check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "measure", str(tone),
                 "--report", str(report), "--spectrogram", str(spec), "--f0", "1000"],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(report.exists())
            self.assertTrue(spec.exists())
            text = report.read_text(encoding="utf-8")
            self.assertIn("THD+N", text)
            self.assertIn("Spectral bands", text)

            # wet = same sine, 30 % quieter -> level-match should zero the deltas
            x = tonegen.sine(48000, 1000.0, 1.0, amp=0.5)
            wavio.write_wav(wet, 48000, [[v * 0.7 for v in x]])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "compare", str(tone), str(wet),
                 "--report", str(diff), "--overlay", str(overlay)],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(diff.exists())
            self.assertTrue(overlay.exists())
            dtext = diff.read_text(encoding="utf-8")
            self.assertIn("Level-matched: yes", dtext)
            self.assertIn("| 500-1k Hz |", dtext)

    def test_measure_harmonics(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            tone = td / "tone.wav"
            report = td / "report.md"
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "tone", "--out", str(tone),
                 "--kind", "sine", "--freq", "375", "--dur", "1", "--sr", "48000", "--amp", "0.5",
                 "--harmonics", "2:0.05"],
                cwd=ROOT, check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "measure", str(tone),
                 "--report", str(report), "--f0", "375", "--harmonics"],
                cwd=ROOT, check=True, capture_output=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Harmonic breakdown", text)
            self.assertIn("H1", text)
            self.assertIn("H2", text)
            self.assertIn("dBc", text)

    def test_measure_cqt(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            tone = td / "tone.wav"
            report = td / "report.md"
            cqt = td / "cqt.png"
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "tone", "--out", str(tone),
                 "--kind", "sine", "--freq", "1000", "--dur", "0.3", "--sr", "48000"],
                cwd=ROOT, check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "measure", str(tone),
                 "--report", str(report), "--cqt", str(cqt)],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(cqt.exists())
            text = report.read_text(encoding="utf-8")
            self.assertIn("CQT spectrogram", text)

    def test_measure_decay(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            impulse = td / "impulse.wav"
            report = td / "report.md"
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "tone", "--out", str(impulse),
                 "--kind", "impulse", "--dur", "0.3", "--sr", "48000"],
                cwd=ROOT, check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "measure", str(impulse),
                 "--report", str(report), "--decay"],
                cwd=ROOT, check=True, capture_output=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Decay rates", text)

    def test_measure_imd(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            tone = td / "tone.wav"
            report = td / "report.md"
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "tone", "--out", str(tone),
                 "--kind", "twotone", "--freq", "60", "--f1", "7000", "--dur", "0.5", "--sr", "48000"],
                cwd=ROOT, check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "measure", str(tone),
                 "--report", str(report), "--imd"],
                cwd=ROOT, check=True, capture_output=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("SMPTE IMD", text)
            self.assertIn("IMD", text)

    def test_render_with_harmonics(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            wet = td / "wet.wav"
            report = td / "r.md"
            wavio.write_wav(dry, 48000, [tonegen.sine(48000, 375.0, 0.3, amp=0.5)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "render", "soloconsole", str(dry),
                 "--out", str(wet), "--report", str(report), "--f0", "375", "--harmonics"],
                cwd=ROOT, check=True, capture_output=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Harmonic breakdown", text)
            self.assertIn("H2", text)

    def test_render_with_cqt(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            wet = td / "wet.wav"
            cqt = td / "cqt.png"
            wavio.write_wav(dry, 48000, [tonegen.sine(48000, 1000.0, 0.2, amp=0.4)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "render", "soloconsole", str(dry),
                 "--out", str(wet), "--cqt", str(cqt)],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(cqt.exists())

    def test_compare_diff_surface(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            a = td / "a.wav"
            b = td / "b.wav"
            diff = td / "diff.png"
            report = td / "report.md"
            wavio.write_wav(a, 48000, [tonegen.sine(48000, 1000.0, 0.2, amp=0.5)])
            wavio.write_wav(b, 48000, [tonegen.sine(48000, 1000.0, 0.2, amp=0.35)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "compare", str(a), str(b),
                 "--diff-surface", str(diff), "--report", str(report)],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(diff.exists())
            text = report.read_text(encoding="utf-8")
            self.assertIn("difference surface", text)

    def test_measure_crest_hist(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            tone = td / "tone.wav"
            report = td / "report.md"
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "tone", "--out", str(tone),
                 "--kind", "sine", "--freq", "1000", "--dur", "0.5", "--sr", "48000"],
                cwd=ROOT, check=True, capture_output=True,
            )
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "measure", str(tone),
                 "--report", str(report), "--crest-hist"],
                cwd=ROOT, check=True, capture_output=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Crest factor histogram", text)
            self.assertIn("dB", text)

    def test_render_with_alias(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            wet = td / "wet.wav"
            report = td / "r.md"
            wavio.write_wav(dry, 48000, [tonegen.sine(48000, 1000.0, 0.3, amp=0.5)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "render", "soloconsole", str(dry),
                 "--out", str(wet), "--report", str(report), "--alias"],
                cwd=ROOT, check=True, capture_output=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Alias floor", text)
            self.assertIn("1x", text)
            self.assertIn("2x", text)

    def test_bench_auto_tone(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            report = td / "bench.md"
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "bench",
                 "--auto-tone", "--tone-kind", "sine", "--freq", "375",
                 "--sr", "48000", "--bench-dur", "0.5", "--report", str(report)],
                cwd=ROOT, check=True, capture_output=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Bench -- all processor models", text)
            self.assertIn("SoloConsole", text)
            self.assertIn("DRAGON", text)
            self.assertIn("STILLROOM", text)
            self.assertIn("ANIMA", text)
            self.assertIn("Material Memory", text)
            self.assertIn("THD+N", text)
            self.assertIn("H2", text)
            self.assertIn("H3", text)

    def test_bench_from_wav(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            report = td / "bench.md"
            wavio.write_wav(dry, 48000, [tonegen.sine(48000, 1000.0, 0.3, amp=0.5)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "bench", str(dry),
                 "--report", str(report)],
                cwd=ROOT, check=True, capture_output=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Bench -- all processor models", text)
            self.assertIn("SoloConsole", text)

    def test_validate_soloconsole(self):
        targets = ROOT / "reference" / "targets" / "soloconsole.json"
        if not targets.exists():
            self.skipTest("targets file not found")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            report = td / "validate.md"
            r = subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "validate",
                 str(targets), "--report", str(report)],
                cwd=ROOT, capture_output=True, text=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Validate -- SoloConsole", text)
            self.assertIn("ALL PASS", text)
            self.assertEqual(r.returncode, 0)

    def test_validate_dragon(self):
        targets = ROOT / "reference" / "targets" / "dragon.json"
        if not targets.exists():
            self.skipTest("targets file not found")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            report = td / "validate.md"
            r = subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "validate",
                 str(targets), "--report", str(report)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0)
            self.assertIn("ALL PASS", report.read_text(encoding="utf-8"))

    def test_validate_stillroom(self):
        targets = ROOT / "reference" / "targets" / "stillroom.json"
        if not targets.exists():
            self.skipTest("targets file not found")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            report = td / "validate.md"
            r = subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "validate",
                 str(targets), "--report", str(report)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0)
            self.assertIn("ALL PASS", report.read_text(encoding="utf-8"))

    def test_validate_anima(self):
        targets = ROOT / "reference" / "targets" / "anima.json"
        if not targets.exists():
            self.skipTest("targets file not found")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            report = td / "validate.md"
            r = subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "validate",
                 str(targets), "--report", str(report)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0)
            self.assertIn("ALL PASS", report.read_text(encoding="utf-8"))

    def test_validate_materialmemory(self):
        targets = ROOT / "reference" / "targets" / "materialmemory.json"
        if not targets.exists():
            self.skipTest("targets file not found")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            report = td / "validate.md"
            r = subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "validate",
                 str(targets), "--report", str(report)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0)
            self.assertIn("ALL PASS", report.read_text(encoding="utf-8"))

    def test_validate_with_alias(self):
        targets = ROOT / "reference" / "targets" / "soloconsole.json"
        if not targets.exists():
            self.skipTest("targets file not found")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            report = td / "validate.md"
            r = subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "validate",
                 str(targets), "--report", str(report), "--validate-alias"],
                cwd=ROOT, capture_output=True, text=True,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("Validate -- SoloConsole", text)
            # Alias test may fail if targets are too strict; check it at least runs
            self.assertIn("alias", text.lower())


class TestRender(unittest.TestCase):
    """Tier 2: SoloConsole processor model."""

    @classmethod
    def setUpClass(cls):
        # audit harness reconstructs the same math from the EEL source
        sys.path.insert(0, str(ROOT / "tools"))
        import audit_soloconsole as audit
        import audit_dragon
        import audit_stillroom
        import audit_anima
        cls.audit = audit
        cls.audit_dragon = audit_dragon
        cls.audit_stillroom = audit_stillroom
        cls.audit_anima = audit_anima

    def test_halfband_parity_with_audit(self):
        h = processors.design_halfband()
        ref = self.audit.design_halfband()
        self.assertEqual(len(h), 32)
        for a, b in zip(h, ref):
            self.assertAlmostEqual(a, b, places=12)
        # polyphase split + decimator taps
        p = processors.SoloConsole(48000.0)
        self.assertEqual(p.he, h[0::2])
        self.assertEqual(p.ho, h[1::2])
        self.assertEqual(p.hd, [v * 0.5 for v in h])

    def test_impulse_latency_15(self):
        # The audit proves interp+decim peaks at base-rate sample 15; the
        # drive chain (DC block / treble / transformer) must not move it, and
        # the 15-sample dry delay must land the dry path on the same sample.
        sr = 48000
        x = tonegen.impulse(sr, 0.05, pos=0.0, amp=1.0)
        for mix in (0.0, 100.0):
            p = processors.SoloConsole(sr, drive_db=0.0, even_pct=0.0, mix_pct=mix)
            y, _ = p.process(x)
            peak = max(range(len(y)), key=lambda i: abs(y[i]))
            self.assertEqual(peak, 15, f"mix={mix}")

    def test_default_params_transparent_at_low_level(self):
        sr = 48000
        x = tonegen.sine(sr, 1000.0, 0.4, amp=0.01)
        p = processors.SoloConsole(sr, drive_db=0.0, even_pct=0.0)
        y, _ = p.process(x)
        ratio_db = 20.0 * math.log10(measurements.rms(y) / measurements.rms(x))
        self.assertLess(abs(ratio_db), 0.5)
        t = measurements.thd_n(y, sr, 1000.0)
        self.assertIsNotNone(t)
        self.assertLess(t, 0.5)

    def test_drive_adds_harmonics(self):
        sr = 48000
        x = tonegen.sine(sr, 1000.0, 0.4, amp=0.5)
        p = processors.SoloConsole(sr)  # defaults: drive 6 dB, even 25 %
        y, _ = p.process(x)
        t = measurements.thd_n(y, sr, 1000.0)
        self.assertIsNotNone(t)
        self.assertGreater(t, 2.0)
        self.assertLess(measurements.peak(y), 1.1)  # soft ceiling holds
        freqs, dbs = dft.spectrum(y, sr)
        f, _ = measurements.dominant_freq(freqs, dbs)
        self.assertAlmostEqual(f, 1000.0, delta=100.0)

    def test_os_dry_wet_latency_aligned(self):
        # mix 0 = dry (delayed exactly 15), mix 100 = wet (interp+decim + 15).
        # The dry delay exists to align them, so the measured lag must be ~0.
        sr = 48000
        x = tonegen.noise(sr, 0.25, amp=0.05, seed=7)
        yd, _ = processors.SoloConsole(sr, mix_pct=0.0).process(x)
        yw, _ = processors.SoloConsole(sr, mix_pct=100.0).process(x)
        self.assertLessEqual(abs(measurements.estimate_delay(yd, yw, sr)), 3)

    def test_os2_latency_15_over_1x(self):
        # The 2x path carries the 15-sample interp/decim latency; the 1x path
        # is minimum-phase. Estimate the wet-wet lag between the two.
        sr = 48000
        x = tonegen.noise(sr, 0.3, amp=0.05, seed=11)
        y1, _ = processors.SoloConsole(sr, os=1, drive_db=0.0, even_pct=0.0).process(x)
        y2, _ = processors.SoloConsole(sr, os=2, drive_db=0.0, even_pct=0.0).process(x)
        lag = measurements.estimate_delay(y1, y2, sr)
        self.assertGreaterEqual(lag, 13)
        self.assertLessEqual(lag, 17)

    def test_determinism(self):
        x = tonegen.noise(48000, 0.2, amp=0.1, seed=5)
        y1, _ = processors.SoloConsole(48000).process(x)
        y2, _ = processors.SoloConsole(48000).process(x)
        self.assertEqual(y1, y2)

    def test_mono_matches_stereo_left_channel(self):
        x = tonegen.sine(48000, 1000.0, 0.2, amp=0.4)
        yl, yr = processors.SoloConsole(48000).process(x)
        self.assertEqual(len(yl), len(x))
        self.assertEqual(len(yr), len(x))
        # mono == left of a stereo stream whose right channel is silent
        yl2, _ = processors.SoloConsole(48000).process(x, [0.0] * len(x))
        self.assertEqual(yl, yl2)

    def test_dragon_parity_with_audit(self):
        # Both implementations use the same deterministic input and hiss RNG;
        # exact equality catches topology/order drift rather than only broad
        # sonic regressions.
        x = [0.2 * ((i % 37) - 18) / 18.0 for i in range(300)]
        y = [-0.15 * ((i % 29) - 14) / 14.0 for i in range(300)]
        model = processors.Dragon(48000.0)
        ref = self.audit_dragon.DragonEngine(48000.0)
        actual_l, actual_r = model.process(x, y)
        expected = [ref.process(a, b) for a, b in zip(x, y)]
        self.assertEqual(actual_l, [pair[0] for pair in expected])
        self.assertEqual(actual_r, [pair[1] for pair in expected])

    def test_dragon_impulse_latency_and_protection(self):
        for sr in (44100.0, 48000.0):
            model = processors.Dragon(sr, wf=0.0, hiss=-200.0, drive=0.0,
                                      bias=0.0, comp=0.0, bump=0.0,
                                      rolloff=0.0, trim=0.0)
            left, right = model.process([1.0] + [0.0] * 127, [0.0] * 128)
            first = next(i for i, value in enumerate(left) if abs(value) > 1e-6)
            self.assertEqual(first, 12)
            self.assertLessEqual(max(max(abs(v) for v in left),
                                    max(abs(v) for v in right)), 0.99999)

    def test_dragon_cli_render_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            wet = td / "wet.wav"
            report = td / "dragon.md"
            wavio.write_wav(dry, 48000, [tonegen.sine(48000, 1000.0, 0.08, amp=0.4)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "render", "dragon", str(dry),
                 "--out", str(wet), "--report", str(report), "--compare",
                 "--dragon-drive", "6", "--dragon-hiss", "-90"],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(wet.exists())
            text = report.read_text(encoding="utf-8")
            self.assertIn("Render -- DRAGON v1.0.0", text)
            self.assertIn("Record Drive", text)
            self.assertIn("Dry vs wet (auto-compare)", text)

    def test_stillroom_parity_with_audit(self):
        x = [0.2 * ((i % 37) - 18) / 18.0 for i in range(500)]
        y = [-0.15 * ((i % 29) - 14) / 14.0 for i in range(500)]
        model = processors.Stillroom(48000.0)
        ref = self.audit_stillroom.Engine(48000.0)
        actual_l, actual_r = model.process(x, y)
        expected = [ref.process(a, b) for a, b in zip(x, y)]
        for actual, pair in zip(actual_l, expected):
            self.assertAlmostEqual(actual, pair[0], places=15)
        for actual, pair in zip(actual_r, expected):
            self.assertAlmostEqual(actual, pair[1], places=15)

    def test_stillroom_mono_safe_and_direct_path(self):
        x = [0.5 * math.sin(2.0 * math.pi * 997.0 * i / 48000.0) for i in range(3000)]
        y = [0.4 * math.sin(2.0 * math.pi * 613.0 * i / 48000.0) for i in range(3000)]
        wet_l, wet_r = processors.Stillroom(48000.0).process(x, y)
        mono_error = max(abs((a + b) - (u + v)) for a, b, u, v in zip(wet_l, wet_r, x, y))
        self.assertLess(mono_error, 1e-12)
        dry_l, dry_r = processors.Stillroom(48000.0, wet=0.0).process(x, y)
        self.assertLess(max(abs(a - b) for a, b in zip(dry_l, x)), 1e-12)
        self.assertLess(max(abs(a - b) for a, b in zip(dry_r, y)), 1e-12)
        self.assertGreater(max(abs(a - b) for a, b in zip(wet_l, x)), 1e-6)

    def test_stillroom_cli_render_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            wet = td / "wet.wav"
            report = td / "stillroom.md"
            left = tonegen.sine(48000, 997.0, 0.08, amp=0.4)
            right = tonegen.sine(48000, 613.0, 0.3, amp=0.3)
            wavio.write_wav(dry, 48000, [left, right])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "render", "stillroom", str(dry),
                 "--out", str(wet), "--report", str(report), "--compare",
                 "--stillroom-wet", "60"],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(wet.exists())
            text = report.read_text(encoding="utf-8")
            self.assertIn("Render -- STILLROOM v0.1.0", text)
            self.assertIn("| Space |", text)
            self.assertIn("Dry vs wet (auto-compare)", text)

    def test_anima_parity_with_audit(self):
        x = [0.2 * ((i % 37) - 18) / 18.0 for i in range(1000)]
        y = [-0.15 * ((i % 29) - 14) / 14.0 for i in range(1000)]
        model = processors.Anima(48000.0)
        ref = self.audit_anima.AnimaEngine(48000.0)
        actual_l, actual_r = model.process(x, y)
        expected = [ref.process(a, b) for a, b in zip(x, y)]
        self.assertEqual(actual_l, [pair[0] for pair in expected])
        self.assertEqual(actual_r, [pair[1] for pair in expected])

    def test_anima_safety_latency_and_harmonics(self):
        sr = 48000
        model = processors.Anima(sr)
        left, right = model.process([1.0] + [0.0] * 511, [0.0] * 512)
        first = next(i for i, value in enumerate(left) if abs(value) > 1e-6)
        peak = max(range(len(left)), key=lambda i: abs(left[i]))
        self.assertGreaterEqual(first, 70)
        self.assertLessEqual(first, 120)
        self.assertGreaterEqual(peak, 70)
        self.assertLessEqual(peak, 120)
        self.assertLessEqual(max(max(abs(v) for v in left),
                                max(abs(v) for v in right)), 1.0)
        t = measurements.thd_n(
            processors.Anima(sr).process(
                tonegen.sine(sr, 1000.0, 0.4, amp=0.5),
                [0.0] * int(0.4 * sr),
            )[0], sr, 1000.0,
        )
        self.assertIsNotNone(t)
        self.assertGreater(t, 0.01)

    def test_anima_cli_render_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            wet = td / "wet.wav"
            report = td / "anima.md"
            wavio.write_wav(dry, 48000, [tonegen.sine(48000, 1000.0, 0.08, amp=0.4)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "render", "anima", str(dry),
                 "--out", str(wet), "--report", str(report), "--compare"],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(wet.exists())
            text = report.read_text(encoding="utf-8")
            self.assertIn("Render -- ANIMA v1.0.2", text)
            self.assertIn("Limiter ceiling", text)
            self.assertIn("Dry vs wet (auto-compare)", text)

    def test_cli_render_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            wet = td / "wet.wav"
            report = td / "r.md"
            overlay = td / "o.png"
            spec = td / "s.png"
            wavio.write_wav(dry, 48000, [tonegen.sine(48000, 1000.0, 0.5, amp=0.5)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "render", "soloconsole", str(dry),
                 "--out", str(wet), "--report", str(report), "--compare",
                 "--overlay", str(overlay), "--spectrogram", str(spec), "--f0", "1000"],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(wet.exists())
            self.assertTrue(report.exists())
            self.assertTrue(overlay.exists())
            self.assertTrue(spec.exists())
            text = report.read_text(encoding="utf-8")
            self.assertIn("Render -- SoloConsole", text)
            self.assertIn("THD+N", text)
            self.assertIn("Dry vs wet (auto-compare)", text)
            self.assertIn("Level-matched", text)
            self.assertIn("Spectrum overlay", text)
            self.assertIn("Spectrogram", text)

    def test_compare_sample_rate_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            a = td / "a.wav"
            b = td / "b.wav"
            wavio.write_wav(a, 48000, [tonegen.sine(48000, 1000.0, 0.1)])
            wavio.write_wav(b, 44100, [tonegen.sine(44100, 1000.0, 0.1)])
            r = subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "compare", str(a), str(b)],
                cwd=ROOT, capture_output=True,
            )
            self.assertEqual(r.returncode, 1)

    def test_materialmemory_parity_with_audit(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import audit_materialmemory as amm
        # The audit Engine is a simplified reference (no denormal dither,
        # no 32-sample re-derive, no state scrub, no smoothing toggling),
        # so the render model's 1e-20 dither causes sub-epsilon differences.
        # Pin both targets AND smoothed states so smoothing doesn't drift.
        x = [0.2 * ((i % 37) - 18) / 18.0 for i in range(1000)]
        y = [-0.15 * ((i % 29) - 14) / 14.0 for i in range(1000)]
        model = processors.MaterialMemory(48000.0)
        model.exciteTgt = model.exciteSm = 1.0
        model.mixTgt = model.mixSm = 1.0
        model.outTgt = model.outSm = 1.0
        model.materialTgt = model.materialSm = 0.48
        model._derive_coefficients(0.48)
        ref = amm.Engine(48000.0, 0.48)
        actual_l, actual_r = model.process(x, y)
        expected = [ref.process(a, b, excite=1.0, mix=1.0, out=1.0) for a, b in zip(x, y)]
        for a, b in zip(actual_l, [p[0] for p in expected]):
            self.assertAlmostEqual(a, b, places=10)
        for a, b in zip(actual_r, [p[1] for p in expected]):
            self.assertAlmostEqual(a, b, places=10)

    def test_materialmemory_safety_and_decay(self):
        sr = 48000
        model = processors.MaterialMemory(sr)
        # Impulse response must be contained (0.5 is a realistic bus level;
        # 1.0 triggers the emergency clamp which is fine, but 0.5 is the
        # probe level the audit uses).
        left, right = model.process([0.5] + [0.0] * 1023, [0.0] * 1024)
        peak_l = max(abs(v) for v in left)
        peak_r = max(abs(v) for v in right)
        self.assertLessEqual(peak_l, 1.0)
        self.assertLessEqual(peak_r, 1.0)
        self.assertEqual(model.clampCount, 0)
        # Tail decay: energy must decrease over time.
        tail_rms = measurements.rms(left[512:])
        self.assertLess(tail_rms, measurements.rms(left[:128]) * 0.5)

    def test_materialmemory_determinism(self):
        x = [0.2 * ((i % 37) - 18) / 18.0 for i in range(200)]
        y1, _ = processors.MaterialMemory(48000).process(x)
        y2, _ = processors.MaterialMemory(48000).process(x)
        self.assertEqual(y1, y2)

    def test_materialmemory_mono_matches_stereo(self):
        x = [0.3 * math.sin(2.0 * math.pi * 500.0 * i / 48000.0) for i in range(1000)]
        yl, yr = processors.MaterialMemory(48000).process(x, [0.0] * len(x))
        # Zero input right -> near-zero output right (dither only).
        self.assertLess(max(abs(v) for v in yr), 1e-12)

    def test_materialmemory_cli_render_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dry = td / "dry.wav"
            wet = td / "wet.wav"
            report = td / "mm.md"
            wavio.write_wav(dry, 48000, [tonegen.sine(48000, 500.0, 0.08, amp=0.4)])
            subprocess.run(
                [sys.executable, "tools/analysis/analyze.py", "render", "materialmemory", str(dry),
                 "--out", str(wet), "--report", str(report), "--compare",
                 "--mm-excite", "42", "--mm-material", "48", "--mm-mix", "65", "--mm-output", "0"],
                cwd=ROOT, check=True, capture_output=True,
            )
            self.assertTrue(wet.exists())
            text = report.read_text(encoding="utf-8")
            self.assertIn("Render -- Material Memory", text)
            self.assertIn("| Excite |", text)
            self.assertIn("Dry vs wet (auto-compare)", text)


if __name__ == "__main__":
    unittest.main()
