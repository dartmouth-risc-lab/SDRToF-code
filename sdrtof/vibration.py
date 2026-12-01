"""Vibration / velocimetry helpers, paper Sec. 6.1 (Fig. 7(a), Fig. 1(c)) and Sec. 6.2 (Fig. 8, Fig. 1(a)).

Ported from the analysis notebooks that made those figures
(tuning-fork/usrp_analysis_RamF25_tuningFork.ipynb, power-tools/*/usrp_analysis_RamF25_{multitool,hacksaw}.ipynb).
The processing chain in all three is:

    decimated IQ (156.25 kS/s, or 78.125 kS/s for the Hackzall)
      -> PLL at fb with B_L = 5 Hz, drop the first t_lock = 1 s       (sdrtof.pll, paper Sec. 5)
      -> unwrap(angle(PLL output)) * K,  K = c / (4 pi (fc + fb))     (paper eq. 5, sdrtof.depth)
      -> optional 4th-order Butterworth low-pass, zero phase (filtfilt)
      -> velocity v = d(displacement)/dt by central differences (np.gradient)
      -> Hann-windowed FFT magnitude in dB, and matplotlib-style PSD spectrogram.

Units: displacement in mm, velocity in m/s, time in s, frequency in Hz (as in the paper figures).
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, filtfilt

from .depth import rad_to_m
from .pll import process_phase_pll


# ---------------------------------------------------------------- phase -> displacement

def phase_to_displacement_mm(phase: np.ndarray, fc: float, fb: float = 0.0, unwrap: bool = True) -> np.ndarray:
    """Displacement [mm] = unwrap(phase) * c / (4 pi (fc + fb)) * 1e3 (paper eq. 5).

    A positive value means the round-trip path got longer (target moved away). At 900 MHz one radian is ~26.5 mm.
    """
    p = np.unwrap(phase) if unwrap else np.asarray(phase)
    return p * rad_to_m(fc, fb) * 1e3


def pll_displacement(x_dec: np.ndarray, fs: float, fc: float, fb: float, loop_bw: float = 5.0,
                     t_lock: float = 1.0, normalize: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Decimated IQ -> (t [s], displacement [mm]) exactly as the vibration notebooks do it.

    The PLL (loop bandwidth `loop_bw` Hz) removes slow drift; the first `t_lock` seconds (lock acquisition) are
    dropped and t = 0 is the first kept sample. The phase is unwrap(angle(PLL output)), converted with eq. 5.
    """
    y, _ = process_phase_pll(x_dec, fs, fb, loop_bw, normalize=normalize)
    ss = int(t_lock * fs)
    d = phase_to_displacement_mm(np.angle(y[ss:]), fc, fb)
    return np.arange(len(d)) / fs, d


# ---------------------------------------------------------------- filtering and differentiation

def butter_filtfilt(x: np.ndarray, fs: float, cutoff, btype: str = "low", order: int = 4) -> np.ndarray:
    """Zero-phase Butterworth filter (scipy butter(order, cutoff / (fs/2)) + filtfilt), as in the notebooks.

    `cutoff` is in Hz (a pair for btype="band"). Fig. 8(b) uses a 2 kHz low-pass; the Hackzall notebook used 200 Hz.
    """
    wn = np.asarray(cutoff, dtype=float) / (fs / 2)
    b, a = butter(order, wn, btype=btype)
    return filtfilt(b, a, x)


def velocity_m_per_s(disp_mm: np.ndarray, fs: float) -> np.ndarray:
    """Instantaneous velocity [m/s] from displacement [mm] by second-order central differences (np.gradient).

    Differentiation multiplies noise by 2 pi f, so low-pass the displacement first (Fig. 8(c), (g)).
    """
    return np.gradient(np.asarray(disp_mm, dtype=float), 1.0 / fs) * 1e-3


# ---------------------------------------------------------------- spectra

