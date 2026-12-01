"""Phase -> depth conversion and depth-noise analysis, paper Sec. 3 (eq. 5) and Fig. 6.

Round-trip phase at modulation frequency f = fc + fb maps to depth by d = K * phi, K = c / (4 pi f).
At 900 MHz one wrap (2 pi) is c / (2 f) ~ 16.7 cm of depth.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import detrend, welch

C_LIGHT = 3e8  # the paper notebooks use 3e8, kept for identical numbers


def rad_to_m(fc: float, fb: float = 0.0) -> float:
    """K = c / (4 pi (fc + fb)), metres of depth per radian of phase."""
    return C_LIGHT / (4 * np.pi * (fc + fb))


def ambiguity_range_m(fc: float, fb: float = 0.0) -> float:
    return C_LIGHT / (2 * (fc + fb))


def phase_to_depth(phase: np.ndarray, fc: float, fb: float = 0.0, unwrap: bool = True) -> np.ndarray:
    p = np.unwrap(phase) if unwrap else phase
    return p * rad_to_m(fc, fb)


def depth_noise_vs_bandwidth(phase: np.ndarray, fs: float, fc: float, fb: float = 0.0, fmin: float = 1.0,
                             fmax: float | None = None, segment_s: float = 2.0) -> tuple[np.ndarray, np.ndarray]:
    """Cumulative RMS depth noise [m] versus measurement bandwidth [Hz] (Fig. 6).

    Phase is unwrapped, converted to depth, linearly detrended, then Welch-averaged (Hann, `segment_s` segments,
    50 % overlap). The RMS within bandwidth B is sqrt(integral_fmin^B PSD df).
    """
    d = detrend(np.unwrap(phase) * rad_to_m(fc, fb), type="linear")
    nper = int(segment_s * fs)
    f, P = welch(d, fs=fs, window="hann", nperseg=nper, noverlap=nper // 2, detrend=False, scaling="density")
    keep = (f >= fmin) & (f <= (fmax if fmax is not None else fs / 2))
    f, P = f[keep], P[keep]
    df = np.append(np.diff(f), np.diff(f)[-1])
    return f, np.sqrt(np.cumsum(P * df))
