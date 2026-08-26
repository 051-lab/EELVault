"""Per-processor render models for the analysis workbench — stdlib only.

Each model is a line-by-line port of the corresponding `.eel` file, so a
"wet" render produced on the PC is the same signal the device produces.
Parity with the audit harnesses in `tools/audit_*.py` (which reconstruct the
same math from the EEL source) is verified in tests/test_analysis.py.

Implemented:
    SoloConsole — dsp/soloconsole/soloconsole.eel v0.4.0
                  (2x polyphase oversampling, drive in 4 phases, RBJ shelves,
                   transformer one-pole, soft ceiling, 15-sample dry delay,
                   envelope-follower glue)
    Dragon — dsp/dragon/dragon.eel v1.0.0
             (linked tape compression, tanh saturation, W&F delay, replay EQ,
              shaped hiss, output protection)
    Stillroom — dsp/stillroom/stillroom.eel v0.1.0
                (early reflections, air absorption, allpass diffusion,
                 mono-safe side injection)
    Anima — dsp/anima/anima.eel v1.0.2
            (harmonic saturation, tape compression, micro-flutter,
             auto makeup, width lift, safety limiting)
    ChannelX — dsp/channelx/channelx.eel v1.0.0
               (Airwindows console saturation, RetroBass harmonic modulation,
                spiral distortion, golden-ratio slew clamp, 32-bit dither)

Rendering is per-sample Python, so keep test signals short (seconds, not
minutes). All constructor kwargs default to the slider defaults declared in
the .eel, so `SoloConsole(sr)` renders the same signal as the device with a
virgin preset.
"""

from __future__ import annotations

import math

# ln(10) / 20 — the .eel's DB_TO_LIN constant.
DB_TO_LIN = 0.11512925464970228
_SQRT2_INV = 0.7071067811865476


def design_halfband(taps: int = 32, fc: float = 0.25) -> list[float]:
    """Windowed-sinc halfband, even/odd taps normalized to sum 1.

    Mirror of the @init design loop in soloconsole.eel: t = i - (taps-1)/2
    never hits zero for an even tap count, so the sin(x)/x singularity is
    never evaluated (kept here for parity with the audit harness anyway).
    """
    mid = (taps - 1) * 0.5
    h: list[float] = []
    se = 0.0
    so = 0.0
    for i in range(taps):
        t = i - mid
        value = 2.0 * fc if t == 0.0 else math.sin(2.0 * math.pi * fc * t) / (math.pi * t)
        value *= 0.54 - 0.46 * math.cos(2.0 * math.pi * i / (taps - 1))
        h.append(value)
        if i & 1:
            so += value
        else:
            se += value
    for i in range(taps):
        h[i] /= so if i & 1 else se
    return h


def _rbj_shelf(db: float, f0: float, srate: float, low: bool) -> tuple[float, float, float, float, float]:
    """RBJ shelf biquad (Q = 1/sqrt(2)) -> (b0, b1, b2, a1, a2).

    Transposed direct form II update (as in the .eel):
        y  = b0*x + s1
        s1 = b1*x - a1*y + s2
        s2 = b2*x - a2*y
    """
    A = math.exp(db * DB_TO_LIN / 2.0)
    w0 = 2.0 * math.pi * f0 / srate
    cw, sw = math.cos(w0), math.sin(w0)
    al = sw * _SQRT2_INV
    sqA = math.sqrt(A)
    if low:
        a0 = (A + 1) + (A - 1) * cw + 2 * sqA * al
        b0 = A * ((A + 1) - (A - 1) * cw + 2 * sqA * al) / a0
        b1 = 2 * A * ((A - 1) - (A + 1) * cw) / a0
        b2 = A * ((A + 1) - (A - 1) * cw - 2 * sqA * al) / a0
        a1 = -2 * ((A - 1) + (A + 1) * cw) / a0
        a2 = ((A + 1) + (A - 1) * cw - 2 * sqA * al) / a0
    else:
        a0 = (A + 1) - (A - 1) * cw + 2 * sqA * al
        b0 = A * ((A + 1) + (A - 1) * cw + 2 * sqA * al) / a0
        b1 = -2 * A * ((A - 1) + (A + 1) * cw) / a0
        b2 = A * ((A + 1) + (A - 1) * cw - 2 * sqA * al) / a0
        a1 = 2 * ((A - 1) - (A + 1) * cw) / a0
        a2 = ((A + 1) + (A - 1) * cw - 2 * sqA * al) / a0
    return b0, b1, b2, a1, a2


def _drive_site(
    u: float,
    drv_glue: float,
    even_cur: float,
    mode: int,
    dcm: list[float],
    tsm: list[float],
    xfp: list[float],
    dc_r: float,
    tb: tuple[float, float, float],
    ta: tuple[float, float],
    xfy: float,
) -> float:
    """One saturator site: bias -> core -> bias cancel -> DC block -> treble
    shelf -> transformer one-pole -> soft ceiling.

    `dcm`/`tsm`/`xfp` are the per-channel state lists (shared by the even and
    odd phases of a channel, exactly as in the .eel's dcm1[ch] arrays), so
    the call order matters: left even, left odd, right even, right odd.
    """
    b = even_cur * 0.35
    v = u * drv_glue + b
    au = abs(v)
    if mode == 0:  # polysoft
        if au > 1.0:
            sat = 0.6666666666666666 if v > 0.0 else -0.6666666666666666
        else:
            sat = v - v * v * v * 0.3333333333333333
    elif mode == 1:  # foldback
        if au > 1.0:
            fw = 1.0 - abs((au % 2.0) - 1.0)
            sat = fw if v > 0.0 else -fw
        else:
            sat = v
    elif mode == 2:  # asymmetric
        sat = v / (1.0 + 0.3 * v) if v > 0.0 else v / (1.0 - 0.6 * v)
    else:  # bitcrush
        cb = 3 + int(math.floor(even_cur * 8.0))
        csc = 2.0 ** cb
        sat = math.floor(v * csc + 0.5) / csc
    sat = sat - b + b * b * b * 0.3333333333333333

    xin = sat - dcm[0] + dc_r * dcm[1]
    dcm[0] = sat
    dcm[1] = xin
    sat = tb[0] * xin + tsm[0]
    tsm[0] = tb[1] * xin - ta[0] * sat + tsm[1]
    tsm[1] = tb[2] * xin - ta[1] * sat
    sat = xfy * xin + (1.0 - xfy) * xfp[0]
    xfp[0] = sat
    ar = abs(sat)
    if ar > 0.9:
        ex = (ar - 0.9) / (1.0 + (ar - 0.9))
        sat = 0.9 + 0.1 * ex if sat > 0.0 else -0.9 - 0.1 * ex
    return sat


