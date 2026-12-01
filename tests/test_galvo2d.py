"""Tests for sdrtof.galvo2d (2D Lissajous galvo reconstruction, Figs. 1(e), 10, 11).

Synthetic tests render a known depth scene through the forward scan model and reconstruct it (always run, < 30 s).
Real-data tests reproduce numbers printed by the original notebooks; they are skipped when the capture is absent.

Run from datasets_code/:  python -m pytest -q tests/test_galvo2d.py
"""

import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import sdrtof  # noqa: E402
from sdrtof import galvo2d as g  # noqa: E402

FC, FB = 900e6, 10e3
K = g.rad_to_m(FC, FB)


def synthetic_scene(nx=120, ny=90):
    """Tilted background plane + a raised disc 15 mm closer + a step block (depths in metres)."""
    yy, xx = np.mgrid[0:ny, 0:nx]
    d = 0.030 + 0.008 * xx / nx + 0.004 * yy / ny
    disc = (xx - 40) ** 2 + (yy - 45) ** 2 < 18 ** 2
    block = (xx > 80) & (xx < 105) & (yy > 20) & (yy < 70)
    d[disc] -= 0.015
    d[block] -= 0.008
    edges = np.zeros_like(disc)
    for m in (disc, block):
        e = m ^ np.roll(m, 1, 0) | m ^ np.roll(m, 1, 1)
        edges |= e
    from scipy.ndimage import binary_dilation
    return d, binary_dilation(edges, iterations=4)


# ---------------------------------------------------------------- scan model

def test_lissajous_range_and_frame_length():
    for sc in g.SCENES.values():
        xf, yf = g.scene_trajectory(sc)
        assert len(xf) == sc.samples_per_frame == int(sc.fs / 2)
        assert xf.min() == pytest.approx(0) and xf.max() == pytest.approx(sc.nx - 1)
        assert yf.min() == pytest.approx(0, abs=0.3) and yf.max() == pytest.approx(sc.ny - 1)
        # slow axis is monotonic over one frame (half a slow period)
        assert np.all(np.diff(yf[::1000]) >= -1e-9)


def test_samples_per_pixel_match_paper_text():
    assert g.PAWN.samples_per_pixel == pytest.approx(88.9, abs=0.1)       # "roughly 89"
    assert g.KING_QUEEN.samples_per_pixel == pytest.approx(41.7, abs=0.1)  # "roughly 42"
    assert g.TARGET_26.samples_per_pixel == pytest.approx(27.8, abs=0.1)   # 5 MS/s capture


def test_frame_starts():
    assert list(g.frame_starts(100, 3, 10, "minus_i")) == [100, 109, 118]
    assert list(g.frame_starts(100, 3, 10, "fan", samples_per_fast_half=2)) == [98, 110, 118]


# ---------------------------------------------------------------- gridding

def test_numba_and_numpy_splat_agree():
    rng = np.random.default_rng(0)
    n, nx, ny = 20000, 40, 30
    xf, yf = rng.uniform(-2, nx + 1, n), rng.uniform(-2, ny + 1, n)
    z = (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64)
    a, da = g.splat(z, xf, yf, nx, ny, sigma_pix=1.5, use_numba=False)
    if g.HAVE_NUMBA:
        b, db = g.splat(z, xf, yf, nx, ny, sigma_pix=1.5, use_numba=True)
        np.testing.assert_allclose(da, db, rtol=1e-10)
        np.testing.assert_allclose(a, b, rtol=1e-9, atol=1e-12)


def test_nearest_is_plain_mean_and_constant_is_exact():
    xf = np.array([0.1, 0.2, 2.9, 3.0])
    yf = np.array([0.0, 0.3, 1.1, 0.9])
    img, den = g.splat(np.array([1.0, 3.0, 5.0, 7.0]), xf, yf, 4, 2, mode="nearest")
    assert img[0, 0] == 2.0 and img[1, 3] == 6.0 and den[0, 0] == 2 and np.isnan(img[0, 1])
    for mode in ("gaussian", "bilinear"):
        rng = np.random.default_rng(1)
        im, _ = g.splat(np.full(5000, 2 - 1j), rng.uniform(0, 19, 5000), rng.uniform(0, 9, 5000), 20, 10, mode=mode)
        np.testing.assert_allclose(im[np.isfinite(im)], 2 - 1j)


