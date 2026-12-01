"""Phase unwrapping, paper Sec. 6.4 and Fig. 12.

Phase is only known modulo 2 pi, so depth is only known modulo the ambiguity range c / (2 f)
(16.67 cm at 900 MHz, 15.0 cm at 1 GHz).

Temporal unwrapping (Fig. 12(a-c), `scan-1d/phase_unwrap_temporal/usrp_analysis_RamF25_phaseWrap0d.ipynb`):
    if the target moves less than half an ambiguity range between samples, every jump |dphi| > pi is a wrap and
    is removed by adding the right multiple of 2 pi (numpy.unwrap). Displacement = K * unwrapped phase.

Dual-frequency unwrapping (Fig. 12(d-f), `scan-1d/three_reflectors_dual_freq/usrp_analysis_JuhyeonF25_1dgalvo_unwrapv2.ipynb`):
    each frequency gives a wrapped distance d_i in [0, R_i), R_i = 2 pi K_i, so the true distance is one of
    d_i + n_i R_i. The candidates of the two frequencies coincide only every lcm-like distance, the synthetic
    (beat) ambiguity range c / (2 |f1 - f2|) = 1.5 m for 900 MHz / 1 GHz. Picking n_1 that best agrees with
    frequency 2 resolves the ambiguity within that range (`unwrap_two_distances_fast`).

The notebook converts phase to *inches* (the reflectors were placed in inches) and applies hand-tuned offsets
(`FIG12_*` below). The plotted Fig. 12(f) readout is `fig12f_readout`: the 900 MHz candidate with n = 3, moved down by
one more wrap where it falls below 24 in. That threshold rule and the dual-frequency candidate match
(`unwrap_two_distances_fast` with a search range covering n = 3, 4) agree on ~98 % of samples; see the tutorial.
"""

from __future__ import annotations

from fractions import Fraction

import numpy as np

C_LIGHT = 3e8  # the Fig. 12 notebooks use 3e8
M_PER_INCH = 0.0254

# Fig. 12(a-c) parameters (Mar10 0d_phaseWrap_iter1_10s)
FIG12ABC_SKIP_S = 0.25
FIG12ABC_FACTORS = (8, 4, 4)          # 10 MS/s -> 78.125 kS/s
FIG12ABC_BW_HZ = 20e3
FIG12ABC_TRANSITION_HZ = 4000.0
FIG12ABC_T_END_S = 5.48

# Fig. 12(d-f) parameters (Mar11 3rods_0in_1in_10in_10s, 900 and 1000 MHz)
FIG12DEF_SKIP_S = 0.5
FIG12DEF_FACTORS = (8, 4)             # 10 MS/s -> 312.5 kS/s
FIG12DEF_BW_HZ = 25e3
FIG12DEF_TRANSITION_HZ = 5e3
FIG12DEF_KEEP_S = 4.0                 # y_900.npy / y_1000.npy hold 4 s = 1 250 000 samples
FIG12DEF_N = 100_000                  # 0.32 s window that is plotted
FIG12DEF_SHIFT_1000 = 5000            # 1 GHz capture shifted by 5000 samples (16 ms) to align the galvo sweeps
FIG12DEF_OFFSET_900_IN = 2.3
FIG12DEF_OFFSET_1000_IN = 7.2
FIG12DEF_COMMON_OFFSET_IN = -24.2
FIG12DEF_PLOT_OFFSET_IN = 25.0        # plotted value = 25 in - distance
FIG12DEF_N_WRAPS = 3
FIG12DEF_THRESHOLD_IN = 24.0
FIG12DEF_REFLECTORS_IN = {"R1": 0.0, "R2": -0.8, "R3": -9.1}   # reference lines (offset + value) in the notebook


def ambiguity_range(f: float, c: float = C_LIGHT) -> float:
    """Unambiguous depth range c / (2 f) [m]."""
    return c / (2.0 * f)


def synthetic_wavelength(f1: float, f2: float, c: float = C_LIGHT) -> float:
    """Unambiguous depth range of a two-frequency measurement, c / (2 |f1 - f2|) [m] (1.5 m for 0.9 / 1 GHz)."""
    return c / (2.0 * abs(f1 - f2))


def temporal_unwrap(phase: np.ndarray) -> np.ndarray:
    """Fig. 12(b) -> 12(c): remove 2 pi jumps assuming continuous motion (numpy.unwrap)."""
    return np.unwrap(np.asarray(phase, dtype=np.float64))


def phase_to_displacement(phase_unwrapped: np.ndarray, fc: float, fb: float = 0.0, c: float = C_LIGHT) -> np.ndarray:
    """Displacement [m] = c / (4 pi (fc + fb)) * phase (eq. 5)."""
    return np.asarray(phase_unwrapped) * c / (4 * np.pi * (fc + fb))


def wrapped_distance(phase: np.ndarray, fc: float, fb: float = 10e3, unit: str = "in", c: float = C_LIGHT
                     ) -> tuple[np.ndarray, float]:
    """Wrapped distance in [0, R) and its period R, as `to_meters` in the Fig. 12(d-f) notebook.

    distance = ((phase + 2 pi) mod 2 pi) * K, K = c / (4 pi (fc + fb)); unit "in" (the notebook's choice, despite its
    function name) or "m".
    """
    k = c / (4 * np.pi * (fc + fb))
    if unit == "in":
        k *= 100 / 2.54
    elif unit != "m":
        raise ValueError("unit must be 'in' or 'm'")
    return (np.asarray(phase) + 2 * np.pi) % (2 * np.pi) * k, 2 * np.pi * k


