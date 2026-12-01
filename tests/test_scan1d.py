"""Tests for sdrtof.scan1d (Fig. 9): synthetic line scans (always run) + shipped fan-blade capture (skipped if absent).

Run from datasets_code/:  python -m pytest -q tests/test_scan1d.py
"""

import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from sdrtof import scan1d  # noqa: E402

FAN = REPO / "scan-1d" / "fan_blade"
FAN_BIN = FAN / "rx_iq_sc16_10msps_TxRxFb_900_900_10_motor_ndf_atten_200hz_2vpp_10s.bin"


def test_galvo_position_range_and_period():
    t = np.linspace(0, 0.01, 10001)
    x = scan1d.galvo_position(t, 200.0, 500, 0.0)
    assert x.min() >= 0 and x.max() <= 499
    assert np.isclose(x[0], 249.5)                      # sin(0) -> centre
    assert np.isclose(scan1d.galvo_position(1.25e-3, 200.0, 500), 499)   # quarter period -> right edge
    assert np.allclose(scan1d.galvo_position(t + 1 / 200, 200.0, 500), x)


def test_bin_samples_matches_add_at():
    rng = np.random.default_rng(0)
    rows = rng.integers(0, 20, 50_000)
    cols = rng.integers(0, 30, 50_000)
    v = rng.normal(size=50_000)
    img, cnt = scan1d.bin_samples(v, rows, cols, (20, 30))
    s = np.zeros((20, 30)); c = np.zeros((20, 30), int)
    np.add.at(s, (rows, cols), v); np.add.at(c, (rows, cols), 1)
    ref = np.full((20, 30), np.nan); ref[c > 0] = s[c > 0] / c[c > 0]
    assert np.array_equal(cnt, c)
    np.testing.assert_allclose(img, ref, rtol=1e-12, equal_nan=True)


def test_synthetic_step_scene_recovered():
    """A scene with a 1 cm step between pixels 200-300, scanned by a 200 Hz galvo, comes back at the right place/depth."""
    fs, fg, npx, t0, fc = 312_500.0, 200.0, 500, 0.83e-3, 900e6
    t = np.arange(int(0.2 * fs)) / fs
    xpix = scan1d.galvo_position(t, fg, npx, t0)
    depth_m = np.where((xpix > 200) & (xpix < 300), 0.01, 0.0)          # target 1 cm closer
    k = 299_792_458.0 / (4 * np.pi * fc)
    phase = 1.0 + depth_m / k                                            # closer -> larger phase (Fig. 9 convention)
    img, cnt = scan1d.line_scan_image(phase, t, fg, npx, t0)
    assert img.shape == (40, npx) and cnt.sum() == len(t)
    d = scan1d.phase_image_to_depth_cm(img, fc)
    # background is 1 cm deeper than the target after the min-shift: target 0, background 1
    assert np.nanmax(np.abs(d[:, 210:290])) < 1e-9
    np.testing.assert_allclose(d[:, list(range(5, 190)) + list(range(310, 495))], 1.0, atol=1e-9)
    # clipping and RGB export
    d2 = scan1d.phase_image_to_depth_cm(img, fc, limit_cm=0.5)
    assert np.all(np.isnan(d2[:, 5:190]))
    rgb = scan1d.depth_to_rgb(d2, 0.5)
    assert rgb.shape == (40, npx, 3) and rgb.dtype == np.uint8
    assert np.all(rgb[:, 5:190] == 255)


def test_wrong_time_offset_misaligns_sweeps():
    """Forward and backward sweeps only agree when t0 is right (why t0 had to be hand-tuned)."""
    fs, fg, npx, t0 = 312_500.0, 200.0, 500, 0.83e-3
    t = np.arange(int(0.05 * fs)) / fs
    xpix = scan1d.galvo_position(t, fg, npx, t0)
    phase = np.where((xpix > 200) & (xpix < 300), 1.0, 0.0)
    good, _ = scan1d.line_scan_image(phase, t, fg, npx, t0)
    bad, _ = scan1d.line_scan_image(phase, t, fg, npx, t0 + 0.2e-3)
    blur = lambda im: np.nansum((im > 0.01) & (im < 0.99))             # pixels mixing target and background
    assert blur(good) < blur(bad)


def test_open_loop_ddc_and_wrap():
    fs, fb = 312_500.0, 10e3
    n = np.arange(10_000)
    x = np.exp(1j * (2 * np.pi * fb * n / fs - 2.0))
    y = scan1d.open_loop_ddc(x, fs, fb)
    assert y.dtype == np.complex128
    np.testing.assert_allclose(np.angle(y), -2.0, atol=1e-6)
    np.testing.assert_allclose(scan1d.wrap_0_2pi(np.angle(y)), 2 * np.pi - 2.0, atol=1e-6)


@pytest.mark.skipif(not FAN_BIN.exists(), reason="fan-blade capture not present")
def test_fig9_reference_png_bit_identical():
    from PIL import Image
    import sdrtof
    x, cap = sdrtof.load_iq(FAN_BIN, 0.5, 4.2)
    xf, fsd = sdrtof.decimate(x, cap.fs, factors=(8, 4), bw_hz=25e3, transition_hz=5e3)
    m = int(scan1d.FIG9_DURATION_S * fsd)
    ph = scan1d.wrap_0_2pi(np.angle(scan1d.open_loop_ddc(xf[:m], fsd, cap.fb)))
    img, _ = scan1d.line_scan_image(ph, np.linspace(0.0, 4.0, m))
    d = scan1d.phase_image_to_depth_cm(img, cap.tx_freq, cap.fb, limit_cm=2.0)
    ref = np.asarray(Image.open(FAN / "depth_img_cm_jet.png").convert("RGB"))
    assert np.array_equal(scan1d.depth_to_rgb(d, 2.0), ref)
