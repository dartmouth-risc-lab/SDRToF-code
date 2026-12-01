"""Core DSP tests: synthetic signals (always run) and short slices of shipped captures (skipped if absent).

Run from datasets_code/:  python -m pytest -q tests
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import sdrtof  # noqa: E402
from sdrtof import depth, filters, io, iq, pll  # noqa: E402

FS, FB, FC = 10e6, 10e3, 900e6


def tone(n, fs=FS, fb=FB, phase=None, amp=0.5):
    t = np.arange(n) / fs
    p = 0.0 if phase is None else phase
    return (amp * np.exp(1j * (2 * np.pi * fb * t + p))).astype(np.complex64)


# ---------------------------------------------------------------- io

def test_filename_parsing_all_eras(tmp_path):
    cases = {
        "rx_iq_sc16_10msps_TxRxFb_900_900_10_hacksaw_iter1_10s.bin": (10e6, 900e6, 10e3),
        "rx_iq_sc16_10msps_Fc1000_Fb10_3rods_10s.bin": (10e6, 1000e6, 10e3),
        "rx_iq_sc16_5msps_26_marker_5s.bin": (5e6, None, None),
    }
    for name, (fs, fc, fb) in cases.items():
        p = tmp_path / name
        np.zeros(8, np.int16).tofile(p)
        c = io.open_capture(p)
        assert (c.fs, c.tx_freq, c.fb) == (fs, fc, fb)
        assert c.n_samples == 4          # 8 int16 = 4 complex samples


def test_json_resolves_bin_next_to_it_and_prefers_applied(tmp_path):
    stem = "10msps_Fc900_Fb10_demo_1s"
    (np.arange(40, dtype=np.int16)).tofile(tmp_path / f"rx_iq_sc16_{stem}.bin")
    meta = {"files": {"iq_bin": "May07/elsewhere/does_not_exist.bin"},
            "requested": {"sample_rate_sps": 10e6, "tx_tone_freq_hz": 10e3},
            "applied": {"sample_rate_sps": 9.9e6, "tx_center_freq_hz": 900e6}}
    (tmp_path / f"run_metadata_{stem}.json").write_text(json.dumps(meta))
    c = io.open_capture(tmp_path / f"run_metadata_{stem}.json")
    assert c.bin_path.parent == tmp_path and c.fs == 9.9e6 and c.fb == 10e3


def test_load_iq_scaling_and_window(tmp_path):
    raw = np.array([32767, -32768, 0, 16384, 100, 200], np.int16)
    p = tmp_path / "rx_iq_sc16_1msps_x_1s.bin"
    raw.tofile(p)
    x, c = io.load_iq(p, t_start=1e-6, duration=2e-6)
    np.testing.assert_allclose(x, [0 + 0.5j, (100 + 200j) / 32768], rtol=1e-6)


# ---------------------------------------------------------------- iq

def test_iq_correction_recovers_known_imbalance():
    x = tone(100_000)
    g, phi = 1.7, -0.3
    I, Q = x.real, x.imag
    bad = (I + 0.01) + 1j * (g * (Q * np.cos(phi) + I * np.sin(phi)) - 0.02)
    est = iq.estimate_iq_correction(bad)
    assert est.g == pytest.approx(g, rel=1e-3) and est.phi == pytest.approx(phi, abs=1e-3)
    fixed = est.apply(bad)
    assert iq.iq_metrics(fixed)["irr_db"] > 60 > iq.iq_metrics(bad)["irr_db"]


# ---------------------------------------------------------------- filters

def test_decimate_rate_and_passband():
    x = tone(2_000_000, fb=FB)
    y, fs_out = filters.decimate(x, FS)
    assert fs_out == 156_250
    mid = y[len(y) // 4: 3 * len(y) // 4]
    assert np.abs(mid).mean() == pytest.approx(0.5, rel=1e-3)
    f = np.fft.fftfreq(len(mid), 1 / fs_out)[np.argmax(np.abs(np.fft.fft(mid)))]
    assert f == pytest.approx(FB, abs=fs_out / len(mid))


def test_decimate_matches_canonical_iq_filter():
    sys.path.insert(0, str(REPO))
    import IQ_Filter
    rng = np.random.default_rng(0)
    x = (rng.standard_normal(400_000) + 1j * rng.standard_normal(400_000)).astype(np.complex64)
    a, _ = filters.decimate(x, FS)
    b, _ = IQ_Filter.IQ_filter(x, FS, 156250.0, 20e3, 20.0, 5000, DECIM_FACTORS=[8, 4, 2])
    np.testing.assert_array_equal(a, b)


# ---------------------------------------------------------------- pll

def _notebook_pll(x, F_decim, fb, loop_bw, normalize):
    """Literal copy of the notebooks' process_phase_pll (with the paper / original theta)."""
    N = len(x)
    y = np.zeros(N, dtype=np.complex64)
    out = np.zeros(N)
    zeta = 0.707
    theta = (loop_bw / F_decim) / (zeta + 1 / (4 * zeta)) if normalize else loop_bw / F_decim
    alpha = (4 * zeta * theta) / (1 + 2 * zeta * theta + theta**2)
    beta = (4 * theta**2) / (1 + 2 * zeta * theta + theta**2)
    integrator = phase_estimate = 0.0
    for n in range(N):
        s = x[n] * np.exp(-1j * (2.0 * np.pi * fb * n / F_decim + phase_estimate))
        y[n] = s
        error = np.imag(s / np.abs(s)) if np.abs(s) > 0 else 0
        integrator += beta * error
        phase_estimate += alpha * error + integrator
        out[n] = np.angle(s)
    return y, out


