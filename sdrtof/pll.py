"""Digital PLL for drift removal, paper Sec. 5 (eq. 34) and Fig. 5.

A second-order (PI) loop locks a numerically controlled oscillator at the baseband tone fb onto the received tone.
Slow phase drift (clock offset, thermal) is tracked and removed; motion faster than the loop bandwidth B_L stays
in the output phase. Loop constants, with damping zeta = 0.707 and the paper's normalisation:

    theta = (B_L / f_d) / (zeta + 1/(4 zeta))
    alpha = 4 zeta theta / (1 + 2 zeta theta + theta^2)        (proportional)
    beta  = 4 theta^2    / (1 + 2 zeta theta + theta^2)        (integral)

B_L is chosen per application: it must sit below the slowest motion you want to keep (5 Hz for the paper's
loopback and vibration data). `normalize=False` gives the un-normalised theta = B_L / f_d used by the notebooks
that made the paper figures; the effective bandwidth then differs by a factor 1/(zeta + 1/(4 zeta)) ~ 0.94.

The loop is per-sample and sequential. With numba it runs at ~5-10 MS/s; without numba it falls back to pure Python
(~1 MS/s per minute), so decimate first or work on short slices.
"""

from __future__ import annotations

import numpy as np

try:
    from numba import njit
    HAVE_NUMBA = True
except ImportError:  # pragma: no cover
    HAVE_NUMBA = False

    def njit(*a, **k):
        return (lambda f: f) if not (a and callable(a[0])) else a[0]


def loop_gains(loop_bw: float, fs: float, zeta: float = 0.707, normalize: bool = True) -> tuple[float, float]:
    theta = loop_bw / fs
    if normalize:
        theta /= zeta + 1.0 / (4.0 * zeta)
    den = 1 + 2 * zeta * theta + theta ** 2
    return 4 * zeta * theta / den, 4 * theta ** 2 / den


@njit(cache=True)
def _pll_loop(x, fs, fb, alpha, beta):
    n_samp = len(x)
    y = np.zeros(n_samp, np.complex64)
    phase = np.zeros(n_samp, np.float64)
    integ = 0.0
    est = 0.0
    for n in range(n_samp):
        s = x[n] * np.exp(-1j * (2.0 * np.pi * fb * n / fs + est))
        y[n] = s
        a = np.abs(s)
        err = (s / a).imag if a > 0 else 0.0
        integ += beta * err
        est += alpha * err + integ
        phase[n] = np.angle(s)
    return y, phase


def process_phase_pll(x: np.ndarray, fs: float, fb: float, loop_bw: float = 5.0, zeta: float = 0.707,
                      normalize: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Return (PLL-corrected complex baseband, wrapped phase [rad]) for IQ `x` sampled at `fs`.

    Same signature order as the notebooks' process_phase_pll(x, F_decim, fb, loop_bw).
    Drop the first ~1 s of output: the loop needs that long to lock.
    """
    alpha, beta = loop_gains(loop_bw, fs, zeta, normalize)
    return _pll_loop(np.ascontiguousarray(x, dtype=np.complex64), float(fs), float(fb), alpha, beta)


def downconvert(x: np.ndarray, fs: float, fb: float) -> np.ndarray:
    """Open-loop mix to DC with a fixed fb oscillator (the 'no PLL' path of Fig. 5)."""
    n = np.arange(len(x), dtype=np.float64)
    return (x * np.exp(-2j * np.pi * fb * n / fs)).astype(np.complex64)
