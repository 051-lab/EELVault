"""Signal measurements for the analysis workbench — stdlib only."""

from __future__ import annotations

import math

from dft import fft, hann, ifft, next_pow2, spectrogram

# Cross-correlation length cap: ~22 s at 48 kHz is plenty for delay
# estimation on any real signal, and keeps the pure-Python FFT tractable.
_CORR_N_MAX = 1 << 20

# Standard analysis bands (Hz)
BANDS = [
    (20, 100), (100, 250), (250, 500), (500, 1000), (1000, 2000),
    (2000, 4000), (4000, 8000), (8000, 16000), (16000, 20000),
]


def db(v: float) -> float:
    """Decibels with a floor to keep silence finite."""
    return 20.0 * math.log10(v + 1e-12)


def rms(x: list[float]) -> float:
    if not x:
        return 0.0
    return math.sqrt(sum(v * v for v in x) / len(x))


def peak(x: list[float]) -> float:
    return max((abs(v) for v in x), default=0.0)


def crest_db(x: list[float]) -> float:
    """Peak-to-RMS ratio in dB (0 for silence)."""
    r = rms(x)
    return 20.0 * math.log10(peak(x) / r) if r > 0.0 else 0.0


def dc_offset(x: list[float]) -> float:
    return sum(x) / len(x) if x else 0.0


def correlation(l: list[float], r: list[float]) -> float:
    """Pearson correlation of two same-length channels (-1..1)."""
    n = len(l)
    if n == 0 or len(r) != n:
        raise ValueError("correlation requires two same-length non-empty signals")
    ml = sum(l) / n
    mr = sum(r) / n
    num = sum((a - ml) * (b - mr) for a, b in zip(l, r))
    dl = math.sqrt(sum((a - ml) ** 2 for a in l))
    dr = math.sqrt(sum((b - mr) ** 2 for b in r))
    if dl == 0.0 or dr == 0.0:
        return 0.0
    return num / (dl * dr)


def dominant_freq(
    freqs: list[float], dbs: list[float], lo: float = 20.0, hi: float = 20000.0
) -> tuple[float, float] | None:
    """Frequency (and level) of the strongest bin in [lo, hi) Hz, or None."""
    best: tuple[float, float] | None = None
    for f, d in zip(freqs, dbs):
        if lo <= f < hi and (best is None or d > best[1]):
            best = (f, d)
    return best


def band_db(freqs: list[float], dbs: list[float], lo: float, hi: float) -> float | None:
    """Mean dB over the band [lo, hi) Hz. None if the band is empty."""
    vals = [d for f, d in zip(freqs, dbs) if lo <= f < hi]
    return sum(vals) / len(vals) if vals else None


