"""Blind IQ-imbalance (gain/phase/DC) estimation and correction, paper Sec. 4 / Fig. 4.

Same maths as the inline functions in the analysis notebooks (e.g. noise-analysis/iq_imbalance/v_groove_M25.ipynb):

    g   = sqrt(E[Q^2] / E[I^2])
    phi = asin(E[IQ] / (g E[I^2]))
    I'  = I,   Q' = (Q/g - I sin(phi)) / cos(phi)

estimated on a short calibration window (Fig. 4 uses the first 10 000 samples = 1 ms at 10 MS/s).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class IQCorrection:
    g: float        # Q/I amplitude ratio
    phi: float      # quadrature phase error [rad]
    dc_i: float
    dc_q: float

    def apply(self, x: np.ndarray) -> np.ndarray:
        return apply_iq_correction(x, self.g, self.phi, self.dc_i, self.dc_q)


def estimate_iq_correction(x: np.ndarray) -> IQCorrection:
    I = np.real(x).astype(np.float64)
    Q = np.imag(x).astype(np.float64)
    dc_i, dc_q = I.mean(), Q.mean()
    I -= dc_i
    Q -= dc_q
    e_i2, e_q2, e_iq = np.mean(I * I), np.mean(Q * Q), np.mean(I * Q)
    g = np.sqrt(e_q2 / (e_i2 + 1e-12))
    phi = np.arcsin(np.clip(e_iq / (g * e_i2 + 1e-12), -1.0, 1.0))
    return IQCorrection(float(g), float(phi), float(dc_i), float(dc_q))


def apply_iq_correction(x: np.ndarray, g: float, phi: float, dc_i: float = 0.0, dc_q: float = 0.0) -> np.ndarray:
    I = np.real(x) - dc_i
    Q = np.imag(x) - dc_q
    return (I + 1j * (Q / g - I * np.sin(phi)) / np.cos(phi)).astype(np.complex64)


def image_rejection_ratio_db(x: np.ndarray) -> float:
    """Peak positive- vs negative-frequency power. A tone with no IQ imbalance has no image."""
    F = np.fft.fft(x)
    n = len(x)
    return float(10 * np.log10(np.max(np.abs(F[: n // 2]) ** 2) / np.max(np.abs(F[n // 2:]) ** 2)))


def iq_metrics(x: np.ndarray) -> dict:
    I, Q = x.real, x.imag
    return {
        "amplitude_ratio": float(np.std(Q) / np.std(I)),
        "phase_error_deg": float(np.degrees(np.arcsin(np.mean(I * Q) / (np.std(I) * np.std(Q) + 1e-12)))),
        "dc_i": float(np.mean(I)),
        "dc_q": float(np.mean(Q)),
        "irr_db": image_rejection_ratio_db(x),
    }