def test_forward_scan_then_reconstruct_recovers_depth():
    """Render a depth scene through the Lissajous scan model, add noise, and reconstruct it."""
    nx, ny, fs = 120, 90, 2e6
    truth, edges = synthetic_scene(nx, ny)
    xf, yf = g.to_pixels(*g.lissajous_xy(fs, int(fs / 2)), nx, ny)     # one frame = half a slow period
    z = g.forward_scan(truth, xf, yf, FC, FB, amplitude=0.1, noise_std=0.02, rng=2)  # per-sample SNR 14 dB
    keep = ~edges
    keep[:3], keep[-3:], keep[:, :3], keep[:, -3:] = False, False, False, False
    for mode, sigma in (("gaussian", 1.0), ("gaussian", 2.0), ("bilinear", 1.0)):
        img, den = g.splat(z, xf, yf, nx, ny, mode=mode, sigma_pix=sigma)
        d = g.depth_from_iq_image(img, FC, FB)
        if mode == "gaussian":
            assert np.isfinite(d).all()                                   # the Gaussian kernel closes all gaps
        ok = keep & np.isfinite(d)
        assert ok.sum() > 0.95 * keep.sum()
        err = np.abs(d - truth)[ok]
        assert np.median(err) < 2e-4, (mode, sigma, np.median(err))      # < 0.2 mm
        assert np.percentile(err, 99) < 1e-3, (mode, sigma)               # < 1 mm away from depth edges
    # the Gaussian splat blurs depth edges over ~sigma: the disc edge is still where it should be
    img, _ = g.splat(z, xf, yf, nx, ny, sigma_pix=2.0)
    row = g.depth_from_iq_image(img, FC, FB)[45]
    mid = 0.5 * (row[40] + row[5])
    assert abs(np.argmax(row[:40] < mid) - 23) <= 1                       # disc spans x = 23 .. 57


def test_orient_frame_and_fill():
    a = np.arange(6.0).reshape(2, 3)
    np.testing.assert_array_equal(g.orient_frame(a, 0, True), np.fliplr(a))
    np.testing.assert_array_equal(g.orient_frame(a, 1, True), np.flipud(a))
    np.testing.assert_array_equal(g.orient_frame(a, 0, False), a[::-1, ::-1])
    b = np.ones((9, 9), np.float32)
    b[4, 4] = np.nan
    f = g.fill_nans(b)
    assert np.isfinite(f).all() and f[4, 4] == pytest.approx(1.0)


def test_invert_colormap_roundtrip():
    import matplotlib
    v = np.linspace(0, 1, 50)[None, :]
    rgb = (matplotlib.colormaps["jet"](v)[..., :3] * 255).astype(np.uint8)
    np.testing.assert_allclose(g.invert_colormap(rgb), v, atol=0.01)  # jet has a few near-duplicate LUT colours


# ---------------------------------------------------------------- real data (skipped if the capture is absent)

def _run(scene, n_frames=2):
    return g.reconstruct_scene(scene, n_frames, root=REPO)[0]


@pytest.mark.skipif(not (REPO / g.TARGET_26.bin_path).exists(), reason="target_26 capture not present")
def test_target26_colour_limits_match_original():
    """galvo2d_reconstruction.ipynb printed vmin, vmax = 56.894005 73.89507 (frame 0), 56.808716 74.02962 (frame 1)."""
    imgs = _run(g.TARGET_26)
    want = [(56.894005, 73.89507), (56.808716, 74.02962)]
    for i, img in enumerate(imgs):
        d = g.fill_nans(g.orient_frame(g.depth_from_iq_image(img, 900e6, 10e3), i)) * 1000
        assert d.min() == pytest.approx(want[i][0], abs=2e-3)
        assert d.max() == pytest.approx(want[i][1], abs=2e-3)


@pytest.mark.skipif(not (REPO / g.KING_QUEEN.bin_path).exists(), reason="king_queen capture not present")
def test_king_queen_depth_range_matches_original():
    """galvo_2d_kingQueen notebook printed vmin, vmax = -61.92305 -14.230809 mm (frame 0), -61.93362 -14.272248."""
    imgs = _run(g.KING_QUEEN)
    want = [(-61.92305, -14.230809), (-61.93362, -14.272248)]
    for i, img in enumerate(imgs):
        d = g.depth_from_iq_image(img, 900e6, 10e3) * 1000
        assert np.nanmin(d) == pytest.approx(want[i][0], abs=0.02)
        assert np.nanmax(d) == pytest.approx(want[i][1], abs=0.02)
