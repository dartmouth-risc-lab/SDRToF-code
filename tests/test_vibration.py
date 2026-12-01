"""Tests for sdrtof.vibration: synthetic signals (always run) and short slices of shipped captures (skipped if absent).

Run from datasets_code/:  python -m pytest -q tests/test_vibration.py
"""

import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import sdrtof  # noqa: E402
from sdrtof import vibration as vib  # noqa: E402
from sdrtof.depth import rad_to_m  # noqa: E402

FS_DEC, FB, FC = 156250.0, 10e3, 900e6


def test_phase_to_displacement_scale_and_unwrap():
    k_mm = rad_to_m(FC, FB) * 1e3
    phase = np.linspace(0, 6 * np.pi, 1000)
    d = vib.phase_to_displacement_mm(np.angle(np.exp(1j * phase)), FC, FB)
    np.testing.assert_allclose(d, phase * k_mm, atol=1e-9)
    assert 26.0 < k_mm < 26.6          # ~26.5 mm per radian at 900 MHz


def test_pll_displacement_recovers_sine():
    # 300 Hz, 1.5 mm amplitude motion on top of a slow 0.2 Hz drift, at the decimated rate
    n = int(3.0 * FS_DEC)
    t = np.arange(n) / FS_DEC
    k_m = rad_to_m(FC, FB)
    disp_m = 1.5e-3 * np.sin(2 * np.pi * 300 * t)
    phase = disp_m / k_m + 0.5 * np.sin(2 * np.pi * 0.2 * t)
    x = (0.3 * np.exp(1j * (2 * np.pi * FB * t + phase))).astype(np.complex64)
    tt, d = vib.pll_displacement(x, FS_DEC, FC, FB, loop_bw=5.0, t_lock=1.0)
    assert len(d) == n - int(FS_DEC) and tt[0] == 0.0
    assert abs(vib.tone_amplitude(d, FS_DEC, 300.0) - 1.5) < 0.02
    assert abs(vib.dominant_frequency(d, FS_DEC, 100, 1000) - 300.0) < 0.1


def test_velocity_of_sine():
    f, a_mm = 50.0, 11.0                              # Hackzall-like: 22 mm stroke at 50 Hz
    t = np.arange(int(0.2 * FS_DEC)) / FS_DEC
    v = vib.velocity_m_per_s(a_mm * np.sin(2 * np.pi * f * t), FS_DEC)
    np.testing.assert_allclose(v[1:-1], 2 * np.pi * f * a_mm * 1e-3 * np.cos(2 * np.pi * f * t[1:-1]), atol=1e-4)


def test_butter_filtfilt_lowpass_zero_phase():
    t = np.arange(int(0.5 * FS_DEC)) / FS_DEC
    slow, fast = np.sin(2 * np.pi * 50 * t), 0.5 * np.sin(2 * np.pi * 10e3 * t)
    y = vib.butter_filtfilt(slow + fast, FS_DEC, 2000.0)
    mid = slice(1000, -1000)
    assert np.max(np.abs(y[mid] - slow[mid])) < 1e-3   # passes 50 Hz with no delay, removes 10 kHz


def test_dominant_frequency_subbin_and_band():
    fs, n = 156250.0, 2 ** 16
    t = np.arange(n) / fs
    x = np.sin(2 * np.pi * 427.2 * t) + 0.1 * np.sin(2 * np.pi * 2647.0 * t)
    assert abs(vib.dominant_frequency(x, fs, 300, 600) - 427.2) < 0.3       # bin width 2.4 Hz
    assert abs(vib.dominant_frequency(x, fs, 2000, 3000) - 2647.0) < 0.3


def test_spectrum_and_spectrogram_shapes():
    rng = np.random.default_rng(0)
    x = rng.standard_normal(20000)
    f, m = vib.spectrum_db(x, 1000.0)
    assert len(f) == len(m) == 10001 and f[-1] == 500.0
    f, t, p = vib.spectrogram_db(x, 1000.0, nfft=256, noverlap=128)
    assert p.shape == (len(f), len(t)) and len(f) == 129


def test_detect_impact_on_decaying_ring():
    fs = 20000.0
    t = np.arange(int(4 * fs)) / fs
    rng = np.random.default_rng(1)
    x = 0.05 * rng.standard_normal(len(t))
    hit = 1.5
    ring = np.where(t >= hit, np.exp(-(t - hit) / 0.8) * np.sin(2 * np.pi * 426 * (t - hit)), 0.0)
    assert abs(vib.detect_impact(x + ring, fs) - hit) <= 0.011
    assert np.isnan(vib.detect_impact(x, fs))


# ---------------------------------------------------------------- real data (short slices)

MT = REPO / "power-tools/multitool_fig8a-d/rx_iq_sc16_10msps_TxRxFb_900_900_10_multitool_iter2_5s.bin"
TF = REPO / "tuning-fork/rx_iq_sc16_10msps_TxRxFb_900_900_10_426hz_iter1_25s.bin"


@pytest.mark.skipif(not MT.exists(), reason="multitool capture not present")
def test_multitool_fundamental_near_300hz():
    x, cap = sdrtof.load_iq(MT, 0.1, 2.5)
    y, fs = sdrtof.decimate(x, cap.fs)
    _, d = vib.pll_displacement(y, fs, cap.tx_freq, cap.fb)
    assert abs(vib.dominant_frequency(d, fs, 100, 1000) - 300.0) < 3.0
    w = int(0.05 * fs)                                   # 50 ms windows, as in Fig. 8(b)
    lp = vib.butter_filtfilt(d, fs, 2000.0)
    ptp = np.median([np.ptp(lp[i:i + w]) for i in range(w, len(lp) - 2 * w, w)])
    assert 2.5 < ptp < 4.0                               # ~3.1 mm peak-to-peak


@pytest.mark.skipif(not TF.exists(), reason="tuning-fork capture not present")
def test_tuning_fork_clang_mode():
    # file time 7.0-10.5 s: 1 s of PLL lock is dropped, the 7(a) Y strike is at ~8.5 s file time
    x, cap = sdrtof.load_iq(TF, 7.0, 3.5)
    y, fs = sdrtof.decimate(x, cap.fs)
    _, d = vib.pll_displacement(y, fs, cap.tx_freq, cap.fb)
    hit = vib.detect_impact(vib.butter_filtfilt(d, fs, 5000.0), fs)
    seg = d[int((hit + 0.05) * fs):]
    assert abs(vib.dominant_frequency(seg, fs, 300, 700) - 427.2) < 1.0
    assert abs(vib.dominant_frequency(seg, fs, 2000, 3500) - 2647.0) < 5.0
