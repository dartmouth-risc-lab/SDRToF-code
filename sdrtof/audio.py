"""Phase -> audio, spectrograms and spectral gating; paper Sec. 6.1 / Fig. 7(b,c) and Supp. Sec. 4 / Supp. Figs. 4-5.

Two front ends turn a capture into a phase signal, because two different original notebooks made the audio figures:

1. `pll_phase_from_capture` (music/direct_mary/SDRToF_Notebook.ipynb and
   music/indirect_guitar_chipbag/usrp_analysis_RamM25.ipynb): skip 0.25 s, optional blind IQ correction on the
   first second, `sdrtof.filters.decimate` to 156.25 kS/s, drift-removing PLL (B_L = 5 Hz), drop the first 1 s
   (lock time), unwrap. `phase_to_audio` + `save_wav` then give the shipped WAVs (rawAudio_marylamb.wav,
   indirect_chipbag_phase_May07.wav) at 156.25 kHz.
2. `gating_phase_from_capture` (music/code/denoising_spectral_gating.ipynb, Supp. Figs. 4/5): its own IQ correction,
   mix to DC, /128 Kaiser chain to 78.125 kS/s, final FIR, a 10 Hz "rotation filter" instead of the PLL, unwrap,
   20 Hz - 20 kHz Butterworth band-pass, then `to_audio` (48 kHz, percentile normalisation) and `spectral_gate`.

Phase-to-audio maths: the displacement d(t) = K phi(t) (K = c / (4 pi (fc + fb))) of the vibrating surface is the
audio waveform up to a scale, so after removing DC/drift the phase itself is played back. All normalisations here
are peak or percentile scalings, so the absolute scale K does not matter for listening.

`spectral_gate` wraps noisereduce.reduce_noise with the arguments of the denoising notebook. NOTE: that notebook used
stationary=False. In noisereduce's non-stationary mode the noise threshold is estimated from y itself with a sliding
window (time_constant_s), and **y_noise and n_std_thresh_stationary are ignored**. The supplement (Supp. Sec. 4)
describes the stationary mode (threshold mu_n + k sigma_n from a separately recorded quiet capture, k = 1), which is
stationary=True. Both modes are exposed.
"""

from __future__ import annotations

from math import gcd
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import (butter, filtfilt, firwin, kaiserord, resample_poly, sosfiltfilt, stft,
                          upfirdn)

try:  # optional: only needed by spectral_gate
    import noisereduce as _nr
except ImportError:  # pragma: no cover
    _nr = None

HAVE_NOISEREDUCE = _nr is not None

AUDIO_FS = 48000                 # listening / gating rate used by the denoising notebook
PAPER_LOOP_BW = 5.0              # PLL loop bandwidth [Hz] in both audio notebooks
PAPER_T_LOCK = 1.0               # PLL lock time discarded [s]
PAPER_SKIP_S = 0.25              # start-up transient skipped [s]

# Arguments of noisereduce.reduce_noise in music/code/denoising_spectral_gating.ipynb
GATING_KW = dict(prop_decrease=0.95, n_std_thresh_stationary=1.0, freq_mask_smooth_hz=100,
                 time_mask_smooth_ms=50, n_fft=4096)


# ----------------------------------------------------------------------------------------------------------------
# Basic audio helpers (ported from the analysis notebooks)
# ----------------------------------------------------------------------------------------------------------------
def butter_filt(sig: np.ndarray, fs: float, btype: str, cutoff_hz, order: int = 4) -> np.ndarray:
    """Zero-phase Butterworth (filtfilt), as `butter_filt` in the notebooks."""
    nyq = 0.5 * fs
    wn = cutoff_hz / nyq if np.isscalar(cutoff_hz) else [c / nyq for c in cutoff_hz]
    b, a = butter(order, wn, btype=btype)
    return filtfilt(b, a, np.asarray(sig, dtype=np.float64))