@pytest.mark.parametrize("normalize", [True, False])
def test_pll_matches_notebook_implementation(normalize):
    fs = 156_250.0
    rng = np.random.default_rng(1)
    drift = np.cumsum(rng.standard_normal(20_000)) * 1e-3
    x = tone(20_000, fs=fs, phase=drift) + 0.01 * rng.standard_normal(20_000)
    _, p_ref = _notebook_pll(x.astype(np.complex64), fs, FB, 5.0, normalize)
    _, p = pll.process_phase_pll(x, fs, FB, 5.0, normalize=normalize)
    np.testing.assert_allclose(p, p_ref, atol=1e-5)


def test_pll_removes_slow_drift_keeps_fast_motion():
    fs = 156_250.0
    n = int(6 * fs)
    t = np.arange(n) / fs
    drift = 2.0 * t / t[-1] + 0.5 * np.sin(2 * np.pi * 0.2 * t)     # slow: should be tracked out
    vib = 0.05 * np.sin(2 * np.pi * 200 * t)                        # fast: must survive
    _, p = pll.process_phase_pll(tone(n, fs=fs, phase=drift + vib), fs, FB, 5.0)
    ss = int(1 * fs)
    resid = np.unwrap(p[ss:])
    assert np.ptp(resid - vib[ss:]) < 0.02
    assert np.std(resid) == pytest.approx(np.std(vib[ss:]), rel=0.05)


def test_loop_gain_normalisation_factor():
    a1, _ = pll.loop_gains(5, 1e4, normalize=False)
    a2, _ = pll.loop_gains(5, 1e4, normalize=True)
    assert a2 / a1 == pytest.approx(1 / (0.707 + 1 / (4 * 0.707)), rel=1e-3)


# ---------------------------------------------------------------- depth

def test_phase_to_depth_scale():
    assert depth.ambiguity_range_m(900e6) == pytest.approx(3e8 / 1.8e9)
    assert depth.phase_to_depth(np.array([2 * np.pi]), 900e6, unwrap=False)[0] == pytest.approx(3e8 / 1.8e9)  # one wrap = c/2f


def test_depth_noise_vs_bandwidth_white_noise():
    fs, sigma = 10_000.0, 1e-3
    ph = np.random.default_rng(2).standard_normal(int(40 * fs)) * sigma
    f, c = depth.depth_noise_vs_bandwidth(ph, fs, FC, FB)
    k = depth.rad_to_m(FC, FB)
    assert c[-1] == pytest.approx(sigma * k, rel=0.05)                          # full band = total std
    assert np.interp(fs / 4, f, c) == pytest.approx(sigma * k / np.sqrt(2), rel=0.05)


# ---------------------------------------------------------------- real data (short slices)

VGROOVE = REPO / "noise-analysis/iq_imbalance"


@pytest.mark.skipif(not list(VGROOVE.glob("run_metadata_*2v_20hz_10s.json")), reason="capture not present")
def test_fig4_iq_imbalance_on_shipped_capture():
    meta = next(VGROOVE.glob("run_metadata_*2v_20hz_10s.json"))
    x, c = sdrtof.load_iq(meta, t_start=0.25, duration=0.001)
    est = iq.estimate_iq_correction(x)
    assert est.g == pytest.approx(2.009, abs=2e-3) and est.phi == pytest.approx(-0.387, abs=2e-3)


LEAN = REPO / "noise-analysis/derived_lean/optical_loopback_150s_decimated_156k25_complex64.npy"


@pytest.mark.skipif(not LEAN.exists(), reason="decimated loopback not present")
def test_fig5_pll_reduces_phase_noise_on_loopback_slice():
    x = np.load(LEAN, mmap_mode="r")[: int(20 * 156_250)]
    _, p = pll.process_phase_pll(np.asarray(x), 156_250.0, FB, 5.0)
    p = np.unwrap(p[156_250:])
    raw = np.unwrap(np.angle(pll.downconvert(np.asarray(x), 156_250.0, FB)))[156_250:]
    assert np.std(p) < 0.004 and np.std(raw) > 3 * np.std(p)