class SoloConsole:
    """Python port of dsp/soloconsole/soloconsole.eel v0.4.0.

    Params mirror the eleven sliders; defaults match the declared slider
    defaults. `os` selects 2x oversampling (default, slider7=2) or 1x.
    """

    STYLE_NAMES = ("polysoft", "foldback", "asymmetric", "bitcrush")
    OS_TAPS = 32
    PPH = 16
    DLY_SZ = 64
    OS_DLY = 15

    def __init__(
        self,
        srate: float,
        *,
        input_db: float = 0.0,
        drive_db: float = 6.0,
        even_pct: float = 25.0,
        bass_db: float = 0.0,
        treble_db: float = 0.0,
        output_db: float = 0.0,
        os: int = 2,
        mix_pct: float = 100.0,
        style: int = 0,
        glue: int = 0,
        glue_amount: float = 50.0,
    ) -> None:
        sr = float(srate)
        self.srate = sr
        self.mode = style
        self.glue_act = 1 if glue else 0
        self.os_active = 1 if os == 2 else 0

        # halfband + polyphase split (he = even taps, ho = odd taps)
        h = design_halfband(self.OS_TAPS)
        self.he = h[0::2]
        self.ho = h[1::2]
        self.hd = [v * 0.5 for v in h]

        # smoothing / rate constants
        self.p_sm = 1.0 - math.exp(-1.0 / (sr * 0.01))
        self.dcbR = math.exp(-2.0 * math.pi * 5.0 / sr)
        self.dcbR2 = math.exp(-2.0 * math.pi * 5.0 / (sr * 2.0))
        self.xfy1 = 1.0 - math.exp(-2.0 * math.pi * 16000.0 / sr)
        self.xfy2 = 1.0 - math.exp(-2.0 * math.pi * 16000.0 / (sr * 2.0))
        self.dsign = 1.0
        self.guard = 1e-20

        # targets start equal to current values -> no startup ramp
        self.inp_tgt = math.exp(input_db * DB_TO_LIN)
        self.drv_tgt = math.exp(drive_db * DB_TO_LIN)
        self.even_tgt = even_pct / 100.0
        self.out_tgt = math.exp(output_db * DB_TO_LIN)
        self.mix_tgt = mix_pct / 100.0
        self.inp_cur = self.inp_tgt
        self.drv_cur = self.drv_tgt
        self.even_cur = self.even_tgt
        self.out_cur = self.out_tgt
        self.mix_cur = self.mix_tgt

        # RBJ shelves: bass (pre-drive, f0=250), treble (post-drive, f0=6k, both rates)
        self.bb0, self.bb1, self.bb2, self.ba1, self.ba2 = _rbj_shelf(bass_db, 250.0, sr, low=True)
        b0t, b1t, b2t, a1t, a2t = _rbj_shelf(treble_db, 6000.0, sr, low=False)
        self.tb = (b0t, b1t, b2t)   # 1x treble (b0, b1, b2)
        self.ta = (a1t, a2t)        # 1x treble (a1, a2)
        b0t2, b1t2, b2t2, a1t2, a2t2 = _rbj_shelf(treble_db, 6000.0, sr * 2.0, low=False)
        self.tb2 = (b0t2, b1t2, b2t2)  # 2x treble
        self.ta2 = (a1t2, a2t2)

        # glue (envelope follower)
        self.gEnv = 0.0
        self.gRef = 0.0
        self.gEnvQ = 0.0
        self.glue = 1.0
        self.glueTgt = 1.0
        self.gGlAmt = max(0.0, min(1.0, glue_amount / 100.0))
        self.pEnvA = 1.0 - math.exp(-1.0 / (sr * 0.006))
        self.pEnvR = 1.0 - math.exp(-1.0 / (sr * 0.14))
        self.pRef = 1.0 - math.exp(-1.0 / (sr * 0.35))
        self.pGlue = 1.0 - math.exp(-1.0 / (sr * 0.002))
        self.gGlQuant = 1.025

        # zeroed state (mirrors the @init MEM wipe)
        self.ih0 = [0.0] * self.PPH
        self.ih1 = [0.0] * self.PPH
        self.dh0 = [0.0] * self.OS_TAPS
        self.dh1 = [0.0] * self.OS_TAPS
        self.dhist0 = [0.0] * self.DLY_SZ
        self.dhist1 = [0.0] * self.DLY_SZ
        self.bsm1 = [0.0, 0.0]
        self.bsm2 = [0.0, 0.0]
        self.tsmL = [0.0, 0.0]
        self.tsmR = [0.0, 0.0]
        self.xfpL = [0.0]
        self.xfpR = [0.0]
        self.dcmL = [0.0, 0.0]
        self.dcmR = [0.0, 0.0]
        self.ipos0 = 0
        self.ipos1 = 0
        self.dpos0 = 0
        self.dpos1 = 0
        self.dpos = 0

    # ------------------------------------------------------------ core ----

    def _step_common(self, in0: float, in1: float) -> tuple[float, float]:
        """Denormal guard, param smoothing, input gain, bass shelf, glue.

        Mirrors @sample up to the OS branch; returns the post-bass-shelf
        signal (y0, y1).
        """
        self.dsign = -self.dsign
        in0 += self.guard * self.dsign
        in1 += self.guard * self.dsign
        if in0 != in0 or abs(in0) > 100.0:
            in0 = 0.0
        if in1 != in1 or abs(in1) > 100.0:
            in1 = 0.0

        self.inp_cur += (self.inp_tgt - self.inp_cur) * self.p_sm
        self.drv_cur += (self.drv_tgt - self.drv_cur) * self.p_sm
        self.even_cur += (self.even_tgt - self.even_cur) * self.p_sm
        self.mix_cur += (self.mix_tgt - self.mix_cur) * self.p_sm
        self.out_cur += (self.out_tgt - self.out_cur) * self.p_sm

        x0 = in0 * self.inp_cur
        x1 = in1 * self.inp_cur

        y0 = self.bb0 * x0 + self.bsm1[0]
        self.bsm1[0] = self.bb1 * x0 - self.ba1 * y0 + self.bsm2[0]
        self.bsm2[0] = self.bb2 * x0 - self.ba2 * y0
        y1 = self.bb0 * x1 + self.bsm1[1]
        self.bsm1[1] = self.bb1 * x1 - self.ba1 * y1 + self.bsm2[1]
        self.bsm2[1] = self.bb2 * x1 - self.ba2 * y1

        gE2 = abs(y0) if abs(y0) > abs(y1) else abs(y1)
        if gE2 > self.gEnv:
            self.gEnv += (gE2 - self.gEnv) * self.pEnvA
        else:
            self.gEnv += (gE2 - self.gEnv) * self.pEnvR
        self.gRef += (self.gEnv - self.gRef) * self.pRef
        if self.glue_act:
            if self.gEnv < 1e-6:
                self.glue = 1.0
            else:
                if self.gEnv > self.gEnvQ * self.gGlQuant or self.gEnv < self.gEnvQ / self.gGlQuant:
                    self.gEnvQ = self.gEnv
                    r = self.gRef / self.gEnv
                    if r > 4.0:
                        r = 4.0
                    if r < 0.25:
                        r = 0.25
                    self.glueTgt = r ** self.gGlAmt
                self.glue += (self.glueTgt - self.glue) * self.pGlue
        else:
            self.glue = 1.0
        return y0, y1

    def _step_1x(self, in0: float, in1: float) -> tuple[float, float]:
        y0, y1 = self._step_common(in0, in1)
        drv_glue = self.drv_cur * self.glue
        wet0 = _drive_site(y0, drv_glue, self.even_cur, self.mode,
                           self.dcmL, self.tsmL, self.xfpL,
                           self.dcbR, self.tb, self.ta, self.xfy1)
        wet1 = _drive_site(y1, drv_glue, self.even_cur, self.mode,
                           self.dcmR, self.tsmR, self.xfpR,
                           self.dcbR, self.tb, self.ta, self.xfy1)
        dry0, dry1 = y0, y1
        wet0 *= self.out_cur
        wet1 *= self.out_cur
        return dry0 + self.mix_cur * (wet0 - dry0), dry1 + self.mix_cur * (wet1 - dry1)

    def _step_os(self, in0: float, in1: float) -> tuple[float, float]:
        y0, y1 = self._step_common(in0, in1)

        # ---- upsample left (fused polyphase over the 16-sample ring) ----
        ring = self.ih0
        pos = self.ipos0
        ring[pos] = y0
        acc = 0.0
        ai = pos
        for k in range(self.PPH):
            acc += self.he[k] * ring[ai]
            ai = (ai - 1) & 15
        l0e = acc
        acc = 0.0
        ai = pos
        for k in range(self.PPH):
            acc += self.ho[k] * ring[ai]
            ai = (ai - 1) & 15
        l0o = acc
        self.ipos0 = (pos + 1) & 15

        # ---- upsample right ----
        ring = self.ih1
        pos = self.ipos1
        ring[pos] = y1
        acc = 0.0
        ai = pos
        for k in range(self.PPH):
            acc += self.he[k] * ring[ai]
            ai = (ai - 1) & 15
        l1e = acc
        acc = 0.0
        ai = pos
        for k in range(self.PPH):
            acc += self.ho[k] * ring[ai]
            ai = (ai - 1) & 15
        l1o = acc
        self.ipos1 = (pos + 1) & 15

        # ---- drive, shared per-channel state, phase order L-e, L-o, R-e, R-o ----
        drv_glue = self.drv_cur * self.glue
        w0e = _drive_site(l0e, drv_glue, self.even_cur, self.mode,
                          self.dcmL, self.tsmL, self.xfpL,
                          self.dcbR2, self.tb2, self.ta2, self.xfy2)
        w0o = _drive_site(l0o, drv_glue, self.even_cur, self.mode,
                          self.dcmL, self.tsmL, self.xfpL,
                          self.dcbR2, self.tb2, self.ta2, self.xfy2)
        w1e = _drive_site(l1e, drv_glue, self.even_cur, self.mode,
                          self.dcmR, self.tsmR, self.xfpR,
                          self.dcbR2, self.tb2, self.ta2, self.xfy2)
        w1o = _drive_site(l1o, drv_glue, self.even_cur, self.mode,
                          self.dcmR, self.tsmR, self.xfpR,
                          self.dcbR2, self.tb2, self.ta2, self.xfy2)

        # ---- decimate left (causal FIR from the newest odd sample) ----
        ring = self.dh0
        pos = self.dpos0
        ring[pos] = w0e
        ring[(pos + 1) & 31] = w0o
        self.dpos0 = (pos + 2) & 31
        ai = (pos + 1) & 31
        acc = 0.0
        for k in range(self.OS_TAPS):
            acc += self.hd[k] * ring[ai]
            ai = (ai - 1) & 31
        wet0 = acc

        # ---- decimate right ----
        ring = self.dh1
        pos = self.dpos1
        ring[pos] = w1e
        ring[(pos + 1) & 31] = w1o
        self.dpos1 = (pos + 2) & 31
        ai = (pos + 1) & 31
        acc = 0.0
        for k in range(self.OS_TAPS):
            acc += self.hd[k] * ring[ai]
            ai = (ai - 1) & 31
        wet1 = acc

        # ---- dry path with 15-sample latency match ----
        self.dhist0[self.dpos] = y0
        self.dhist1[self.dpos] = y1
        dry0 = self.dhist0[(self.dpos + (self.DLY_SZ - self.OS_DLY)) & 63]
        dry1 = self.dhist1[(self.dpos + (self.DLY_SZ - self.OS_DLY)) & 63]
        self.dpos = (self.dpos + 1) & 63

        wet0 *= self.out_cur
        wet1 *= self.out_cur
        return dry0 + self.mix_cur * (wet0 - dry0), dry1 + self.mix_cur * (wet1 - dry1)

    # ---------------------------------------------------------- public ----

    def process(self, left: list[float], right: list[float] | None = None) -> tuple[list[float], list[float]]:
        """Render `left` (and `right`, if given) through the model.

        Returns (out_l, out_r). With mono input, pass right=None — the right
        channel is then processed as silence (as a mono stream through the
        engine would be) and its output is returned anyway.
        """
        if right is None:
            right = [0.0] * len(left)
        if len(left) != len(right):
            raise ValueError("left and right channels must be equal length")
        n = len(left)
        out0 = [0.0] * n
        out1 = [0.0] * n
        step = self._step_os if self.os_active else self._step_1x
        for i in range(n):
            out0[i], out1[i] = step(left[i], right[i])
        return out0, out1


