"""Pure-Python spectral math for the analysis workbench — stdlib only.

The FFT here is an iterative radix-2 implementation: deliberately simple and
dependency-free. It is not the performance path for giant recordings — the
spectrogram guards frame count with ``max_frames``.
"""

from __future__ import annotations

import cmath
import math


def next_pow2(n: int) -> int:
    """Smallest power of two >= n."""
    return 1 << (n - 1).bit_length()


def hann(n: int) -> list[float]:
    """Hann window of length n."""
    if n < 2:
        return [1.0] * n
    return [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (n - 1))) for i in range(n)]


def fft(x: list[complex]) -> list[complex]:
    """Iterative radix-2 Cooley-Tukey FFT. Length must be a power of two."""
    n = len(x)
    if n & (n - 1):
        raise ValueError("FFT length must be a power of two")
    a = list(x)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    length = 2
    while length <= n:
        angle = -2.0 * math.pi / length
        wlen = complex(math.cos(angle), math.sin(angle))
        half = length >> 1
        for i in range(0, n, length):
            w = 1.0 + 0.0j
            for k in range(half):
                u = a[i + k]
                v = a[i + k + half] * w
                a[i + k] = u + v
                a[i + k + half] = u - v
                w *= wlen
        length <<= 1
    return a


def ifft(x: list[complex]) -> list[complex]:
    """Inverse FFT (input length must be a power of two)."""
    n = len(x)
    return [c.conjugate() / n for c in fft([c.conjugate() for c in x])]


def spectrum(
    x: list[float], sr: int, fft_size: int = 4096, avg_windows: int = 8
) -> tuple[list[float], list[float]]:
    """Averaged magnitude spectrum of x.

    Returns (freqs, db). If the signal is longer than fft_size, up to
    avg_windows Hann-windowed segments are power-averaged, which gives a
    stable estimate for music-like signals. The level scale is relative
    (amplitude-correction factor 2/fft_size).
    """
    n = len(x)
    size = min(fft_size, next_pow2(n))
    win = hann(size)
    if n <= size:
        starts = [0]
    else:
        step = max(1, (n - size) // max(1, avg_windows - 1))
        starts = list(range(0, n - size + 1, step))[:avg_windows]
    acc = [0.0] * (size // 2)
    for s in starts:
        seg = [x[s + i] * win[i] for i in range(size)]
        X = fft([complex(v, 0.0) for v in seg])
        for k in range(size // 2):
            acc[k] += abs(X[k]) ** 2
    norm = 2.0 / size
    db = [20.0 * math.log10(math.sqrt(a / len(starts)) * norm + 1e-12) for a in acc]
    freqs = [k * sr / size for k in range(size // 2)]
    return freqs, db


def spectrogram(
    x: list[float],
    sr: int,
    fft_size: int = 1024,
    hop: int | None = None,
    max_frames: int = 1500,
) -> tuple[list[float], list[float], list[list[float]]]:
    """Time-frequency decomposition of x.

    Returns (times, freqs, frames) where frames[t][k] is dB magnitude.
    Frame stride is widened when the recording would exceed max_frames so
    runtime stays bounded.
    """
    n = len(x)
    if n < fft_size:
        fft_size = next_pow2(n)
    hop = hop or fft_size // 4
    win = hann(fft_size)
    total = 1 + (n - fft_size) // hop
    stride = max(1, total // max_frames) if total > max_frames else 1
    frames = []
    for i in range(0, n - fft_size + 1, hop * stride):
        seg = [x[i + j] * win[j] for j in range(fft_size)]
        X = fft([complex(v, 0.0) for v in seg])
        frames.append(
            [20.0 * math.log10(abs(X[k]) / fft_size + 1e-12) for k in range(fft_size // 2)]
        )
    times = [i * hop * stride / sr for i in range(len(frames))]
    freqs = [k * sr / fft_size for k in range(fft_size // 2)]
    return times, freqs, frames


def cqt_spectrogram(
    x: list[float],
    sr: int,
    fmin: float = 20.0,
    fmax: float | None = None,
    bins_per_octave: int = 12,
    max_frames: int = 800,
    hop: int | None = None,
) -> tuple[list[float], list[float], list[list[float]]]:
    """Constant-Q Transform spectrogram with log-spaced musical-note bins.

    Uses a sparse time-domain kernel: each bin k has a complex sinusoidal
    kernel windowed by a Hann window whose length N_k = Q * sr / f_k.
    Frames are aligned so the output is a regular (times, freqs, frames) grid.
    Returns (times, freqs, frames) where frames[t][k] is dB magnitude.
    """
    fmax = (fmax or sr / 2.0) * 0.95
    n_octaves = math.log2(fmax / fmin)
    n_bins = max(1, int(bins_per_octave * n_octaves))

    # Q factor: constant ratio of center-frequency to bandwidth
    Q = 1.0 / (2.0 ** (1.0 / bins_per_octave) - 1.0)
    freqs = [fmin * 2.0 ** (k / bins_per_octave) for k in range(n_bins)]

    # Window lengths — capped so kernels don't exceed the signal
    max_N = min(len(x) // 4, 16384)
    Nk = [max(4, min(int(round(Q * sr / f)), max_N)) for f in freqs]

    # Hop from the smallest window (highest freq), with a floor
    min_N = min(Nk)
    hop = hop or max(1, min_N // 4)

    # Precompute complex kernels: kernel[k][n] = w[n] * exp(-j*2*pi*f_k*n/sr)
    kernels: list[list[complex]] = []
    for k in range(n_bins):
        N = Nk[k]
        f = freqs[k]
        w = hann(N)
        kern = [w[n] * cmath.exp(-2.0j * math.pi * f * n / sr) for n in range(N)]
        kernels.append(kern)

    # Compute frames — use the smallest window to determine frame count
    n = len(x)
    total = 1 + (n - min_N) // hop
    stride = max(1, total // max_frames) if total > max_frames else 1

    frames: list[list[float]] = []
    for fi in range(0, n - min_N + 1, hop * stride):
        frame: list[float] = []
        for k in range(n_bins):
            N = Nk[k]
            # Center-align longer windows within the shortest window
            offset = fi + (min_N - N) // 2
            if offset < 0 or offset + N > n:
                frame.append(-120.0)
            else:
                dot = sum(x[offset + i] * kernels[k][i] for i in range(N))
                frame.append(20.0 * math.log10(abs(dot) / N + 1e-12))
        frames.append(frame)

    times = [i * hop * stride / sr for i in range(len(frames))]
    return times, freqs, frames