def thd_n(x: list[float], sr: int, f0: float, max_harm: int = 10) -> float | None:
    """Total harmonic distortion (as a percentage) of x at fundamental f0 Hz.

    Measured as the power ratio of harmonics 2..max_harm to the fundamental,
    each captured in a +/-3 % band. Returns None when no fundamental energy
    is found.
    """
    n = len(x)
    size = min(next_pow2(n), 65536)
    seg = [0.0] * size
    if n <= size:
        # Taper over the real signal, then zero-pad: a window spanning the
        # padded buffer would step-discontinuity at the signal end and leak
        # the fundamental into the harmonic bands.
        win = hann(n)
        for i in range(n):
            seg[i] = x[i] * win[i]
    else:
        win = hann(size)
        start = n // 2 - size // 2
        for i in range(size):
            seg[i] = x[start + i] * win[i]
    X = fft([complex(v, 0.0) for v in seg])
    mag = [abs(c) for c in X[: size // 2]]
    bin_w = sr / size

    def band_power(lo: float, hi: float) -> float:
        return sum(m * m for k, m in enumerate(mag) if lo <= k * bin_w < hi)

    fund = math.sqrt(band_power(f0 * 0.97, f0 * 1.03))
    if fund <= 0.0:
        return None
    harm = math.sqrt(
        sum(band_power(k * f0 * 0.97, k * f0 * 1.03) for k in range(2, max_harm + 1))
    )
    return 100.0 * harm / fund


def estimate_delay(
    x: list[float], y: list[float], sr: int, max_lag_s: float = 0.1
) -> int:
    """Sample delay of y relative to x (positive = y is delayed).

    Uses FFT-based circular cross-correlation. The search is restricted to
    +/-max_lag_s around zero lag to avoid wrap-around ambiguity on musical
    material. The correlation is computed on the first min(len, cap) samples.
    """
    n = min(next_pow2(max(len(x), len(y))), _CORR_N_MAX)
    a = [complex(v, 0.0) for v in x[:n]] + [0.0j] * (n - min(n, len(x)))
    b = [complex(v, 0.0) for v in y[:n]] + [0.0j] * (n - min(n, len(y)))
    A = fft(a)
    B = fft(b)
    cc = [c.real for c in ifft([A[i] * B[i].conjugate() for i in range(n)])]
    max_lag = min(int(max_lag_s * sr), n // 2 - 1)
    best_lag, best_val = 0, -1.0
    for k in range(max_lag + 1):
        if abs(cc[k]) > best_val:
            best_val, best_lag = abs(cc[k]), k
    for k in range(n - max_lag, n):
        if abs(cc[k]) > best_val:
            best_val, best_lag = abs(cc[k]), k - n
    # Cross-correlation peaks at lag = -delay; flip so positive = y delayed.
    return -best_lag


def harmonic_levels(
    x: list[float], sr: int, f0: float, max_harm: int = 10
) -> tuple[float, list[tuple[int, float, float, float]]] | None:
    """Per-harmonic breakdown: (fund_db, [(num, freq, db, dBc), ...]).

    Returns None when no fundamental energy is found. dBc = dB relative to
    the fundamental.
    """
    n = len(x)
    size = min(next_pow2(n), 65536)
    seg = [0.0] * size
    if n <= size:
        win = hann(n)
        for i in range(n):
            seg[i] = x[i] * win[i]
    else:
        win = hann(size)
        start = n // 2 - size // 2
        for i in range(size):
            seg[i] = x[start + i] * win[i]
    X = fft([complex(v, 0.0) for v in seg])
    mag = [abs(c) for c in X[: size // 2]]
    bin_w = sr / size

    def band_max(lo: float, hi: float) -> float:
        return max((m for k, m in enumerate(mag) if lo <= k * bin_w < hi), default=0.0)

    fund = band_max(f0 * 0.97, f0 * 1.03)
    if fund <= 0.0:
        return None
    fund_db = 20.0 * math.log10(fund + 1e-12)
    harmonics: list[tuple[int, float, float, float]] = []
    for h in range(1, max_harm + 1):
        h_peak = band_max(h * f0 * 0.97, h * f0 * 1.03)
        h_db = 20.0 * math.log10(h_peak + 1e-12)
        harmonics.append((h, h * f0, h_db, h_db - fund_db))
    return (fund_db, harmonics)


def smpte_imd(
    x: list[float], sr: int, f_low: float = 60.0, f_high: float = 7000.0
) -> dict | None:
    """SMPTE RP120 intermodulation distortion.

    Expects a two-tone signal (f_low + f_high at 4:1 amplitude ratio).
    Measures sideband amplitudes around f_high at offsets of ±n * f_low.
    Returns dict with 'imd_pct', 'carrier_db', and 'sidebands' list.
    """
    n = len(x)
    size = min(next_pow2(n), 65536)
    seg = [0.0] * size
    if n <= size:
        win = hann(n)
        for i in range(n):
            seg[i] = x[i] * win[i]
    else:
        win = hann(size)
        start = n // 2 - size // 2
        for i in range(size):
            seg[i] = x[start + i] * win[i]
    X = fft([complex(v, 0.0) for v in seg])
    mag = [abs(c) for c in X[: size // 2]]
    bin_w = sr / size

    def band_power(lo: float, hi: float) -> float:
        return sum(m * m for k, m in enumerate(mag) if lo <= k * bin_w < hi)

    # Narrow bands avoid cross-talk between carrier and sidebands
    half_bw = f_low * 0.4

    carrier_power = band_power(f_high - half_bw, f_high + half_bw)
    total_power = sum(m * m for k, m in enumerate(mag) if k * bin_w < sr / 2.0)
    if carrier_power <= 0.0 or carrier_power < total_power * 0.001:
        return None
    carrier_db = 20.0 * math.log10(math.sqrt(carrier_power))

    sidebands: list[tuple[int, float, float]] = []
    sideband_sum = 0.0
    for n_order in range(1, 5):
        for sign in (-1, 1):
            f_center = f_high + sign * n_order * f_low
            sb_pwr = band_power(f_center - half_bw, f_center + half_bw)
            sb_amp = math.sqrt(sb_pwr)
            sidebands.append((sign * n_order, f_center, sb_amp))
            sideband_sum += sb_pwr

    imd_pct = 100.0 * math.sqrt(sideband_sum / carrier_power)
    return {"imd_pct": imd_pct, "carrier_db": carrier_db, "sidebands": sidebands}


def decay_rates(
    x: list[float],
    sr: int,
    fft_size: int = 1024,
    hop: int | None = None,
    bands: list[tuple[float, float]] | None = None,
) -> list[tuple[float, float, float, float]]:
    """Per-band decay rates from an impulse response.

    Computes a spectrogram, builds a time envelope per band via power sum,
    then fits an exponential decay (linear regression on dB vs time).
    Returns list of (freq_lo, freq_hi, decay_db_per_s, r_squared).
    """
    if bands is None:
        bands = BANDS

    times, freqs, frames = spectrogram(x, sr, fft_size=fft_size, hop=hop)

    results: list[tuple[float, float, float, float]] = []
    for lo, hi in bands:
        env: list[float] = []
        for frame in frames:
            band_power = 0.0
            for k, (f, d) in enumerate(zip(freqs, frame)):
                if lo <= f < hi:
                    band_power += 10.0 ** (d / 10.0)
            env.append(10.0 * math.log10(band_power + 1e-12))

        # Use samples above noise floor
        valid = [(t, e) for t, e in zip(times, env) if e > -80.0]
        if len(valid) < 4:
            results.append((lo, hi, 0.0, 0.0))
            continue

        nv = len(valid)
        sum_t = sum(t for t, _ in valid)
        sum_e = sum(e for _, e in valid)
        sum_te = sum(t * e for t, e in valid)
        sum_tt = sum(t * t for t, _ in valid)

        denom = nv * sum_tt - sum_t * sum_t
        if abs(denom) < 1e-15:
            results.append((lo, hi, 0.0, 0.0))
            continue

        slope = (nv * sum_te - sum_t * sum_e) / denom
        intercept = (sum_e - slope * sum_t) / nv

        # r-squared
        mean_e = sum_e / nv
        ss_tot = sum((e - mean_e) ** 2 for _, e in valid)
        ss_res = sum(
            (e - (slope * t + intercept)) ** 2 for t, e in valid
        )
        r2 = 1.0 - ss_res / ss_tot if ss_tot > 0.0 else 0.0

        results.append((lo, hi, -slope, max(0.0, min(1.0, r2))))

    return results


def spectral_diff(
    freqs: list[float],
    db_a: list[float],
    db_b: list[float],
) -> tuple[list[float], float]:
    """Per-bin dB difference between two spectra.

    Returns (diff_curve, mean_diff_dB). diff_curve is directly overlayable
    as magnitudes: 0 dB → no difference, +dB → b is louder, -dB → a is louder.
    """
    n = min(len(freqs), len(db_a), len(db_b))
    diffs = [db_b[i] - db_a[i] for i in range(n)]
    mean = sum(abs(d) for d in diffs) / n if n > 0 else 0.0
    return diffs, mean


def alias_floor(
    times: list[float],
    freqs: list[float],
    frames: list[list[float]],
    nyquist: float,
    sweep_lo: float = 20.0,
    sweep_hi: float = 20000.0,
) -> dict:
    """Estimate alias floor from a sweep spectrogram.

    For a log sweep from sweep_lo to sweep_hi, the expected signal
    appears on a single frequency trajectory. Any energy above the
    noise floor that is NOT on that trajectory in at least two
    consecutive time frames is candidate aliasing.

    Returns dict with 'alias_peak_db', 'noise_floor_db',
    'alias_frames' (count of frames with detected aliasing).
    """
    if not frames or not times:
        return {"alias_peak_db": -200.0, "noise_floor_db": -200.0, "alias_frames": 0}

    n_times = len(times)
    n_bins = len(freqs)

    # Build the expected frequency trajectory (log sweep)
    t_start, t_end = times[0], times[-1]
    duration = t_end - t_start if t_end > t_start else 0.0
    expected_bin: list[int | None] = []
    for t in times:
        if duration > 0:
            f_exp = sweep_lo * (sweep_hi / sweep_lo) ** ((t - t_start) / duration)
        else:
            f_exp = sweep_lo
        if f_exp >= freqs[-1]:
            expected_bin.append(None)
            continue
        # Find closest bin
        best = 0
        best_dist = abs(freqs[0] - f_exp)
        for k in range(1, n_bins):
            d = abs(freqs[k] - f_exp)
            if d < best_dist:
                best, best_dist = k, d
        expected_bin.append(best)

    # Compute noise floor as 5th percentile of all bins
    all_vals = [v for row in frames for v in row]
    all_vals.sort()
    noise_floor = all_vals[int(0.05 * len(all_vals))] if all_vals else -120.0

    # Threshold: must be above both the noise floor AND -60 dB.
    # Below -60 dB, even genuine aliasing is inaudible. This also filters
    # out Hann window side lobes at -67…-82 dB that would otherwise
    # overwhelm the alias count on clean sweeps.
    threshold = max(noise_floor + 18.0, -60.0)
    alias_peak = -200.0
    alias_frames = 0

    for ti, frame in enumerate(frames):
        exp_k = expected_bin[ti]
        # Build a mask: bins near the expected trajectory are "signal".
        # A Hann window's main lobe spans ~4 bins; side lobes add another
        # ~4 bins each side at -31 dB. Use ±10 to cover all audible
        # side-lobe energy (below the -60 dB alias threshold).
        signal_mask = set()
        if exp_k is not None:
            for dk in range(-10, 11):
                k = exp_k + dk
                if 0 <= k < n_bins:
                    signal_mask.add(k)

        frame_has_alias = False
        for k in range(n_bins):
            if k in signal_mask:
                continue
            if frame[k] > threshold:
                if frame[k] > alias_peak:
                    alias_peak = frame[k]
                frame_has_alias = True
        if frame_has_alias:
            alias_frames += 1

    if alias_peak < -199.0:
        alias_peak = noise_floor

    return {
        "alias_peak_db": alias_peak,
        "noise_floor_db": noise_floor,
        "alias_frames": alias_frames,
    }


def crest_histogram(
    x: list[float],
    sr: int,
    window_s: float = 0.1,
    bucket_db: float = 0.5,
) -> list[tuple[float, int]]:
    """Crest factor histogram: bucketed peak-to-RMS per window.

    Returns list of (mid_db, count) for each non-empty bucket.
    """
    n = len(x)
    win_n = max(1, int(sr * window_s))
    counts: dict[int, int] = {}

    for start in range(0, n, win_n):
        chunk = x[start:start + win_n]
        if len(chunk) < 4:
            break
        r = rms(chunk)
        p = peak(chunk)
        crest = 20.0 * math.log10(p / r) if r > 0.0 else 0.0
        bucket = int(round(crest / bucket_db))
        counts[bucket] = counts.get(bucket, 0) + 1

    if not counts:
        return []

    out = [(float(b) * bucket_db, counts[b]) for b in sorted(counts)]
    return out