# ---------------------------------------------------------------- dragon ----
# This is a line-by-line Python port of dsp/dragon/dragon.eel v1.0.0.
# Keep this model independent of tools/audit_dragon.py: the audit is a
# validator, while this module is the render-time implementation.
DRAGON_DB2L = 0.11512925464970228
DRAGON_WF_BASE = 12.0
DRAGON_WF_SIZE = 64
DRAGON_XTK = 0.001
DRAGON_LIMIT_T = 0.891
DRAGON_LIMIT_K = 9.174311926605505
DRAGON_CLAMP = 0.99999


def _dragon_hishelf(f: float, db: float, slope: float, fs: float) -> tuple[float, ...]:
    A = 10.0 ** (db / 40.0)
    w0 = 2.0 * math.pi * f / fs
    cw = math.cos(w0)
    sA = math.sqrt(A)
    alpha = math.sin(w0) / 2.0 * math.sqrt((A + 1.0 / A) * (1.0 / slope - 1.0) + 2.0)
    beta = 2.0 * sA * alpha
    a0i = 1.0 / ((A + 1.0) - (A - 1.0) * cw + beta)
    return (
        A * ((A + 1.0) + (A - 1.0) * cw + beta) * a0i,
        -2.0 * A * ((A - 1.0) + (A + 1.0) * cw) * a0i,
        A * ((A + 1.0) + (A - 1.0) * cw - beta) * a0i,
        2.0 * ((A - 1.0) - (A + 1.0) * cw) * a0i,
        ((A + 1.0) - (A - 1.0) * cw - beta) * a0i,
    )


def _dragon_lowshelf(f: float, db: float, slope: float, fs: float) -> tuple[float, ...]:
    A = 10.0 ** (db / 40.0)
    w0 = 2.0 * math.pi * f / fs
    cw = math.cos(w0)
    sA = math.sqrt(A)
    alpha = math.sin(w0) / 2.0 * math.sqrt((A + 1.0 / A) * (1.0 / slope - 1.0) + 2.0)
    beta = 2.0 * sA * alpha
    a0i = 1.0 / ((A + 1.0) + (A - 1.0) * cw + beta)
    return (
        A * ((A + 1.0) - (A - 1.0) * cw + beta) * a0i,
        2.0 * A * ((A - 1.0) - (A + 1.0) * cw) * a0i,
        A * ((A + 1.0) - (A - 1.0) * cw - beta) * a0i,
        -2.0 * ((A - 1.0) + (A + 1.0) * cw) * a0i,
        ((A + 1.0) + (A - 1.0) * cw - beta) * a0i,
    )


def _dragon_peak(f: float, q: float, db: float, fs: float) -> tuple[float, ...]:
    A = 10.0 ** (db / 40.0)
    w0 = 2.0 * math.pi * f / fs
    cw = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    a0i = 1.0 / (1.0 + alpha / A)
    return (
        (1.0 + alpha * A) * a0i, -2.0 * cw * a0i,
        (1.0 - alpha * A) * a0i, -2.0 * cw * a0i,
        (1.0 - alpha / A) * a0i,
    )


class _DragonBiquad:
    def __init__(self, coeffs: tuple[float, ...]) -> None:
        self.b0, self.b1, self.b2, self.a1, self.a2 = coeffs
        self.x1 = self.x2 = self.y1 = self.y2 = 0.0

    def process(self, x: float) -> float:
        y = (self.b0 * x + self.b1 * self.x1 + self.b2 * self.x2
             - self.a1 * self.y1 - self.a2 * self.y2)
        self.x2, self.x1 = self.x1, x
        self.y2, self.y1 = self.y1, y
        return y


class _DragonOnePole:
    def __init__(self, a: float) -> None:
        self.a = a
        self.y = 0.0

    def process(self, x: float) -> float:
        self.y += self.a * (x - self.y)
        return self.y


class _DragonDcBlock:
    def __init__(self, r: float) -> None:
        self.r = r
        self.xm1 = self.ym1 = 0.0

    def process(self, x: float) -> float:
        y = x - self.xm1 + self.r * self.ym1
        self.xm1, self.ym1 = x, y
        return y


class Dragon:
    """Python render model for DRAGON v1.0.0 Absolute Lab Calibration."""

    def __init__(
        self, srate: float, *, drive: float = 3.0, bias: float = 3.0,
        comp: float = 2.0, wf: float = 1.0, bump: float = 1.0,
        rolloff: float = 3.5, hiss: float = -82.0, trim: float = 0.0,
    ) -> None:
        self.fs = float(srate)
        self.t_drive, self.t_bias = drive, bias
        self.t_comp, self.t_wf = comp, wf
        self.t_hiss, self.t_trim = hiss, trim
        self.drive_s, self.bias_s = drive, bias
        self.comp_s, self.wf_s = comp, wf
        self.hiss_s, self.trim_s = hiss, trim
        self.sm_a = 1.0 - math.exp(-1.0 / (0.012 * self.fs))
        self.ca = math.exp(-1.0 / (0.004 * self.fs))
        self.cr = math.exp(-1.0 / (0.090 * self.fs))
        self.dcr = math.exp(-2.0 * math.pi * 7.0 / self.fs)
        self.aaa = 1.0 - math.exp(-2.0 * math.pi * 18000.0 / self.fs)
        self.hp90a = 1.0 - math.exp(-2.0 * math.pi * 90.0 / self.fs)
        self.lp38a = 1.0 - math.exp(-2.0 * math.pi * 3800.0 / self.fs)
        self.lp90a = 1.0 - math.exp(-2.0 * math.pi * 9000.0 / self.fs)
        self.wanda = 1.0 - math.exp(-2.0 * math.pi * 0.2 / self.fs)

        self.kw = 2.0 * math.cos(2.0 * math.pi / self.fs)
        self.km = 2.0 * math.cos(2.0 * math.pi * 4.0 / self.fs)
        self.kf = 2.0 * math.cos(2.0 * math.pi * 8.5 / self.fs)
        self.awc = 0.00010 / (2.0 * math.pi) * self.fs
        self.amc = 0.00012 / (2.0 * math.pi * 4.0) * self.fs
        self.afc = 0.00007 / (2.0 * math.pi * 8.5) * self.fs
        self.w_s1, self.w_s2 = -math.sin(2.0 * math.pi / self.fs), -math.sin(4.0 * math.pi / self.fs)
        self.w_c1, self.w_c2 = math.cos(2.0 * math.pi / self.fs), math.cos(4.0 * math.pi / self.fs)
        self.m_s1, self.m_s2 = -math.sin(8.0 * math.pi / self.fs), -math.sin(16.0 * math.pi / self.fs)
        self.m_c1, self.m_c2 = math.cos(8.0 * math.pi / self.fs), math.cos(16.0 * math.pi / self.fs)
        self.f_s1, self.f_s2 = -math.sin(17.0 * math.pi / self.fs), -math.sin(34.0 * math.pi / self.fs)
        self.f_c1, self.f_c2 = math.cos(17.0 * math.pi / self.fs), math.cos(34.0 * math.pi / self.fs)
        self.agc_ctr = self.wp = 0
        self.wander = 0.0

        em = _dragon_hishelf(3183.0, 3.5, 0.9, self.fs)
        de = _dragon_hishelf(3183.0, -3.5, 0.9, self.fs)
        iec = _dragon_hishelf(2273.6, -4.0, 0.707, self.fs)
        lt = _dragon_lowshelf(50.0, 1.0, 0.9, self.fs)
        hb = _dragon_peak(50.0, 0.95, bump, self.fs)
        hf = _dragon_hishelf(14000.0, -rolloff, 0.8, self.fs)
        self.chains = {}
        for ch in (0, 1):
            self.chains[ch] = {
                "dc1": _DragonDcBlock(self.dcr), "em": _DragonBiquad(em),
                "aa1": _DragonOnePole(self.aaa), "aa2": _DragonOnePole(self.aaa),
                "dm": _DragonOnePole(0.0), "de": _DragonBiquad(de),
                "iec": _DragonBiquad(iec), "hb": _DragonBiquad(hb),
                "lt": _DragonBiquad(lt), "hf": _DragonBiquad(hf),
                "hp": _DragonOnePole(self.hp90a), "h1": _DragonOnePole(self.lp38a),
                "h2": _DragonOnePole(self.lp90a), "dc2": _DragonDcBlock(self.dcr),
            }
        self.mem = [0.0] * (2 * DRAGON_WF_SIZE)
        self.env = self.dl_L = self.dl_R = 0.0
        self.hiss_l = self.hiss_r = 0.0
        self.rng_state = 0x2545F4914F6CDD1D & 0xFFFFFFFFFFFFFFFF

    def _rand(self) -> float:
        self.rng_state ^= (self.rng_state << 13) & 0xFFFFFFFFFFFFFFFF
        self.rng_state ^= self.rng_state >> 7
        self.rng_state ^= (self.rng_state << 17) & 0xFFFFFFFFFFFFFFFF
        return (self.rng_state & 0xFFFFFFFF) / 0xFFFFFFFF

    def _agc(self) -> None:
        for name in ("w", "m", "f"):
            s1, c1 = getattr(self, name + "_s1"), getattr(self, name + "_c1")
            amp = math.sqrt(s1 * s1 + c1 * c1)
            if amp > 1e-6:
                scale = 1.0 / amp
                setattr(self, name + "_s1", s1 * scale)
                setattr(self, name + "_s2", getattr(self, name + "_s2") * scale)
                setattr(self, name + "_c1", c1 * scale)
                setattr(self, name + "_c2", getattr(self, name + "_c2") * scale)

    def _channel(self, ch: int, x: float, drive_lin: float, makeup: float,
                 asym: float, gcomp: float, da: float, hiss_gain: float,
                 trim_lin: float, noise: float) -> float:
        c = self.chains[ch]
        c["dm"].a = da
        x = c["dc1"].process(x)
        x = c["em"].process(x)
        x = c["aa2"].process(c["aa1"].process(x))
        x *= gcomp
        v = math.tanh(x * drive_lin)
        x = (v + asym * v * v) * makeup
        x = c["dm"].process(x)
        if ch == 0:
            self.mem[self.wp] = x
            x = self.dl_L + DRAGON_XTK * self.dl_R
        else:
            self.mem[DRAGON_WF_SIZE + self.wp] = x
            x = self.dl_R + DRAGON_XTK * self.dl_L
        for key in ("de", "iec", "hb", "lt", "hf"):
            x = c[key].process(x)
        hn = noise - c["hp"].process(noise)
        hn = c["h1"].process(hn)
        hn = c["h2"].process(hn)
        x = c["dc2"].process((x + hn * hiss_gain) * trim_lin)
        ax = abs(x)
        if ax > DRAGON_LIMIT_T:
            limited = DRAGON_LIMIT_T + (1.0 - DRAGON_LIMIT_T) * math.tanh((ax - DRAGON_LIMIT_T) * DRAGON_LIMIT_K)
            x = limited if x > 0.0 else -limited
        return max(-DRAGON_CLAMP, min(DRAGON_CLAMP, x))

    def _sample(self, in_l: float, in_r: float) -> tuple[float, float]:
        self.drive_s += (self.t_drive - self.drive_s) * self.sm_a
        self.bias_s += (self.t_bias - self.bias_s) * self.sm_a
        self.comp_s += (self.t_comp - self.comp_s) * self.sm_a
        self.wf_s += (self.t_wf - self.wf_s) * self.sm_a
        self.hiss_s += (self.t_hiss - self.hiss_s) * self.sm_a
        self.trim_s += (self.t_trim - self.trim_s) * self.sm_a
        drive_lin = math.exp(self.drive_s * DRAGON_DB2L)
        makeup = 1.0 / (1.0 + 0.18 * max(0.0, drive_lin - 1.0))
        asym = 0.004 + self.bias_s * 0.010
        ein = max(abs(in_l), abs(in_r)) * drive_lin
        if ein >= self.env:
            self.env = self.ca * self.env + (1.0 - self.ca) * ein
        else:
            self.env = self.cr * self.env + (1.0 - self.cr) * ein
        env_n = min(1.6, self.env * 2.0)
        gr = self.comp_s * env_n * env_n / (1.0 + env_n * env_n)
        gcomp = math.exp(-gr * DRAGON_DB2L)
        dfc = max(7000.0, 30000.0 / (1.0 + 3.0 * env_n))
        da = 1.0 - math.exp(-2.0 * math.pi * dfc / self.fs)

        wn = self.kw * self.w_s1 - self.w_s2; self.w_s2, self.w_s1 = self.w_s1, wn
        cn = self.kw * self.w_c1 - self.w_c2; self.w_c2, self.w_c1 = self.w_c1, cn
        mn = self.km * self.m_s1 - self.m_s2; self.m_s2, self.m_s1 = self.m_s1, mn
        cq = self.km * self.m_c1 - self.m_c2; self.m_c2, self.m_c1 = self.m_c1, cq
        fn = self.kf * self.f_s1 - self.f_s2; self.f_s2, self.f_s1 = self.f_s1, fn
        qn = self.kf * self.f_c1 - self.f_c2; self.f_c2, self.f_c1 = self.f_c1, qn
        self.agc_ctr += 1
        if self.agc_ctr >= 512:
            self._agc(); self.agc_ctr = 0
        off = DRAGON_WF_BASE + self.wf_s * (self.awc * wn + self.amc * mn + self.afc * fn)
        self.last_off = off
        nz_l = (self._rand() + self._rand() - 2.0) * 0.5
        nz_r = (self._rand() + self._rand() - 2.0) * 0.5
        self.hiss_l, self.hiss_r = nz_l, nz_r
        self.wander += self.wanda * (nz_l - self.wander)
        hiss_gain = math.exp((self.hiss_s - 0.15 * self.bias_s) * DRAGON_DB2L) * (1.0 + 0.1 * self.wander)
        trim_lin = math.exp(self.trim_s * DRAGON_DB2L)
        rr = self.wp - off + DRAGON_WF_SIZE
        i0 = int(math.floor(rr)) & (DRAGON_WF_SIZE - 1)
        fr = rr - math.floor(rr)
        self.dl_L = self.mem[i0] * (1.0 - fr) + self.mem[(i0 + 1) & 63] * fr
        self.dl_R = self.mem[64 + i0] * (1.0 - fr) + self.mem[64 + ((i0 + 1) & 63)] * fr
        out_l = self._channel(0, in_l, drive_lin, makeup, asym, gcomp, da, hiss_gain, trim_lin, nz_l)
        out_r = self._channel(1, in_r, drive_lin, makeup, asym, gcomp, da, hiss_gain, trim_lin, nz_r)
        self.wp = (self.wp + 1) & 63
        return out_l, out_r

    def process(self, left: list[float], right: list[float] | None = None) -> tuple[list[float], list[float]]:
        if right is None:
            right = [0.0] * len(left)
        if len(left) != len(right):
            raise ValueError("left and right channels must be equal length")
        out_l, out_r = [], []
        for x, y in zip(left, right):
            a, b = self._sample(x, y)
            out_l.append(a); out_r.append(b)
        return out_l, out_r