def spectrum_db(x: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """One-sided Hann-windowed FFT magnitude, 20 log10 |X| (no normalisation), as in the notebooks' plot_fft.

    The absolute dB level depends on the record length; only relative levels are meaningful (Fig. 8(d), (h)).
    """
    x = np.asarray(x, dtype=float)
    X = np.fft.rfft(x * np.hanning(len(x)))
    return np.fft.rfftfreq(len(x), 1.0 / fs), 20 * np.log10(np.maximum(np.abs(X), 1e-12))


def spectrogram_db(x: np.ndarray, fs: float, nfft: int = 2048, noverlap: int | None = None
                   ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(freqs [Hz], times [s], PSD [dB/Hz]) with the settings of matplotlib's specgram(mode='psd', Hann window).

    This is what `ax.specgram(x, NFFT=nfft, Fs=fs, noverlap=noverlap, window=np.hanning(nfft))` draws, returned
    as arrays so peaks can be read off. Times are segment centres relative to x[0].
    """
    from matplotlib import mlab
    noverlap = nfft // 2 if noverlap is None else noverlap
    P, f, t = mlab.specgram(np.asarray(x, dtype=float), NFFT=nfft, Fs=fs, noverlap=noverlap,
                            window=np.hanning(nfft), mode="psd")
    return f, t, 10 * np.log10(np.maximum(P, 1e-30))


def dominant_frequency(x: np.ndarray, fs: float, fmin: float = 0.0, fmax: float | None = None) -> float:
    """Frequency [Hz] of the largest spectral peak in [fmin, fmax], refined by parabolic interpolation of the
    log-magnitude of the Hann-windowed FFT (resolution well below the bin width fs / len(x))."""
    x = np.asarray(x, dtype=float)
    x = x - x.mean()
    X = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1.0 / fs)
    band = np.flatnonzero((f >= fmin) & (f <= (fs / 2 if fmax is None else fmax)))
    k = band[np.argmax(X[band])]
    if 0 < k < len(X) - 1:
        a, b, c = np.log(X[k - 1:k + 2] + 1e-30)
        den = a - 2 * b + c
        delta = 0.5 * (a - c) / den if den != 0 else 0.0
    else:
        delta = 0.0
    return float((k + delta) * fs / len(x))


def tone_amplitude(x: np.ndarray, fs: float, f: float) -> float:
    """Amplitude of the sinusoid at frequency `f` [Hz] in `x`, by least squares on [cos, sin, 1].

    Used to read the "+-0.55 mm" fundamental of the tuning fork off a short zoom window (Fig. 7(a)), where
    peak-to-peak would also include broadband noise.
    """
    x = np.asarray(x, dtype=float)
    t = np.arange(len(x)) / fs
    A = np.column_stack([np.cos(2 * np.pi * f * t), np.sin(2 * np.pi * f * t), np.ones_like(t)])
    (c, s, _), *_ = np.linalg.lstsq(A, x, rcond=None)
    return float(np.hypot(c, s))


# ---------------------------------------------------------------- impacts

def short_time_rms(x: np.ndarray, fs: float, win_s: float = 0.01) -> tuple[np.ndarray, np.ndarray]:
    """(t [s], RMS) of mean-removed `x` in non-overlapping windows of `win_s` seconds (window centres)."""
    n = max(1, int(round(win_s * fs)))
    m = len(x) // n
    blocks = np.asarray(x[: m * n], dtype=float).reshape(m, n)
    rms = np.sqrt(np.mean((blocks - blocks.mean(axis=1, keepdims=True)) ** 2, axis=1))
    return (np.arange(m) + 0.5) * n / fs, rms


def detect_impact(x: np.ndarray, fs: float, win_s: float = 0.01, k: float = 5.0) -> float:
    """Time [s] of the first strike: first window whose short-time RMS exceeds k times the median RMS of the record.

    Use it on band-limited displacement (e.g. a 5 kHz low-pass, which removes the residual 10 kHz fb spur): the
    struck tuning forks jump from ~50 um RMS to several hundred um. Returns NaN if no window crosses the threshold.
    """
    t, rms = short_time_rms(x, fs, win_s)
    hit = np.flatnonzero(rms > k * np.median(rms))
    return float(t[hit[0]] - 0.5 * win_s) if hit.size else float("nan")
