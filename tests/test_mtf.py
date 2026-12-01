"""Tests for sdrtof.mtf (Supp. Fig. 2). Synthetic tests always run; real-data tests need the shipped depth maps.

Run from datasets_code/:  python -m pytest -q tests/test_mtf.py
"""

import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from sdrtof import mtf  # noqa: E402

FIG2 = REPO / "supplementary" / "lateral-resolution-fig2"
X_DEPTH = FIG2 / "x_fast_axis" / "rx_iq_sc16_10msps_Fc900_Fb10_100hz_1hz_2v_2v_7degSlantEdge_20_25_5mm_10s_gaussian" / "depth_crop.npy"
Y_DEPTH = (FIG2 / "y_slow_axis" / "rx_iq_sc16_10msps_Fc900_Fb10_100hz_1hz_2v_2v_slantedEdge_Y_20_25_5mm_iter1_10s_gaussian"
           / "depth_crop_range_adjusted.npy")


def test_pinned_pixel_pitch():
    assert mtf.DX_MM_PER_PIXEL == pytest.approx(0.03218, abs=5e-6)     # 32.18 um/px
    assert mtf.DY_MM_PER_PIXEL == pytest.approx(0.05226, abs=5e-6)     # 52.26 um/px
    assert mtf.pixel_pitch_mm(11.0, 500) == pytest.approx(1.0)


def test_edge_crossing_subpixel():
    p = np.array([0.0, 0.0, 1.0, 3.0, 4.0, 4.0])
    assert mtf.edge_crossing(p, 2.0) == pytest.approx(2.5)
    assert np.isnan(mtf.edge_crossing(np.zeros(5), 1.0))


def test_gaussian_mtf50_formula():
    s = 0.25
    f = mtf.gaussian_mtf50(s)
    assert np.exp(-2 * np.pi ** 2 * s ** 2 * f ** 2) == pytest.approx(0.5)


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("sigma_mm", [0.2, 0.3])
def test_synthetic_gaussian_edge(axis, sigma_mm):
    """Blurred slanted edge with a known Gaussian PSF -> analytic MTF50 within 3 %."""
    pitch, angle = 0.032, 5.0
    img = mtf.synthetic_slanted_edge(shape=(200, 250), pitch_mm=pitch, sigma_mm=sigma_mm, angle_deg=angle, axis=axis)
    r = mtf.slanted_edge_mtf(img, pitch, axis=axis)
    assert r.slope == pytest.approx(np.tan(np.radians(angle)), rel=1e-3)
    assert r.mtf50 == pytest.approx(mtf.gaussian_mtf50(sigma_mm), rel=0.03)
    assert r.mtf[0] == pytest.approx(1.0)
    assert r.mtf50 < r.nyquist


def test_synthetic_noisy_edge():
    img = mtf.synthetic_slanted_edge(sigma_mm=0.3, noise=0.05, seed=1)
    r = mtf.slanted_edge_mtf(img, 0.032, axis="x")
    assert r.mtf50 == pytest.approx(mtf.gaussian_mtf50(0.3), rel=0.05)


def test_offset_and_sign_invariance():
    img = mtf.synthetic_slanted_edge(sigma_mm=0.3)
    a = mtf.slanted_edge_mtf(img, 0.032).mtf50
    b = mtf.slanted_edge_mtf(7.0 - np.fliplr(img), 0.032).mtf50
    assert a == pytest.approx(b, rel=1e-6)


def test_mtf50_bounded_by_nyquist():
    f = np.linspace(0, 20, 201)
    m = np.where(f < 15, 1.0, 0.0)           # only drops after Nyquist = 10
    with pytest.raises(ValueError):
        mtf.mtf50(f, m, nyquist=10.0)


def test_bar_crossing_samples():
    x = np.zeros(10_000)
    x[3000:7000] = 1.0
    x += np.random.default_rng(0).normal(0, 0.05, x.size)
    i0, i1, _ = mtf.bar_crossing_samples(x, smooth_samples=51)
    assert abs((i1 - i0) - 4000) <= 2


@pytest.mark.skipif(not X_DEPTH.exists(), reason="shipped X depth map not present")
def test_paper_x_mtf50():
    d = np.fliplr(np.load(X_DEPTH) * 1e3)
    d = np.nanmax(d) - d
    r = mtf.slanted_edge_mtf(d, mtf.DX_MM_PER_PIXEL, axis="x")
    assert r.mtf50 == pytest.approx(0.2981, abs=5e-5)
    assert r.smallest_feature_mm == pytest.approx(1.677, abs=1e-3)


@pytest.mark.skipif(not Y_DEPTH.exists(), reason="shipped Y depth map not present")
def test_paper_y_mtf50():
    d = np.load(Y_DEPTH)[50:200, 25:200] * 1e3
    r = mtf.slanted_edge_mtf(d, mtf.DY_MM_PER_PIXEL, axis="y")
    assert r.mtf50 == pytest.approx(0.7030, abs=5e-5)
    assert r.smallest_feature_mm == pytest.approx(0.711, abs=1e-3)