# ------------------------------------------------------------ stillroom ----
# This is a line-by-line Python port of dsp/stillroom/stillroom.eel v0.1.0.
# Keep it independent of tools/audit_stillroom.py: the audit is a validator,
# while this class is the render-time implementation.
STILLROOM_ER_SIZE = 8192
STILLROOM_ER_MASK = STILLROOM_ER_SIZE - 1
STILLROOM_AP_SIZE = 1024
STILLROOM_AP_MASK = STILLROOM_AP_SIZE - 1
STILLROOM_WET_CAP = 0.35


def _stillroom_hermite(buf: list[float], wp: int, delay: float,
                       size: int, mask: int) -> float:
    delay = max(4.0, min(mask - 3.0, delay))
    rp = wp - delay
    if rp < 0.0:
        rp += size
    i0 = int(rp)
    frac = rp - i0
    im1 = (i0 + mask) & mask
    i1 = (i0 + 1) & mask
    i2 = (i0 + 2) & mask
    y0, y1 = buf[im1], buf[i0]
    y2, y3 = buf[i1], buf[i2]
    c0 = y1
    c1 = 0.5 * (y2 - y0)
    c2 = y0 - 2.5 * y1 + 2.0 * y2 - 0.5 * y3
    c3 = 0.5 * (y3 - y0) + 1.5 * (y1 - y2)
    return c0 + frac * (c1 + frac * (c2 + frac * c3))


class Stillroom:
    """Python render model for STILLROOM v0.1.0 Nearfield Depth."""

    ER_DELAYS_MS = (0.0019, 0.0043, 0.0079, 0.0127, 0.0188, 0.0266)
    ER_WEIGHTS = (0.31, -0.25, 0.20, -0.17, 0.13, -0.10)
    AP_DELAYS_MS = (0.00065, 0.00100, 0.00150, 0.00220, 0.00320)
    AP_FB_BASE = (0.46, 0.49, 0.52, 0.55, 0.58)
    DAMP_RATIO = 0.70

    def __init__(self, srate: float, *, space: float = 42.0,
                 depth: float = 36.0, wet: float = 24.0,
                 tone: float = 56.0) -> None:
        self.fs = float(srate)
        space = max(0.0, min(100.0, space))
        depth = max(0.0, min(100.0, depth))
        wet = max(0.0, min(100.0, wet))
        tone = max(0.0, min(100.0, tone))
        sp, dp, wp, tp = space * 0.01, depth * 0.01, wet * 0.01, tone * 0.01

        self.space_t = 0.55 + 0.45 * sp
        self.depth_t = dp
        self.wet_t = min(STILLROOM_WET_CAP, STILLROOM_WET_CAP * math.sqrt(wp))
        self.tone_t = tp
        self.field_t = 0.55 + 0.45 * dp
        self.diffuse_t = 0.25 + 0.15 * dp
        self.early_t = 1.0 - self.diffuse_t
        air_hz = (2200.0 + 14000.0 * tp) * (1.0 - 0.55 * dp)
        air_hz = max(800.0, min(16000.0, air_hz))
        self.air_t = 1.0 - math.exp(-2.0 * math.pi * air_hz / self.fs)
        self.er_delays = [ms * self.fs * self.space_t for ms in self.ER_DELAYS_MS]
        ap_scale = 0.85 + 0.30 * sp
        self.ap_delays = [ms * self.fs * ap_scale for ms in self.AP_DELAYS_MS]
        self.ap_fb = [min(0.62, base + 0.04 * dp) for base in self.AP_FB_BASE]
        self.p_sm = 1.0 - math.exp(-1.0 / (self.fs * 0.015))

        self.space_c, self.depth_c = self.space_t, self.depth_t
        self.wet_c, self.tone_c = self.wet_t, self.tone_t
        self.field_c, self.diffuse_c = self.field_t, self.diffuse_t
        self.early_c, self.air_c = self.early_t, self.air_t
        self.er_c, self.ap_c = list(self.er_delays), list(self.ap_delays)
        self.fb_c = list(self.ap_fb)
        self.er = [0.0] * STILLROOM_ER_SIZE
        self.aps = [[0.0] * STILLROOM_AP_SIZE for _ in range(5)]
        self.er_wp = 0
        self.ap_wp = [0, 0, 0, 0, 0]
        self.denormal_sign = 1.0
        self.air_state = 0.0
        self.ap_damp = [0.0] * 5

    def _sample(self, in_l: float, in_r: float) -> tuple[float, float]:
        self.denormal_sign = -self.denormal_sign
        in_l += 1e-20 * self.denormal_sign
        in_r += 1e-20 * self.denormal_sign
        if in_l != in_l or abs(in_l) > 100.0:
            in_l = 0.0
        if in_r != in_r or abs(in_r) > 100.0:
            in_r = 0.0

        for name in ("space", "depth", "wet", "tone", "field", "diffuse", "early", "air"):
            current = getattr(self, name + "_c")
            target = getattr(self, name + "_t")
            setattr(self, name + "_c", current + (target - current) * self.p_sm)
        for i in range(6):
            self.er_c[i] += (self.er_delays[i] - self.er_c[i]) * self.p_sm
        for i in range(5):
            self.ap_c[i] += (self.ap_delays[i] - self.ap_c[i]) * self.p_sm
            self.fb_c[i] += (self.ap_fb[i] - self.fb_c[i]) * self.p_sm

        mid = 0.5 * (in_l + in_r)
        side = 0.5 * (in_l - in_r)
        self.er[self.er_wp] = mid + 0.15 * side
        early = sum(weight * _stillroom_hermite(
            self.er, self.er_wp, delay, STILLROOM_ER_SIZE, STILLROOM_ER_MASK
        ) for weight, delay in zip(self.ER_WEIGHTS, self.er_c))
        self.er_wp = (self.er_wp + 1) & STILLROOM_ER_MASK
        self.air_state += self.air_c * (early - self.air_state)
        early_air = self.air_state

        damp_c = self.air_c * self.DAMP_RATIO
        ap_out = early_air
        for i in range(5):
            delayed = _stillroom_hermite(
                self.aps[i], self.ap_wp[i], self.ap_c[i],
                STILLROOM_AP_SIZE, STILLROOM_AP_MASK,
            )
            self.ap_damp[i] += damp_c * (delayed - self.ap_damp[i])
            ap_in = ap_out
            ap_out = self.ap_damp[i] - self.fb_c[i] * ap_in
            self.aps[i][self.ap_wp[i]] = ap_in + self.fb_c[i] * ap_out
            self.ap_wp[i] = (self.ap_wp[i] + 1) & STILLROOM_AP_MASK

        spatial_side = self.wet_c * self.field_c * (
            self.early_c * early_air + self.diffuse_c * ap_out
        )
        if spatial_side != spatial_side:
            spatial_side = 0.0
        return mid + side + spatial_side, mid - side - spatial_side

    def process(self, left: list[float], right: list[float] | None = None) -> tuple[list[float], list[float]]:
        if right is None:
            right = [0.0] * len(left)
        if len(left) != len(right):
            raise ValueError("left and right channels must be equal length")
        out_l, out_r = [], []
        for x, y in zip(left, right):
            a, b = self._sample(x, y)
            out_l.append(a)
            out_r.append(b)
        return out_l, out_r