def resample_audio(x: np.ndarray, fs_in: float, fs_out: float) -> np.ndarray:
    """Polyphase rational resampling fs_in -> fs_out (integer rates), e.g. 156250 -> 48000 (= 384/1250)."""
    up, down = int(fs_out), int(fs_in)
    g = gcd(up, down)
    return resample_poly(np.asarray(x, dtype=np.float64), up // g, down // g)


def phase_to_audio(phi: np.ndarray, fs_phi: float, audio_fs: float | None = None, mode: str = "phase",
                   hp_hz: float | None = 0.0, lp_hz: float | None = None, gain: float = 0.95,
                   speed: float = 1.0) -> tuple[np.ndarray, float]:
    """Phase readout -> float32 audio in [-1, 1] (port of `phase_to_audio` in SDRToF_Notebook.ipynb).

    Steps: unwrap, remove the mean, optionally differentiate (mode="ifreq": dphi/dt / 2pi), optional time-stretch,
    optional 4th-order zero-phase high-pass (hp_hz) and low-pass (lp_hz, only if < 0.49 fs), polyphase resample to
    audio_fs (None = keep fs_phi), then peak-normalise and multiply by `gain`.

    The defaults are the arguments the paper WAVs were made with (mode="phase", hp_hz=0, lp_hz=None, gain=0.95,
    audio_fs = fs_phi = 156250): i.e. only unwrap + mean removal + peak normalisation; the PLL is the high-pass.
    (The function's own defaults in the notebooks were hp_hz=60, lp_hz=10000, gain=0.9, but the call overrode them.)
    """
    phi = np.unwrap(np.asarray(phi, dtype=np.float64))
    phi = phi - np.mean(phi)
    if mode.lower() == "ifreq":
        x = np.diff(phi, prepend=phi[0]) * fs_phi / (2 * np.pi)
    elif mode.lower() == "phase":
        x = phi.copy()
    else:
        raise ValueError("mode must be 'phase' or 'ifreq'")
    fs_x = fs_phi
    if speed != 1.0 and speed > 0:
        n_new = max(int(len(x) / speed), 2)
        x = np.interp(np.linspace(0, len(x) - 1, n_new), np.arange(len(x)), x)
    if hp_hz is not None and hp_hz > 0:
        x = butter_filt(x, fs_x, "highpass", hp_hz)
    if lp_hz is not None and 0 < lp_hz < 0.49 * fs_x:
        x = butter_filt(x, fs_x, "lowpass", lp_hz)
    audio_fs = fs_phi if audio_fs is None else audio_fs
    x_audio = resample_audio(x, fs_x, audio_fs)
    peak = np.max(np.abs(x_audio)) + 1e-12
    return ((x_audio / peak) * gain).astype(np.float32), audio_fs


def to_audio(sig: np.ndarray, fs_in: float, fs_out: float = AUDIO_FS, gain: float = 0.90) -> np.ndarray:
    """Resample and normalise by the 99.5th percentile of |x|, clip to [-1, 1], times gain
    (port of `to_audio` in denoising_spectral_gating.ipynb; the gain is applied after clipping, as there)."""
    x = resample_audio(sig, fs_in, fs_out)
    peak = np.percentile(np.abs(x), 99.5) + 1e-12
    return np.clip(x / peak, -1.0, 1.0).astype(np.float32) * gain


def to_int16(x: np.ndarray) -> np.ndarray:
    """float in [-1, 1] -> int16 PCM exactly as the notebooks' save_wav: int16(clip(x) * 32767) (truncation)."""
    return np.int16(np.clip(np.asarray(x, dtype=np.float32), -1.0, 1.0) * 32767)


def save_wav(path: str | Path, x_audio: np.ndarray, fs: float) -> Path:
    """Write float audio in [-1, 1] as 16-bit PCM WAV at integer rate int(fs). Returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(path), int(fs), to_int16(x_audio))
    return path


def read_wav(path: str | Path, mono: bool = True) -> tuple[np.ndarray, int]:
    """Read a WAV as float64 in [-1, 1] (int16 / int32 / float); stereo is averaged to mono if `mono`."""
    fs, d = wavfile.read(str(path))
    if np.issubdtype(d.dtype, np.integer):
        d = d.astype(np.float64) / float(np.iinfo(d.dtype).max + 1)
    d = d.astype(np.float64)
    if mono and d.ndim == 2:
        d = d.mean(axis=1)
    return d, int(fs)


# ----------------------------------------------------------------------------------------------------------------
# Front end 1: PLL path (Fig. 7(b,c) WAVs)
# ----------------------------------------------------------------------------------------------------------------
def pll_phase_from_capture(path: str | Path, seconds: float, skip_s: float = PAPER_SKIP_S,
                           iq_cal_s: float | None = None, loop_bw: float = PAPER_LOOP_BW,
                           t_lock: float = PAPER_T_LOCK, normalize_pll: bool = False,
                           load_margin_s: float = 0.75) -> tuple[np.ndarray, float]:
    """Capture -> unwrapped, PLL-corrected phase [rad] at 156.25 kS/s, lock time removed.

    Reproduces the processing of SDRToF_Notebook.ipynb (iq_cal_s=None) and usrp_analysis_RamM25.ipynb
    (iq_cal_s=1.0, USE_DECIMATED=True): skip `skip_s`, blind IQ correction estimated on the first `iq_cal_s`
    seconds (Supp. eqs. 7-9), decimate (paper Fig. 13/14 chain), PLL on the first `seconds` of decimated samples,
    drop `t_lock`. The output therefore lasts seconds - t_lock.

    Only skip_s + seconds + load_margin_s of the capture are read (memory-mapped); the FIR chain is causal, so the
    first `seconds` of output are the same as when the whole file is decimated (as the notebooks did).

    normalize_pll=False is the un-normalised loop gain (theta = B_L / f_d) that produced the shipped WAVs;
    True is the paper's normalised form (see sdrtof.pll). Returns (phase, fs_decimated).
    """
    from .filters import decimate
    from .io import load_iq
    from .iq import estimate_iq_correction
    from .pll import process_phase_pll

    x, cap = load_iq(path, skip_s, seconds + load_margin_s)
    if iq_cal_s:
        x = estimate_iq_correction(x[: int(iq_cal_s * cap.fs)]).apply(x)
    y, fsd = decimate(x, cap.fs)
    del x
    md = int(seconds * fsd)
    if len(y) < md:
        raise ValueError(f"only {len(y) / fsd:.2f} s after decimation; capture too short for seconds={seconds}")
    y_corr, _ = process_phase_pll(y[:md], fsd, cap.fb, loop_bw, normalize=normalize_pll)
    return np.unwrap(np.angle(y_corr[int(t_lock * fsd):])), fsd


# ----------------------------------------------------------------------------------------------------------------
# Front end 2: rotation-filter path of denoising_spectral_gating.ipynb (Supp. Figs. 4/5)
# ----------------------------------------------------------------------------------------------------------------
GATING_FACTORS = (4, 4, 4, 2)    # /128 -> 78125 Hz
GATING_BW = 30e3                 # kept bandwidth [Hz]
GATING_ATTN_DB = 100
GATING_FC_REF_HZ = 10.0          # rotation (drift) filter cutoff [Hz]
GATING_HP_HZ, GATING_LP_HZ, GATING_ORDER = 20.0, 20000.0, 6


def gating_iq_correct(x: np.ndarray) -> np.ndarray:
    """IQ correction exactly as `iq_correct` in denoising_spectral_gating.ipynb (whole window, DC removed).

    alpha = sqrt(P_II/P_QQ), phi = asin(P_IQ / sqrt(P_II P_QQ)), Q' = (I sin(phi) + Q) / (alpha cos(phi)).
    Note: the sign of the I sin(phi) term and the use of alpha (= 1/g) are the opposite of Supp. eq. (9)
    (`sdrtof.iq`); this is kept for fidelity. For the shipped direct-speaker captures the imbalance is ~0.1 % / 0.04 deg,
    so the difference is negligible.
    """
    I = np.real(x).astype(np.float64)
    Q = np.imag(x).astype(np.float64)
    I -= I.mean()
    Q -= Q.mean()
    p_ii, p_qq, p_iq = np.mean(I ** 2), np.mean(Q ** 2), np.mean(I * Q)
    alpha = np.sqrt(p_ii / p_qq)
    phi = np.arcsin(np.clip(p_iq / np.sqrt(p_ii * p_qq), -1.0, 1.0))
    q_c = (I * np.sin(phi) + Q) / (np.cos(phi) * alpha)
    return (I + 1j * q_c).astype(np.complex64)


def _kaiser_lpf(fs, fp, fsb, atten_db=100):
    nyq = 0.5 * fs
    ntaps, beta = kaiserord(atten_db, (fsb - fp) / nyq)
    if ntaps % 2 == 0:
        ntaps += 1
    return firwin(ntaps, 0.5 * (fp + fsb) / nyq, window=("kaiser", beta))


def _gating_decimate(x, fs, factors=GATING_FACTORS, bw=GATING_BW, atten_db=GATING_ATTN_DB):
    for m in factors:
        fs_out = fs / m
        nyq_out = 0.5 * fs_out
        taps = _kaiser_lpf(fs, min(bw * 1.25, 0.9 * nyq_out), nyq_out, atten_db)
        y = upfirdn(taps, x, 1, m)
        gd = int(np.ceil((len(taps) - 1) / 2 / m))
        x, fs = (y[gd:-gd] if 2 * gd < len(y) else y), fs_out
    return x, fs


def gating_phase_from_capture(path: str | Path, skip_s: float, window_s: float | None,
                              bandpass: bool = True) -> tuple[np.ndarray, float]:
    """Capture -> drift-free phase [rad] at 78.125 kS/s, as in denoising_spectral_gating.ipynb.

    IQ-correct the [skip_s, skip_s + window_s) window (`gating_iq_correct`), mix fb to DC, /128 Kaiser chain,
    final Kaiser LPF (filtfilt, 30 -> 31 kHz), then the "rotation filter": m = 4th-order 10 Hz Butterworth low-pass
    (zero-phase) of the complex baseband, y_rot = y conj(m)/|m| (samples with |m| or |y| < 0.1 median set to 0), which
    removes slow drift like the PLL does. Unwrap, remove the mean, and if `bandpass` apply the 6th-order
    20 Hz - 20 kHz Butterworth band-pass (sosfiltfilt). The notebook band-passes the speaker capture but NOT the
    static (noise) capture, so call it with bandpass=False for the noise reference. window_s=None = to the end.
    """
    from .io import load_iq

    x, cap = load_iq(path, skip_s, window_s)
    x = gating_iq_correct(x)
    n = np.arange(len(x), dtype=np.float64)
    x = x * np.exp(-1j * 2 * np.pi * cap.fb * n / cap.fs).astype(np.complex64)
    del n
    y_d, fs_f = _gating_decimate(x, cap.fs)
    del x
    y = filtfilt(_kaiser_lpf(fs_f, GATING_BW, GATING_BW + 1000, GATING_ATTN_DB), [1.0], y_d)
    m = sosfiltfilt(butter(4, GATING_FC_REF_HZ, btype="low", fs=fs_f, output="sos"), y)
    mag_m, mag_y = np.abs(m), np.abs(y)
    valid = (mag_m > 0.1 * np.median(mag_m)) & (mag_y > 0.1 * np.median(mag_y))
    y_rot = np.zeros_like(y)
    y_rot[valid] = y[valid] * np.conj(m[valid]) / (mag_m[valid] + 1e-12)
    phi = np.unwrap(np.angle(y_rot))
    phi -= np.mean(phi)
    if bandpass:
        phi = sosfiltfilt(butter(GATING_ORDER, GATING_HP_HZ, btype="highpass", fs=fs_f, output="sos"), phi)
        phi = sosfiltfilt(butter(GATING_ORDER, GATING_LP_HZ, btype="lowpass", fs=fs_f, output="sos"), phi)
    return phi, fs_f


# ----------------------------------------------------------------------------------------------------------------
# Spectral gating (Supp. Sec. 4)
# ----------------------------------------------------------------------------------------------------------------
def spectral_gate(y: np.ndarray, sr: float, y_noise: np.ndarray | None = None, stationary: bool = False,
                  **overrides) -> np.ndarray:
    """noisereduce.reduce_noise with the denoising notebook's arguments (`GATING_KW`), returns float32.

    stationary=False (default) is what produced the paper audio and Supp. Fig. 4: the threshold is estimated from y
    itself (sliding window, time_constant_s = 2 s); **y_noise and n_std_thresh_stationary are then ignored**, so the
    quiet capture has no effect. stationary=True is the method described in Supp. Sec. 4: tau[f] = mu_n[f] +
    k sigma_n[f] from the STFT of y_noise (k = n_std_thresh_stationary = 1), soft mask smoothed over 100 Hz x 50 ms,
    M_final = p M + (1 - p) with p = prop_decrease = 0.95, N_FFT = 4096 (11.7 Hz bins at 48 kHz).
    Keyword `overrides` replace entries of GATING_KW or add other reduce_noise arguments.
    """
    if _nr is None:
        raise ImportError("spectral_gate needs the optional 'noisereduce' package (pip install noisereduce)")
    kw = {**GATING_KW, **overrides}
    if stationary and y_noise is None:
        raise ValueError("stationary=True needs a y_noise (quiet capture) clip")
    out = _nr.reduce_noise(y=np.asarray(y, dtype=np.float64), sr=int(sr), stationary=stationary,
                           y_noise=None if y_noise is None else np.asarray(y_noise, dtype=np.float64), **kw)
    return np.asarray(out, dtype=np.float32)


def noise_threshold(y_noise: np.ndarray, n_fft: int = GATING_KW["n_fft"], k: float = 1.0) -> np.ndarray:
    """tau[f] = mu_n[f] + k sigma_n[f] in dB of the quiet capture's STFT magnitude (Supp. Sec. 4), for display.

    Uses hop n_fft/4 and a Hann window like noisereduce; returns tau in dB per rfft bin (length n_fft/2 + 1).
    """
    _, _, z = stft(np.asarray(y_noise, dtype=np.float64), nperseg=n_fft, noverlap=n_fft - n_fft // 4,
                   window="hann")
    mag_db = 20 * np.log10(np.abs(z) + 1e-12)
    return mag_db.mean(axis=1) + k * mag_db.std(axis=1)


# ----------------------------------------------------------------------------------------------------------------
# Spectrograms
# ----------------------------------------------------------------------------------------------------------------
def spectrogram_db(x: np.ndarray, fs: float, nperseg: int = 2048, noverlap: int = 1792, peak_normalize=True):
    """Linear-frequency STFT magnitude in dB, as the Supp. Fig. 4 / Fig. 7 "Mary" panels (Hann, 2048 / 1792).

    Returns (f [Hz], t [s], S_dB[f, t]); the signal is peak-normalised first, as in the notebook.
    """
    x = np.asarray(x, dtype=np.float64)
    if peak_normalize:
        x = x / (np.max(np.abs(x)) + 1e-8)
    f, t, z = stft(x, fs=fs, nperseg=nperseg, noverlap=noverlap, window="hann")
    return f, t, 20 * np.log10(np.maximum(np.abs(z), 1e-12))


def _hz_to_mel(f):
    return 2595.0 * np.log10(1.0 + np.asarray(f, dtype=np.float64) / 700.0)


def _mel_to_hz(m):
    return 700.0 * (10.0 ** (np.asarray(m, dtype=np.float64) / 2595.0) - 1.0)


def mel_filterbank(sr: float, n_fft: int, n_mels: int = 128, fmin: float = 0.0, fmax: float | None = None):
    """Triangular HTK-mel filterbank, shape (n_mels, n_fft//2 + 1), area-normalised (Slaney norm)."""
    fmax = sr / 2 if fmax is None else fmax
    freqs = np.linspace(0, sr / 2, n_fft // 2 + 1)
    edges = _mel_to_hz(np.linspace(_hz_to_mel(fmin), _hz_to_mel(fmax), n_mels + 2))
    fb = np.zeros((n_mels, len(freqs)))
    for i in range(n_mels):
        lo, c, hi = edges[i], edges[i + 1], edges[i + 2]
        up = (freqs - lo) / max(c - lo, 1e-12)
        down = (hi - freqs) / max(hi - c, 1e-12)
        fb[i] = np.maximum(0, np.minimum(up, down)) * (2.0 / (hi - lo))
    return fb, edges[1:-1]


def mel_spectrogram(x: np.ndarray, sr: float, n_fft: int = 2048, hop: int = 512, n_mels: int = 128,
                    fmin: float = 0.0, fmax: float | None = None, ref: str = "max"):
    """Mel power spectrogram in dB (Fig. 7 guitar panels, 0 - 16 kHz).

    Hann STFT (n_fft, hop), power |X|^2 through `mel_filterbank`, 10 log10, referenced to the maximum (ref="max",
    like librosa.power_to_db(ref=np.max)) or absolute (ref=None). Returns (mel centre freqs [Hz], t [s], S_dB).
    Pure numpy/scipy, so librosa is not required.
    """
    x = np.asarray(x, dtype=np.float64)
    _, t, z = stft(x, fs=sr, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    fb, centres = mel_filterbank(sr, n_fft, n_mels, fmin, fmax)
    s = fb @ (np.abs(z) ** 2)
    s_db = 10 * np.log10(np.maximum(s, 1e-20))
    if ref == "max":
        s_db -= s_db.max()
    return centres, t, s_db


def align_lag(a: np.ndarray, b: np.ndarray, fs: float, band=(100.0, 2000.0), nperseg: int = 1024,
              hop: int = 256) -> float:
    """Lag [s] of b relative to a from cross-correlating their band-limited log-energy envelopes.

    Positive lag: b starts later than a (shift b by -lag to align). Used to line up the optical and microphone
    recordings, which were not time-synchronised.
    """
    def env(x):
        f, _, z = stft(np.asarray(x, dtype=np.float64), fs=fs, nperseg=nperseg, noverlap=nperseg - hop)
        sel = (f >= band[0]) & (f <= band[1])
        e = np.log10(np.sum(np.abs(z[sel]) ** 2, axis=0) + 1e-12)
        return (e - e.mean()) / (e.std() + 1e-12)
    ea, eb = env(a), env(b)
    c = np.correlate(eb, ea, mode="full")
    return (np.argmax(c) - (len(ea) - 1)) * hop / fs