def unwrap_two_distances_fast(dist1, dist2, distmax1, distmax2, search_max):
    """Dual-frequency unwrapping by enumerating candidates of frequency 1 (copied from the Fig. 12 notebook).

    Candidates D = dist1 + n1 * distmax1, n1 = 0 .. ceil(search_max / distmax1); pick the n1 whose candidate is
    circularly closest to dist2 modulo distmax2.

    Returns (D_hat, err, n1_best): unwrapped distance, residual against dist2, chosen wrap count.
    """
    dist1 = np.asarray(dist1, dtype=np.float64)
    dist2 = np.asarray(dist2, dtype=np.float64)
    if dist1.shape != dist2.shape:
        raise ValueError("dist1 and dist2 must have the same shape.")
    n1_max = int(np.ceil(search_max / distmax1))
    n1_all = np.arange(n1_max + 1)
    cand = dist1[:, None] + distmax1 * n1_all[None, :]
    r = np.mod(cand - dist2[:, None], distmax2)
    r = np.minimum(r, distmax2 - r)
    idx = np.argmin(r, axis=1)
    n1_best = n1_all[idx]
    return dist1 + n1_best * distmax1, r[np.arange(len(dist1)), idx], n1_best


def unwrap_two_distances_bruteforce(dist1, dist2, distmax1, distmax2, search_max=None, tol=None, verbose=True):
    """Dual-frequency unwrapping over all (n1, n2) pairs (copied from the Fig. 12 notebook; not used for the figure).

    Finds D = dist1 + n1 * distmax1 ~= dist2 + n2 * distmax2 with minimum mismatch and returns
    (D_hat = mean of the two, err = |mismatch|, n1, n2). If search_max is None it uses about half the common period
    of the two ranges (rational approximation of their ratio).
    """
    dist1 = np.asarray(dist1, dtype=np.float64)
    dist2 = np.asarray(dist2, dtype=np.float64)
    if dist1.shape != dist2.shape:
        raise ValueError("dist1 and dist2 must have the same shape.")
    if distmax1 <= 0 or distmax2 <= 0:
        raise ValueError("distmax1 and distmax2 must be positive.")
    if tol is None:
        tol = 0.05 * min(distmax1, distmax2)
    if search_max is None:
        frac = Fraction(distmax1 / distmax2).limit_denominator(1000)
        search_max = 0.5 * (frac.denominator * distmax1 + frac.numerator * distmax2)
    n1_max = int(np.ceil(search_max / distmax1))
    n2_max = int(np.ceil(search_max / distmax2))
    cand1 = dist1[:, None] + distmax1 * np.arange(n1_max + 1)[None, :]
    cand2 = dist2[:, None] + distmax2 * np.arange(n2_max + 1)[None, :]
    diff = np.abs(cand1[:, :, None] - cand2[:, None, :])
    flat_idx = np.argmin(diff.reshape(diff.shape[0], -1), axis=1)
    i1, i2 = np.unravel_index(flat_idx, (n1_max + 1, n2_max + 1))
    d1b = dist1 + i1 * distmax1
    d2b = dist2 + i2 * distmax2
    err = np.abs(d1b - d2b)
    if verbose and np.any(err > tol):
        print(f"Warning: {np.sum(err > tol)} samples exceed tolerance {tol:g}")
    return 0.5 * (d1b + d2b), err, i1, i2


def fig12_distances(y_900: np.ndarray, y_1000: np.ndarray, n: int = FIG12DEF_N, shift: int = FIG12DEF_SHIFT_1000,
                    fb: float = 10e3) -> tuple[np.ndarray, float, np.ndarray, float]:
    """Wrapped, offset-corrected distances [in] of the two captures exactly as the Fig. 12(d-f) notebook builds them.

    Returns (dist1, dist1max, dist2, dist2max) for 900 MHz (samples 0..n) and 1 GHz (samples shift..shift+n).
    """
    d1, m1 = wrapped_distance(np.angle(y_900[0:n]), 900e6, fb)
    d2, m2 = wrapped_distance(np.angle(y_1000[shift:shift + n]), 1000e6, fb)
    d1 = d1 + FIG12DEF_OFFSET_900_IN + FIG12DEF_COMMON_OFFSET_IN
    d2 = d2 + FIG12DEF_OFFSET_1000_IN + FIG12DEF_COMMON_OFFSET_IN
    return d1, m1, d2, m2


def candidates(dist: np.ndarray, distmax: float, ks, offset: float = FIG12DEF_PLOT_OFFSET_IN) -> np.ndarray:
    """Plotted candidate depths offset - (dist + k * distmax) for each k (rows), as in Fig. 12(e)."""
    return np.stack([offset - (dist + k * distmax) for k in ks])


def fig12f_readout(dist1: np.ndarray, dist1max: float, n_wraps: int = FIG12DEF_N_WRAPS,
                   offset: float = FIG12DEF_PLOT_OFFSET_IN, threshold: float = FIG12DEF_THRESHOLD_IN) -> np.ndarray:
    """Fig. 12(f) readout [in], exactly the rule of the original notebook (cell 7).

    v = offset - (dist1 + n_wraps * dist1max); where v < threshold, v -= dist1max (one more wrap).
    """
    v = -(dist1 + n_wraps * dist1max) + offset
    v[v < threshold] -= dist1max
    return v
