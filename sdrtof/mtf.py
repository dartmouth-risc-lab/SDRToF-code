"""Slanted-edge MTF on a depth map, Supplementary Sec. 2 / Supp. Fig. 2.

Port of the analysis in supplementary/lateral-resolution-fig2/usrp_analysis_Aug26_MTF.ipynb (ISO 12233 style,
Burns 2000), applied to the *depth* channel because both sides of the edge are retroreflective (no intensity
contrast). Steps, for an edge that is slanted by a few degrees with respect to the measured axis:

1. Edge level = midpoint of the 5th / 95th depth percentiles of the crop.
2. For every scan line (row for the fast/x axis, column for the slow/y axis) find the sub-pixel crossing of that
   level nearest the line centre (linear interpolation between the two bracketing pixels).
3. Fit a straight line position = m * line_index + b in pixel units, reject |residual| >= 3 sigma once, refit.
4. Project every pixel of the kept lines onto that line: offset = (pixel - (m * line + b)) * pitch [mm]; this is the
   "registration along the measured axis" of the supplement (not along the true edge normal; a few-percent effect).
5. Bin the offsets at pitch / supersample (6) -> oversampled edge-spread function (ESF); fill empty bins by linear
   interpolation and smooth with a 5-bin boxcar.
6. LSF = d(ESF)/dx (np.gradient), Hann-windowed.
7. MTF = |rfft(LSF)| / |rfft(LSF)|[0]; frequency axis in lp/mm because the bin width is in mm.
8. MTF50 = first frequency <= Nyquist (1 / (2 * pitch)) where MTF <= 0.5, linearly interpolated. Beyond Nyquist the
   FFT of the supersampled ESF is numerical noise, so the search is bounded there.

The smallest resolved feature reported in the supplement is 1 / (2 * MTF50).

Pixel pitch comes from an independent single-axis scan of a 1.1 cm calibration bar at the same galvo drive
(frequency and amplitude) as the 2D raster: the bar's width is counted in *raw* 10 MS/s samples on the undecimated,
open-loop downconverted phase (decimation / PLL would smear the fast transitions), then

    pitch [mm/px] = (11 mm / raw_samples_per_bar) * (samples_per_scan_cycle / pixels_per_cycle).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

BAR_WIDTH_MM = 11.0

# Pinned calibration constants used for the paper (Supp. Sec. 2). Raw-sample counts across the 1.1 cm bar, read off
# the raw phase of the calibration captures (x: t1 = 3.971 ms, t2 = 10.807 ms; y: t1 = 755 ms, t2 = 1176 ms, both
# measured after a 0.25 s skip at 10 MS/s).
X_RAW_SAMPLES_PER_BAR = 68_360       # fast axis, 100 Hz single-axis scan  -> 32.18 um/px
Y_RAW_SAMPLES_PER_BAR = 4_210_000    # slow axis, 1 Hz single-axis scan    -> 52.26 um/px
X_SAMPLES_PER_CYCLE = 100_000        # 10 MS/s / 100 Hz
Y_SAMPLES_PER_CYCLE = 10_000_000     # 10 MS/s / 1 Hz
GRID_PIXELS = 500                    # depth-map grid is 500 x 500 per raster frame


def pixel_pitch_mm(raw_samples_per_bar: float, samples_per_cycle: float, pixels_per_cycle: int = GRID_PIXELS,
                   bar_width_mm: float = BAR_WIDTH_MM) -> float:
    """Depth-map pixel pitch [mm/px] from a calibration-bar crossing measured in raw samples."""
    return (bar_width_mm / raw_samples_per_bar) * (samples_per_cycle / pixels_per_cycle)


DX_MM_PER_PIXEL = pixel_pitch_mm(X_RAW_SAMPLES_PER_BAR, X_SAMPLES_PER_CYCLE)   # 0.032183
DY_MM_PER_PIXEL = pixel_pitch_mm(Y_RAW_SAMPLES_PER_BAR, Y_SAMPLES_PER_CYCLE)   # 0.052257


def bar_crossing_samples(phase: np.ndarray, smooth_samples: int = 1001, level: float | None = None
                         ) -> tuple[int, int, float]:
    """Automatic cross-check of a bar crossing on raw (undecimated) phase.

    Smooths `phase` with a moving average, thresholds it at `level` (default: midpoint of its 5th / 95th
    percentiles) and returns (start, stop, level) of the longest run above the level that does not touch either
    end of the window. The bar width in raw samples is stop - start. The paper constants were read off by hand at
    chosen points of the transitions, so this mid-level estimate differs from them by a few percent.
    """
    from scipy.ndimage import uniform_filter1d

    s = uniform_filter1d(np.asarray(phase, dtype=np.float64), int(smooth_samples))
    if level is None:
        lo, hi = np.percentile(s, [5, 95])
        level = 0.5 * (lo + hi)
    d = np.diff((s > level).astype(np.int8))
    starts, stops = np.where(d == 1)[0] + 1, np.where(d == -1)[0] + 1
    if stops.size and starts.size and stops[0] < starts[0]:
        stops = stops[1:]
    n = min(starts.size, stops.size)
    if n == 0:
        raise ValueError("no complete run above the level in this window")
    starts, stops = starts[:n], stops[:n]
    k = int(np.argmax(stops - starts))
    return int(starts[k]), int(stops[k]), float(level)


def edge_crossing(profile: np.ndarray, level: float) -> float:
    """Sub-pixel index where `profile` crosses `level`, nearest the profile centre (NaN if it never crosses)."""
    signs = np.sign(profile - level)
    idx = np.where(np.diff(signs) != 0)[0]
    if idx.size == 0:
        return np.nan
    k = idx[np.argmin(np.abs(idx - len(profile) / 2.0))]
    p0, p1 = profile[k], profile[k + 1]
    if p1 == p0:
        return float(k)
    return k + (level - p0) / (p1 - p0)


@dataclass
class MTFResult:
    axis: str                 # "x": per-row edge, MTF along columns; "y": per-column edge, MTF along rows
    pitch_mm: float
    level: float              # edge level (mid-plateau) in depth units
    lo: float                 # 5th percentile
    hi: float                 # 95th percentile
    edge_pos: np.ndarray      # per-line sub-pixel edge position (NaN where not found)
    lines_fit: np.ndarray     # line indices kept after outlier rejection
    pos_fit: np.ndarray       # their edge positions
    slope: float              # m in position = m * line + b  [px / px]
    intercept: float
    esf_x: np.ndarray         # bin centres [mm]
    esf: np.ndarray           # binned ESF (NaN in empty bins)
    esf_smooth: np.ndarray
    lsf: np.ndarray
    lsf_win: np.ndarray
    freqs: np.ndarray         # [lp/mm]
    mtf: np.ndarray           # normalised to 1 at DC
    mtf50: float              # [lp/mm]
    nyquist: float            # [lp/mm]
    bin_width_mm: float

    @property
    def smallest_feature_mm(self) -> float:
        """1 / (2 MTF50), the 'smallest resolved feature' quoted in the supplement."""
        return 1.0 / (2.0 * self.mtf50)

    @property
    def residual_std_px(self) -> float:
        return float(np.std(self.pos_fit - (self.slope * self.lines_fit + self.intercept)))


def fit_edge(img: np.ndarray, level: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float]:
    """Per-row edge columns of `img`, then a line fit with one 3-sigma outlier-rejection pass.

    Returns (edge_pos, rows_fit, cols_fit, m, b) with col = m * row + b.
    """
    H = img.shape[0]
    rows = np.arange(H)
    edge = np.array([edge_crossing(img[r, :], level) for r in range(H)])
    valid = ~np.isnan(edge)
    if valid.sum() < 2:
        raise ValueError("edge found in fewer than 2 lines")
    m, b = np.polyfit(rows[valid], edge[valid], 1)
    resid = edge[valid] - (m * rows[valid] + b)
    inlier = np.abs(resid) < 3 * resid.std()
    rows_fit, cols_fit = rows[valid][inlier], edge[valid][inlier]
    m, b = np.polyfit(rows_fit, cols_fit, 1)
    return edge, rows_fit, cols_fit, float(m), float(b)


def edge_spread_function(img: np.ndarray, rows_fit: np.ndarray, m: float, b: float, pitch_mm: float,
                         supersample: int = 6, smooth_bins: int = 5):
    """Register every pixel of the fitted rows to the edge line and bin into an oversampled ESF.

    Returns (esf_x [mm], esf (NaN in empty bins), esf_smooth, bin_width_mm).
    """
    W = img.shape[1]
    offs, vals = [], []
    for r in rows_fit:
        row = img[r, :]
        ok = ~np.isnan(row)
        offs.append((np.arange(W)[ok] - (m * r + b)) * pitch_mm)
        vals.append(row[ok])
    offs, vals = np.concatenate(offs), np.concatenate(vals)

    bw = pitch_mm / supersample
    bins = np.arange(offs.min(), offs.max() + bw, bw)
    n_bins = len(bins) - 1
    idx = np.clip(np.digitize(offs, bins) - 1, 0, n_bins - 1)
    s = np.bincount(idx, weights=vals, minlength=n_bins)
    c = np.bincount(idx, minlength=n_bins)
    has = c > 0
    esf = np.full(n_bins, np.nan)
    esf[has] = s[has] / c[has]
    esf_x = 0.5 * (bins[:-1] + bins[1:])
    filled = np.interp(esf_x, esf_x[has], esf[has])
    esf_smooth = np.convolve(filled, np.ones(smooth_bins) / smooth_bins, mode="same")
    return esf_x, esf, esf_smooth, bw


def mtf_from_esf(esf_smooth: np.ndarray, bin_width_mm: float):
    """(lsf, lsf_win, freqs [lp/mm], mtf normalised to DC) from a smoothed, oversampled ESF."""
    lsf = np.gradient(esf_smooth, bin_width_mm)
    lsf_win = lsf * np.hanning(len(lsf))
    mag = np.abs(np.fft.rfft(lsf_win))
    freqs = np.fft.rfftfreq(len(lsf_win), d=bin_width_mm)
    return lsf, lsf_win, freqs, mag / mag[0]


def mtf50(freqs: np.ndarray, mtf: np.ndarray, nyquist: float) -> float:
    """First frequency <= Nyquist where the MTF drops to 0.5 (linear interpolation). Raises if it never does."""
    below = np.where((freqs <= nyquist) & (mtf <= 0.5))[0]
    if below.size == 0:
        raise ValueError("MTF never drops to 0.5 within Nyquist (sampling-limited); MTF50 not reported")
    k = below[0]
    if k == 0:
        return float(freqs[0])
    f0, f1, v0, v1 = freqs[k - 1], freqs[k], mtf[k - 1], mtf[k]
    return float(f0 + (0.5 - v0) * (f1 - f0) / (v1 - v0))


def slanted_edge_mtf(img: np.ndarray, pitch_mm: float, axis: str = "x", supersample: int = 6,
                     smooth_bins: int = 5) -> MTFResult:
    """Full slanted-edge pipeline on a depth crop.

    axis="x": the edge runs roughly along the columns (one crossing per row); MTF along the column (fast) axis,
              offsets converted with the column pitch.
    axis="y": the edge runs roughly along the rows (one crossing per column); MTF along the row (slow) axis.
    Depth units in = depth units of the ESF; the MTF is scale- and offset-free.
    """
    if axis not in ("x", "y"):
        raise ValueError("axis must be 'x' or 'y'")
    a = np.asarray(img, dtype=np.float64)
    work = a if axis == "x" else a.T
    lo, hi = np.nanpercentile(a, [5, 95])
    level = 0.5 * (lo + hi)
    edge, lines_fit, pos_fit, m, b = fit_edge(work, level)
    esf_x, esf, esf_smooth, bw = edge_spread_function(work, lines_fit, m, b, pitch_mm, supersample, smooth_bins)
    lsf, lsf_win, freqs, mtf = mtf_from_esf(esf_smooth, bw)
    nyq = 1.0 / (2.0 * pitch_mm)
    return MTFResult(axis, pitch_mm, float(level), float(lo), float(hi), edge, lines_fit, pos_fit, m, b,
                     esf_x, esf, esf_smooth, lsf, lsf_win, freqs, mtf, mtf50(freqs, mtf, nyq), nyq, bw)


def gaussian_mtf50(sigma_mm: float) -> float:
    """MTF50 of a Gaussian PSF with standard deviation sigma: MTF(f) = exp(-2 pi^2 sigma^2 f^2)."""
    return float(np.sqrt(np.log(2.0) / (2.0 * np.pi ** 2)) / sigma_mm)


def synthetic_slanted_edge(shape=(200, 250), pitch_mm: float = 0.032, sigma_mm: float = 0.3,
                           angle_deg: float = 5.0, step: float = 5.0, axis: str = "x",
                           noise: float = 0.0, seed: int = 0) -> np.ndarray:
    """Point-sampled step edge blurred by a Gaussian PSF (sigma_mm), slanted by angle_deg (for tests / tutorials).

    The edge is tilted in pixel space; for axis="x" its crossing column moves by tan(angle) per row.
    """
    from scipy.special import erf

    H, W = shape
    if axis == "y":
        H, W = W, H
    r, c = np.mgrid[0:H, 0:W].astype(np.float64)
    edge_col = W / 2.0 + np.tan(np.radians(angle_deg)) * (r - H / 2.0)
    d_mm = (c - edge_col) * pitch_mm        # distance along the measured axis (what the pipeline registers)
    img = step * 0.5 * (1.0 + erf(d_mm / (np.sqrt(2.0) * sigma_mm)))
    if noise:
        img = img + np.random.default_rng(seed).normal(0.0, noise, img.shape)
    return img if axis == "x" else img.T