# ---------------------------------------------------------------- anima ----
# This is a line-by-line Python port of dsp/anima/anima.eel v1.0.2.
# Keep it independent of tools/audit_anima.py: the audit is a validator,
# while this class is the render-time implementation.
ANIMA_DB2L = 0.11512925464970228
ANIMA_DELAY_SIZE = 4096
ANIMA_DELAY_MASK = ANIMA_DELAY_SIZE - 1


class Anima:
    """Python render model for ANIMA v1.0.2 Vintage Harmonic Engine."""

    def __init__(self, srate: float) -> None:
        self.fs = float(srate)
        self.hp_coeff = 1.0 - math.exp(-2.0 * math.pi * 30.0 / self.fs)
        self.shelf_coeff = 1.0 - math.exp(-2.0 * math.pi * 120.0 / self.fs)
        self.tape_lp_coeff = 1.0 - math.exp(-2.0 * math.pi * 14000.0 / self.fs)
        self.tilt_coeff = 1.0 - math.exp(-2.0 * math.pi * 1000.0 / self.fs)
        self.dc_coeff = 1.0 - math.exp(-2.0 * math.pi * 5.0 / self.fs)
        self.drive_lin = math.exp(4.0 * ANIMA_DB2L)
        self.shelf_gain = math.exp(1.5 * ANIMA_DB2L) - 1.0
        self.side_gain = math.exp(0.7 * ANIMA_DB2L)
        self.out_gain = math.exp(-0.6 * ANIMA_DB2L)
        self.ceil_lin = math.exp(-0.3 * ANIMA_DB2L)
        self.auto_base_lin = math.exp(2.4 * ANIMA_DB2L)
        self.auto_makeup_max_lin = math.exp(3.0 * ANIMA_DB2L)
        self.auto_att_coeff = 1.0 - math.exp(-1.0 / (0.050 * self.fs))
        self.auto_rel_coeff = 1.0 - math.exp(-1.0 / (0.400 * self.fs))
        self.rel_fast = math.exp(-1.0 / (0.150 * self.fs))
        self.rel_slow = math.exp(-1.0 / (0.600 * self.fs))
        self.hist_coeff = 1.0 - math.exp(-1.0 / (0.200 * self.fs))
        self.lim_rel = math.exp(-1.0 / (0.080 * self.fs))
        self.base_delay = min(2.0 * 0.001 * self.fs, 1600.0)
        self.flutter_depth = min(0.35 * 0.001 * self.fs, 160.0)
        self.delay = [0.0] * (2 * ANIMA_DELAY_SIZE)
        self.wpos = 0
        self.lfo1_cos_inc = math.cos(2.0 * math.pi * 0.15 / self.fs)
        self.lfo1_sin_inc = math.sin(2.0 * math.pi * 0.15 / self.fs)
        self.lfo1_sin, self.lfo1_cos = 0.0, 1.0
        lfo2_hz = 0.23 * 1.7
        self.lfo2_cos_inc = math.cos(2.0 * math.pi * lfo2_hz / self.fs)
        self.lfo2_sin_inc = math.sin(2.0 * math.pi * lfo2_hz / self.fs)
        self.lfo2_sin, self.lfo2_cos = math.sin(1.3), math.cos(1.3)
        self.lfo_norm_count = 0
        self.hp_l = self.hp_r = 0.0
        self.shelf_l = self.shelf_r = 0.0
        self.tape_l = self.tape_r = 0.0
        self.tilt_l = self.tilt_r = 0.0
        self.dc_l = self.dc_r = 0.0
        self.env = self.history = 0.0
        self.auto_gain = self.auto_base_lin
        self.lim_gain = 1.0
        self.prev_l = self.prev_r = 0.0
        self.denormal_sign = 1.0
        self.last_delay = self.base_delay
        self.lfo_mag1 = self.lfo_mag2 = 1.0

    def _rotate_lfos(self) -> None:
        s = self.lfo1_sin * self.lfo1_cos_inc + self.lfo1_cos * self.lfo1_sin_inc
        c = self.lfo1_cos * self.lfo1_cos_inc - self.lfo1_sin * self.lfo1_sin_inc
        self.lfo1_sin, self.lfo1_cos = s, c
        s = self.lfo2_sin * self.lfo2_cos_inc + self.lfo2_cos * self.lfo2_sin_inc
        c = self.lfo2_cos * self.lfo2_cos_inc - self.lfo2_sin * self.lfo2_sin_inc
        self.lfo2_sin, self.lfo2_cos = s, c
        self.lfo_norm_count += 1
        if self.lfo_norm_count >= 48000:
            mag = math.hypot(self.lfo1_sin, self.lfo1_cos)
            if mag > 0.0:
                self.lfo1_sin /= mag; self.lfo1_cos /= mag
            mag = math.hypot(self.lfo2_sin, self.lfo2_cos)
            if mag > 0.0:
                self.lfo2_sin /= mag; self.lfo2_cos /= mag
            self.lfo_norm_count = 0

    @staticmethod
    def _hermite(buf: list[float], im1: int, i0: int, i1: int,
                 i2: int, frac: float) -> float:
        y0, y1, y2, y3 = buf[im1], buf[i0], buf[i1], buf[i2]
        c0 = y1
        c1 = 0.5 * (y2 - y0)
        c2 = y0 - 2.5 * y1 + 2.0 * y2 - 0.5 * y3
        c3 = 0.5 * (y3 - y0) + 1.5 * (y1 - y2)
        return c0 + frac * (c1 + frac * (c2 + frac * c3))

    def _sample(self, in_l: float, in_r: float) -> tuple[float, float]:
        self.denormal_sign = -self.denormal_sign
        in_l += 1e-20 * self.denormal_sign
        in_r += 1e-20 * self.denormal_sign
        if in_l != in_l or abs(in_l) > 100.0:
            in_l = 0.0
        if in_r != in_r or abs(in_r) > 100.0:
            in_r = 0.0

        self.hp_l += self.hp_coeff * (in_l - self.hp_l)
        x_l = in_l - self.hp_l
        self.hp_r += self.hp_coeff * (in_r - self.hp_r)
        x_r = in_r - self.hp_r
        self.shelf_l += self.shelf_coeff * (x_l - self.shelf_l)
        x_l += self.shelf_gain * self.shelf_l
        self.shelf_r += self.shelf_coeff * (x_r - self.shelf_r)
        x_r += self.shelf_gain * self.shelf_r

        pre_l, pre_r = x_l * self.drive_lin, x_r * self.drive_lin
        odd_l = pre_l / (1.0 + abs(pre_l))
        odd_r = pre_r / (1.0 + abs(pre_r))
        even_l, even_r = odd_l * odd_l * 2.0, odd_r * odd_r * 2.0
        sat_l = (odd_l + 0.12 * (even_l - odd_l)) / self.drive_lin
        sat_r = (odd_r + 0.12 * (even_r - odd_r)) / self.drive_lin
        self.tape_l += self.tape_lp_coeff * (sat_l - self.tape_l)
        self.tape_r += self.tape_lp_coeff * (sat_r - self.tape_r)
        sat_l, sat_r = self.tape_l, self.tape_r

        peak = max(abs(sat_l), abs(sat_r))
        self.history = self.history * (1.0 - self.hist_coeff) + peak * self.hist_coeff
        hist_clamp = min(max(self.history, 0.0), 1.0)
        dynamic_rel = self.rel_fast * (1.0 - hist_clamp) + self.rel_slow * hist_clamp
        self.env = peak if peak > self.env else self.env * dynamic_rel
        tape_gain = 1.0 / (1.0 + 0.45 * self.env)
        sat_l *= tape_gain; sat_r *= tape_gain
        inv_tape_gain = 1.0 + 0.45 * self.env
        auto_target = self.auto_base_lin * (1.0 + (inv_tape_gain - 1.0) * 0.30)
        auto_target = min(auto_target, self.auto_makeup_max_lin)
        auto_coeff = self.auto_att_coeff if auto_target > self.auto_gain else self.auto_rel_coeff
        self.auto_gain += auto_coeff * (auto_target - self.auto_gain)
        self.auto_gain = min(max(self.auto_gain, self.auto_base_lin), self.auto_makeup_max_lin)

        self.tilt_l += self.tilt_coeff * (sat_l - self.tilt_l)
        low_l, high_l = self.tilt_l, sat_l - self.tilt_l
        self.tilt_r += self.tilt_coeff * (sat_r - self.tilt_r)
        low_r, high_r = self.tilt_r, sat_r - self.tilt_r
        tilt_amt = 0.06 * self.env
        sat_l = low_l * (1.0 + tilt_amt) + high_l * (1.0 - 0.75 * tilt_amt)
        sat_r = low_r * (1.0 + tilt_amt) + high_r * (1.0 - 0.75 * tilt_amt)
        self.dc_l += self.dc_coeff * (sat_l - self.dc_l); sat_l -= self.dc_l
        self.dc_r += self.dc_coeff * (sat_r - self.dc_r); sat_r -= self.dc_r

        self._rotate_lfos()
        delay = self.base_delay + self.flutter_depth * (0.65 * self.lfo1_sin + 0.35 * self.lfo2_sin)
        delay = max(4.0, min(float(ANIMA_DELAY_MASK - 3), delay))
        self.last_delay = delay
        self.lfo_mag1 = math.hypot(self.lfo1_sin, self.lfo1_cos)
        self.lfo_mag2 = math.hypot(self.lfo2_sin, self.lfo2_cos)
        self.delay[self.wpos] = sat_l
        self.delay[ANIMA_DELAY_SIZE + self.wpos] = sat_r
        rp = self.wpos - delay
        if rp < 0.0:
            rp += ANIMA_DELAY_SIZE
        i0, frac = int(rp), rp - int(rp)
        im1 = (i0 + ANIMA_DELAY_MASK) & ANIMA_DELAY_MASK
        i1, i2 = (i0 + 1) & ANIMA_DELAY_MASK, (i0 + 2) & ANIMA_DELAY_MASK
        wet_l = self._hermite(self.delay, im1, i0, i1, i2, frac)
        wet_r = self._hermite(self.delay, ANIMA_DELAY_SIZE + im1,
                              ANIMA_DELAY_SIZE + i0, ANIMA_DELAY_SIZE + i1,
                              ANIMA_DELAY_SIZE + i2, frac)
        self.wpos = (self.wpos + 1) & ANIMA_DELAY_MASK
        mid = (wet_l + wet_r) * 0.5
        side = (wet_l - wet_r) * 0.5 * self.side_gain
        out_l = (mid + side) * self.auto_gain * self.out_gain
        out_r = (mid - side) * self.auto_gain * self.out_gain
        isp_l = abs(out_l) + 0.25 * abs(out_l - self.prev_l)
        isp_r = abs(out_r) + 0.25 * abs(out_r - self.prev_r)
        self.prev_l, self.prev_r = out_l, out_r
        pk = max(isp_l, isp_r)
        lim_target = self.ceil_lin / pk if pk > self.ceil_lin else 1.0
        self.lim_gain = (lim_target if lim_target < self.lim_gain else
                         self.lim_gain * self.lim_rel + lim_target * (1.0 - self.lim_rel))
        out_l *= self.lim_gain; out_r *= self.lim_gain
        return max(-self.ceil_lin, min(self.ceil_lin, out_l)), max(-self.ceil_lin, min(self.ceil_lin, out_r))

    def process(self, left: list[float], right: list[float] | None = None) -> tuple[list[float], list[float]]:
        if right is None:
            right = [0.0] * len(left)
        if len(left) != len(right):
            raise ValueError("left and right channels must be equal length")
        out_l, out_r = [], []
        for x, y in zip(left, right):
            a, b = self._sample(x, y)
            out_l.append(a); out_r.append(b)
        return out_l, out_r


# ------------------------------------------------------- materialmemory ----
# This is a line-by-line Python port of dsp/materialmemory/materialmemory.eel
# P0.1 Matter. Keep it independent of tools/audit_materialmemory.py: the audit
# is a validator, while this class is the render-time implementation.
MM_LN60 = 6.907755278982137
MM_NYQ_FRAC = 0.22
MM_COUPLING_HZ0 = 1.5
MM_COUPLING_HZ1 = 10.0
MM_BODY_HZ0 = 700.0
MM_BODY_HZ1 = 500.0
MM_MATERIAL_GAIN = 2.2
MM_STATE_BOUND = 8.0
MM_KAPPA_LIMIT = 0.045
MM_MATERIAL_EMISSION_DB = 4.0
MM_MATERIAL_EMISSION_SPAN = 6.0
MM_DENORMAL_GUARD = 1e-20
MM_DEAD_DITHER = 1e-17
MM_SMOOTH_SEC = 0.015
MM_MATERIAL_SEC = 0.060
MM_MATERIAL_EVERY = 32
MM_CLAMP = 0.999
MM_IN_SOFT = 4.0

# Design anchors (immutable; declared once)
MM_SOFT_F = (150.0, 285.0, 610.0, 1180.0, 2470.0, 5100.0)
MM_HARD_F = (170.0, 390.0, 910.0, 1980.0, 4370.0, 9050.0)
MM_SOFT_T = (0.180, 0.150, 0.120, 0.090, 0.065, 0.045)
MM_HARD_T = (0.260, 0.340, 0.420, 0.500, 0.580, 0.660)
MM_WB0 = (1.00, 0.90, 0.75, 0.50, 0.25, 0.12)
MM_WE0 = (0.12, 0.22, 0.38, 0.58, 0.80, 1.00)
MM_OW = (0.34, 0.31, 0.29, 0.24, 0.18, 0.13)  # sum = 1.49
MM_OWDB = (4.0, 3.4, 2.2, 0.6, -0.6, -1.8)
MM_CMUL = (0.70, -1.00, 1.25, -0.90, 1.15)


class MaterialMemory:
    """Python render model for Material Memory Engine — P0.1 Matter.

    Six-mode virtual material resonator with body/edge decomposition,
    energy-preserving Givens coupling, and modal emission compensation.
    """

    def __init__(
        self, srate: float, *,
        excite: float = 42.0,
        material: float = 48.0,
        mix: float = 65.0,
        output_db: float = 0.0,
    ) -> None:
        self.fs = float(srate)
        self.gEx = max(0.0, min(100.0, excite))
        self.gMa = max(0.0, min(100.0, material))
        self.gMx = max(0.0, min(100.0, mix))
        self.gOu = max(-12.0, min(6.0, output_db))

        # Precompute the six invariant log(hf/sf) ratios (D5).
        self.lratio = [math.log(MM_HARD_F[i] / MM_SOFT_F[i]) for i in range(6)]

        # Smoothing coefficients.
        self.smoothA = 1.0 - math.exp(-1.0 / (MM_SMOOTH_SEC * self.fs))
        self.materialStepA = 1.0 - math.exp(-MM_MATERIAL_EVERY / (MM_MATERIAL_SEC * self.fs))

        # Targets and smoothed states.
        x = self.gEx * 0.01
        self.exciteTgt = 1.35 * x * x + 0.15 * x
        self.materialTgt = self.gMa * 0.01
        self.mixTgt = self.gMx * 0.01
        self.outTgt = math.exp(self.gOu * DB_TO_LIN)
        self.exciteSm = self.exciteTgt
        self.materialSm = self.materialTgt
        self.mixSm = self.mixTgt
        self.outSm = self.outTgt

        # Per-mode coefficient arrays.
        self.rc: list[float] = [0.0] * 6
        self.rs: list[float] = [0.0] * 6
        self.rr: list[float] = [0.0] * 6
        self.wb: list[float] = [0.0] * 6
        self.we: list[float] = [0.0] * 6
        self.owc: list[float] = [0.0] * 6
        self.kc: list[float] = [0.0] * 5
        self.ks: list[float] = [0.0] * 5

        # Modal state (four banks of six).
        self.pL: list[float] = [0.0] * 6
        self.qL: list[float] = [0.0] * 6
        self.pR: list[float] = [0.0] * 6
        self.qR: list[float] = [0.0] * 6

        # Body/edge one-pole states.
        self.bodyL = 0.0
        self.bodyR = 0.0
        self.bodyA = 0.0

        # Coupling toggle.
        self.coupleToggle = 0.0

        # Control counters.
        self.controlCount = 0
        self.scrubCount = 0
        self.clampCount = 0
        self.denormalSign = 1.0

        # Initial coefficient derivation.
        self._derive_coefficients(self.materialSm)

    def _derive_coefficients(self, m: float) -> None:
        """Re-derive modal, coupling, and body coefficients from a material
        scalar (0..1). Mirrors the inlined update_material() block."""
        m = max(0.0, min(1.0, m))
        mh = m * m
        for i in range(6):
            freq = MM_SOFT_F[i] * math.exp(self.lratio[i] * m)
            freq = min(freq, MM_NYQ_FRAC * self.fs)
            freq = max(freq, 10.0)
            t60 = MM_SOFT_T[i] + (MM_HARD_T[i] - MM_SOFT_T[i]) * mh
            theta = 2.0 * math.pi * freq / self.fs
            self.rc[i] = math.cos(theta)
            self.rs[i] = math.sin(theta)
            self.rr[i] = math.exp(-MM_LN60 / (t60 * self.fs))
            self.wb[i] = MM_WB0[i] * (1.08 - 0.28 * m)
            self.we[i] = MM_WE0[i] * (0.55 + 0.85 * m)
        # D9: compensated emission weights.
        f1 = MM_SOFT_F[0]
        f6 = MM_SOFT_F[5]
        fmid = math.sqrt(f1 * f6)
        for i in range(6):
            freq_now = MM_SOFT_F[i] * math.exp(self.lratio[i] * m)
            ff = (math.log(freq_now) - math.log(fmid)) / (math.log(f6) - math.log(f1))
            db_now = MM_OWDB[i] + MM_MATERIAL_EMISSION_SPAN * 0.5 * ff
            self.owc[i] = MM_OW[i] * math.exp(db_now * DB_TO_LIN)
        self.bodyA = 1.0 - math.exp(-2.0 * math.pi * (MM_BODY_HZ0 + MM_BODY_HZ1 * m) / self.fs)
        coupling_hz = MM_COUPLING_HZ0 + MM_COUPLING_HZ1 * mh
        for i in range(5):
            kap = 2.0 * math.pi * coupling_hz * MM_CMUL[i] / self.fs
            kap = max(-MM_KAPPA_LIMIT, min(MM_KAPPA_LIMIT, kap))
            self.kc[i] = math.cos(kap)
            self.ks[i] = math.sin(kap)

    def _couple_frame(self) -> None:
        """One frame of the alternating Givens lattice."""
        if self.coupleToggle < 0.5:
            pairs = ((0, 1), (2, 3), (4, 5))
            k_idx = (0, 1, 2)
        else:
            pairs = ((1, 2), (3, 4))
            k_idx = (3, 4)
        for pi, (a, b) in enumerate(pairs):
            cc, ss = self.kc[k_idx[pi]], self.ks[k_idx[pi]]
            for bank in (self.pL, self.qL, self.pR, self.qR):
                pa, pb = bank[a], bank[b]
                bank[a] = cc * pa - ss * pb
                bank[b] = ss * pa + cc * pb
        self.coupleToggle = 1.0 - self.coupleToggle

    def _step_bank(self, p: list[float], q: list[float], body: float, edge: float) -> None:
        """Six damped two-state resonators, one channel."""
        e = self.exciteSm
        for i in range(6):
            op, oq = p[i], q[i]
            drive = e * (self.wb[i] * body + self.we[i] * edge) * (1.0 - self.rr[i])
            p[i] = self.rr[i] * (self.rc[i] * op - self.rs[i] * oq) + drive
            q[i] = self.rr[i] * (self.rs[i] * op + self.rc[i] * oq)

    def _sample(self, in_l: float, in_r: float) -> tuple[float, float]:
        # Denormal dither + NaN guard + soft input pad.
        self.denormalSign = -self.denormalSign
        in_l += MM_DENORMAL_GUARD * self.denormalSign
        in_r += MM_DENORMAL_GUARD * self.denormalSign
        if in_l != in_l or abs(in_l) > 100.0:
            in_l = 0.0
        if in_r != in_r or abs(in_r) > 100.0:
            in_r = 0.0
        in_l = max(-MM_IN_SOFT, min(MM_IN_SOFT, in_l))
        in_r = max(-MM_IN_SOFT, min(MM_IN_SOFT, in_r))

        # Parameter smoothing (15 ms poles, every sample).
        self.exciteSm += (self.exciteTgt - self.exciteSm) * self.smoothA
        self.mixSm += (self.mixTgt - self.mixSm) * self.smoothA
        self.outSm += (self.outTgt - self.outSm) * self.smoothA

        # Material: smoothed every sample; expensive re-derive every 32.
        self.materialSm += (self.materialTgt - self.materialSm) * self.materialStepA
        self.controlCount += 1
        if self.controlCount >= MM_MATERIAL_EVERY:
            self.controlCount = 0
            self._derive_coefficients(self.materialSm)

        # Body / edge excitation decomposition.
        self.bodyL += self.bodyA * (in_l - self.bodyL)
        self.bodyR += self.bodyA * (in_r - self.bodyR)
        edgeL = in_l - self.bodyL
        edgeR = in_r - self.bodyR

        # Six modal cells per channel.
        self._step_bank(self.pL, self.qL, self.bodyL, edgeL)
        self._step_bank(self.pR, self.qR, self.bodyR, edgeR)

        # Energy-preserving Givens coupling.
        self._couple_frame()

        # Modal emission + output structure.
        modalL = sum(self.owc[i] * self.pL[i] for i in range(6))
        modalR = sum(self.owc[i] * self.pR[i] for i in range(6))
        wetL = in_l + MM_MATERIAL_GAIN * modalL
        wetR = in_r + MM_MATERIAL_GAIN * modalR
        outL = in_l + (wetL - in_l) * self.mixSm
        outR = in_r + (wetR - in_r) * self.mixSm
        outL *= self.outSm
        outR *= self.outSm

        # Emergency containment.
        if outL > MM_CLAMP:
            outL = MM_CLAMP; self.clampCount += 1
        if outL < -MM_CLAMP:
            outL = -MM_CLAMP; self.clampCount += 1
        if outR > MM_CLAMP:
            outR = MM_CLAMP; self.clampCount += 1
        if outR < -MM_CLAMP:
            outR = -MM_CLAMP; self.clampCount += 1

        outL += MM_DEAD_DITHER * self.denormalSign
        outR += MM_DEAD_DITHER * self.denormalSign

        # State hygiene (every 1024 samples).
        self.scrubCount += 1
        if self.scrubCount >= 1024:
            self.scrubCount = 0
            for i in range(6):
                if abs(self.pL[i]) < MM_DENORMAL_GUARD:
                    self.pL[i] = 0.0
                if abs(self.qL[i]) < MM_DENORMAL_GUARD:
                    self.qL[i] = 0.0
                if abs(self.pR[i]) < MM_DENORMAL_GUARD:
                    self.pR[i] = 0.0
                if abs(self.qR[i]) < MM_DENORMAL_GUARD:
                    self.qR[i] = 0.0
                if abs(self.pL[i]) > MM_STATE_BOUND:
                    self.pL[i] = 0.0
                if abs(self.qL[i]) > MM_STATE_BOUND:
                    self.qL[i] = 0.0
                if abs(self.pR[i]) > MM_STATE_BOUND:
                    self.pR[i] = 0.0
                if abs(self.qR[i]) > MM_STATE_BOUND:
                    self.qR[i] = 0.0

        return outL, outR

    def process(self, left: list[float], right: list[float] | None = None) -> tuple[list[float], list[float]]:
        if right is None:
            right = [0.0] * len(left)
        if len(left) != len(right):
            raise ValueError("left and right channels must be equal length")
        out_l, out_r = [], []
        for x, y in zip(left, right):
            a, b = self._sample(x, y)
            out_l.append(a); out_r.append(b)
        return out_l, out_r


# ------------------------------------------------------------ channelx ----
# This is a line-by-line Python port of dsp/channelx/channelx.eel v1.0.0.
# Airwindows ChannelX — five-console saturation with RetroBass modulation.
CHX_LN2 = 0.69314718055994530941723212145818
CHX_PI_OVER_2 = 1.57079633
CHX_SPIRAL = 1.2533141373155
CHX_PHI = 0.6180339887498948482045
CHX_1_MINUS_PHI = 0.381966011250105
CHX_DITHER_SCALE = 0.00000000000000000000000000000000000000000003553
CHX_MODE_TABLE = [
    (0.005832, 0.33362176),    # Neve
    (0.004096, 0.59969536),    # API
    (0.004913, 0.84934656),    # SSL
    (0.009216, 0.149),         # Teac
    (0.011449, 0.092),         # Mackie
]
CHX_BIP = (0.0618, -0.05982, 0.0206)


def _chx_sin_series(v: float) -> float:
    """Taylor series sin approximation (-pi..pi), 10 terms."""
    y = v
    x2 = v * v
    temp = v * x2
    y -= temp * 0.16666666666666666666666666666666666; temp *= x2
    y += temp * 0.00833333333333333333333333333333333; temp *= x2
    y -= temp * 0.00019841269841269841269841269841269; temp *= x2
    y += temp * 0.00000275573192239858906525573192239; temp *= x2
    y -= temp * 0.00000002505210838544171877521083854; temp *= x2
    y += temp * 0.00000000016059043836821614599392377; temp *= x2
    y -= temp * 0.00000000000076471637318198164759011; temp *= x2
    y += temp * 0.00000000000000281145725434552076319; temp *= x2
    y -= temp * 0.00000000000000000822063524662432971; temp *= x2
    y += temp * 0.00000000000000000001957294106339126
    return y


def _chx_xorshift32(v: int) -> int:
    """uint32_t xorshift32: v ^= v<<13; v ^= v>>17; v ^= v<<5."""
    v ^= (v << 13) & 0xFFFFFFFF
    v ^= (v >> 17) & 0x7FFF
    v ^= (v << 5) & 0xFFFFFFFF
    return v & 0xFFFFFFFF


def _chx_u32(v: int) -> int:
    """Interpret 32-bit signed as unsigned."""
    return v if v >= 0 else v + 0x100000000


class ChannelX:
    """Python render model for ChannelX v1.0.0 Airwindows Console Saturation."""

    def __init__(self, srate: float, *, console_type: int = 0,
                 drive: float = 0.0, output: float = 1.0) -> None:
        self.fs = float(srate)
        self.console_type = console_type
        self.drive = drive
        self.output = output
        self.overallscale = srate / 44100.0

        # RetroBass / nonlinear HP states.
        self.rbSampleLA = self.rbSampleRA = 0.0
        self.rbSampleLB = self.rbSampleRB = 0.0

        # Slew states.
        self.lastSampleLA = self.lastSampleLB = self.lastSampleLC = 0.0
        self.lastSampleRA = self.lastSampleRB = self.lastSampleRC = 0.0
        self.flip = False

        # Derivative-BIP states for main saturation.
        self.pvLA = self.pvLB = self.pvLC = self.pvLD = 0.0
        self.pvRA = self.pvRB = self.pvRC = self.pvRD = 0.0

        # Derivative-BIP states for RetroBass.
        self.praLA = self.praLB = self.praLC = self.praLD = 0.0
        self.prbLA = self.prbLB = self.prbLC = self.prbLD = 0.0
        self.praRA = self.praRB = self.praRC = self.praRD = 0.0
        self.prbRA = self.prbRB = self.prbRC = self.prbRD = 0.0

        # PRNG state.
        self.fpdL = 0x12345678
        self.fpdR = 0x9ABCDEF0

    def _retrobass(self, x: float, rbSampleA: float, rbSampleB: float,
                   rbAmount: float, dielectric: float,
                   pra: list[float], prb: list[float]) -> tuple[float, float, float]:
        """One channel of RetroBass even-harmonic modulation."""
        if self.flip:
            rbSampleA = (rbSampleA * (1.0 - rbAmount * dielectric)) + (x * rbAmount * dielectric)
            if abs(rbSampleA) > 1.18e-38:
                bip_delta = x
                rbDenom = rbSampleA * 0.96
                rbWork = x * rbDenom
                rbSq = rbWork * rbWork
                rbWork = ((rbSq * -0.166666666666666) * rbSq) + rbWork
                x = rbWork / rbDenom
                d0 = bip_delta - x
                d1 = pra[0] - d0; pra[0] = d0
                d2 = pra[1] - d1; pra[1] = d1
                d3 = pra[2] - d2; pra[2] = d2
                d4 = pra[3] - d3; pra[3] = d3
                b0, b1, b2 = CHX_BIP
                x *= 1.0 + abs(d2) * b0 + abs(d3) * b1 + abs(d4) * b2
            x -= rbSampleA * 0.92
            return x, rbSampleA, rbSampleB
        else:
            rbSampleB = (rbSampleB * (1.0 - rbAmount * dielectric)) + (x * rbAmount * dielectric)
            if abs(rbSampleB) > 1.18e-38:
                bip_delta = x
                rbDenom = rbSampleB * 0.96
                rbWork = x * rbDenom
                rbSq = rbWork * rbWork
                rbWork = ((rbSq * -0.166666666666666) * rbSq) + rbWork
                x = rbWork / rbDenom
                d0 = bip_delta - x
                d1 = prb[0] - d0; prb[0] = d0
                d2 = prb[1] - d1; prb[1] = d1
                d3 = prb[2] - d2; prb[2] = d2
                d4 = prb[3] - d3; prb[3] = d3
                b0, b1, b2 = CHX_BIP
                x *= 1.0 + abs(d2) * b0 + abs(d3) * b1 + abs(d4) * b2
            x -= rbSampleB * 0.92
            return x, rbSampleA, rbSampleB

    def _spiral_saturate(self, x: float, density: float,
                         phattity: float, pv: list[float]) -> float:
        """Density / Spiral saturation with BIP enhancement."""
        bip_delta = x
        drySample = x
        x = max(-1.0, min(1.0, x))
        phatSample = _chx_sin_series(x * CHX_PI_OVER_2)
        scaledSample = x * CHX_SPIRAL
        distSample = scaledSample * abs(scaledSample)
        distSample = _chx_sin_series(distSample)
        divisor = abs(scaledSample)
        if divisor == 0.0:
            divisor = 1.0
        distSample /= divisor
        x = distSample
        if density < 1.0:
            x = (drySample * (1.0 - density)) + (distSample * density)
        if phattity > 0.0:
            x = (x * (1.0 - phattity)) + (phatSample * phattity)

        d0 = bip_delta - x
        d1 = pv[0] - d0; pv[0] = d0
        d2 = pv[1] - d1; pv[1] = d1
        d3 = pv[2] - d2; pv[2] = d2
        d4 = pv[3] - d3; pv[3] = d3
        b0, b1, b2 = CHX_BIP
        x *= 1.0 + abs(d2) * b0 + abs(d3) * b1 + abs(d4) * b2
        return x

    def _slew_clamp(self, x: float, la: float, lb: float,
                    lc: float, threshold: float) -> tuple[float, float, float, float]:
        """Golden-ratio slew-rate clamp."""
        clamp = (lb - lc) * CHX_1_MINUS_PHI
        clamp -= (la - lb) * CHX_PHI
        clamp += x - la
        lc = lb
        lb = la
        la = x
        if clamp > threshold:
            x = lb + threshold
        if -clamp > threshold:
            x = lb - threshold
        la = (la * CHX_1_MINUS_PHI) + (x * CHX_PHI)
        return x, la, lb, lc

    def _sample(self, in_l: float, in_r: float) -> tuple[float, float]:
        overallscale = self.overallscale
        density = self.drive * 0.01
        phattity = density - 1.0
        if density > 1.0:
            density = 1.0
        if phattity < 0.0:
            phattity = 0.0
        nonLin = 5.0 - density
        outLevel = self.output

        mode = self.console_type
        if mode >= 4:
            rbAmount, threshold = CHX_MODE_TABLE[4]
        else:
            rbAmount, threshold = CHX_MODE_TABLE[mode]
        rbAmount /= overallscale

        # Denormal protection.
        if abs(in_l) < 1.18e-38:
            in_l = _chx_u32(self.fpdL) * 1.18e-38
        if abs(in_r) < 1.18e-38:
            in_r = _chx_u32(self.fpdR) * 1.18e-38

        # RetroBass Left.
        dielectric = abs(2.0 - ((in_l + nonLin) / nonLin)) if abs(nonLin) > 1e-30 else 0.0
        in_l, self.rbSampleLA, self.rbSampleLB = self._retrobass(
            in_l, self.rbSampleLA, self.rbSampleLB, rbAmount, dielectric,
            [self.praLA, self.praLB, self.praLC, self.praLD],
            [self.prbLA, self.prbLB, self.prbLC, self.prbLD],
        )

        # RetroBass Right.
        dielectric = abs(2.0 - ((in_r + nonLin) / nonLin)) if abs(nonLin) > 1e-30 else 0.0
        in_r, self.rbSampleRA, self.rbSampleRB = self._retrobass(
            in_r, self.rbSampleRA, self.rbSampleRB, rbAmount, dielectric,
            [self.praRA, self.praRB, self.praRC, self.praRD],
            [self.prbRA, self.prbRB, self.prbRC, self.prbRD],
        )

        # Spiral saturation Left.
        in_l = self._spiral_saturate(
            in_l, density, phattity,
            [self.pvLA, self.pvLB, self.pvLC, self.pvLD],
        )

        # Spiral saturation Right.
        in_r = self._spiral_saturate(
            in_r, density, phattity,
            [self.pvRA, self.pvRB, self.pvRC, self.pvRD],
        )

        # Slew clamp Left.
        in_l, self.lastSampleLA, self.lastSampleLB, self.lastSampleLC = \
            self._slew_clamp(in_l, self.lastSampleLA, self.lastSampleLB,
                             self.lastSampleLC, threshold)

        # Slew clamp Right.
        in_r, self.lastSampleRA, self.lastSampleRB, self.lastSampleRC = \
            self._slew_clamp(in_r, self.lastSampleRA, self.lastSampleRB,
                             self.lastSampleRC, threshold)

        self.flip = not self.flip

        if outLevel < 1.0:
            in_l *= outLevel
            in_r *= outLevel

        # 32-bit float dither.
        expL = 0
        if abs(in_l) > 0.0:
            expL = int(math.floor(math.log(abs(in_l)) / CHX_LN2)) + 1
        self.fpdL = _chx_xorshift32(self.fpdL)
        uL = _chx_u32(self.fpdL)
        in_l += (uL - 2147483647) * CHX_DITHER_SCALE * (2.0 ** (expL + 62))

        expR = 0
        if abs(in_r) > 0.0:
            expR = int(math.floor(math.log(abs(in_r)) / CHX_LN2)) + 1
        self.fpdR = _chx_xorshift32(self.fpdR)
        uR = _chx_u32(self.fpdR)
        in_r += (uR - 2147483647) * CHX_DITHER_SCALE * (2.0 ** (expR + 62))

        return in_l, in_r

    def process(self, left: list[float], right: list[float] | None = None) -> tuple[list[float], list[float]]:
        if right is None:
            right = [0.0] * len(left)
        if len(left) != len(right):
            raise ValueError("left and right channels must be equal length")
        out_l, out_r = [], []
        for x, y in zip(left, right):
            a, b = self._sample(x, y)
            out_l.append(a); out_r.append(b)
        return out_l, out_r
