"""1D galvo line-scan reconstruction, paper Sec. 6.3(a) and Fig. 9 (also Fig. 1(d)).

A single galvo axis sweeps the laser spot sinusoidally across the scene at f_g = 200 Hz while SDR-ToF records the
phase of the returned tone continuously. Each sample is assigned to

    pixel  x(t) = round( (N_px - 1) * (sin(2 pi f_g (t - t_0)) + 1) / 2 )      (sinusoidal galvo model)
    row    r(t) = floor( f_g * t )                                             (one row per galvo period)

and the phase samples falling into each (row, pixel) bin are averaged. Rows therefore advance in time by 1/f_g, so the
image is "position along the scan line" (x) versus "time" (y), the temporal view of Fig. 9. The galvo has no encoder
or trigger: t_0 (the "start_idx"/time offset) was tuned by hand so forward and backward sweeps line up.

Both forward and backward half-sweeps land in the same row, so each row holds every pixel twice per period.

Same maths as `scan-1d/fan_blade/usrp_analysis_RamF25_1dgalvo.ipynb`; `line_scan_image` reproduces the shipped
`depth_img_cm_jet.png` bit-for-bit (see tests/test_scan1d.py and tutorials/07_scan1d_fan_fig9_fig1d.ipynb).
"""

from __future__ import annotations

import numpy as np

C_EXACT = 299_792_458.0  # the Fig. 9 depth conversion in the original notebook uses the exact speed of light

# Fig. 9 parameters (fan blade, Feb25 motor_ndf_atten_200hz_2vpp_10s)
FIG9_GALVO_HZ = 200.0
FIG9_N_PIXELS = 500
FIG9_TIME_OFFSET_S = 0.00140 - 57e-5   # hand-tuned t_0 = 0.83 ms
FIG9_DURATION_S = 4.0
FIG9_DEPTH_LIMIT_CM = 2.0


def open_loop_ddc(x: np.ndarray, fs: float, fb: float) -> np.ndarray:
    """Mix the fb tone to DC with a fixed (open-loop) oscillator, exactly as the scan notebooks do.

    The LO is built in float64 and cast to complex64 before the product, so the output keeps the dtype of `x`
    (complex128 after sdrtof.filters.decimate). This bit-matches the shipped y_900.npy / y_1000.npy.
    sdrtof.pll.downconvert does the same mixing but returns complex64.
    No PLL is used for the scan figures: they need the absolute phase (= absolute depth), which a PLL would pull to 0.
    """
    n = np.arange(len(x), dtype=np.float64)
    lo = np.exp(-1j * 2.0 * np.pi * fb * n / fs).astype(np.complex64)
    return x * lo


def wrap_0_2pi(phase: np.ndarray) -> np.ndarray:
    """Map wrapped phase from [-pi, pi] to [0, 2 pi) (the notebook's `phase[phase < 0] += 2 pi`)."""
    p = np.array(phase, dtype=np.float64, copy=True)
    p[p < 0] += 2 * np.pi
    return p


def galvo_position(t: np.ndarray, f_galvo: float, n_pixels: int, time_offset: float = 0.0) -> np.ndarray:
    """Continuous pixel coordinate (0 .. n_pixels-1) of the spot for a sinusoidal galvo drive."""
    return (n_pixels - 1) * (np.sin(2 * np.pi * f_galvo * (np.asarray(t) - time_offset)) + 1) / 2


def scan_indices(t: np.ndarray, f_galvo: float, n_pixels: int, time_offset: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """(row, column) bin of every sample: row = floor(f_g t), column = round(galvo_position), clipped."""
    x_pos = np.round(galvo_position(t, f_galvo, n_pixels, time_offset)).astype(int)
    ti = (np.asarray(t) * f_galvo).astype(int).astype(np.int32)
    xi = np.clip(x_pos, 0, n_pixels - 1).astype(np.int32)
    return ti, xi


def bin_samples(values: np.ndarray, rows: np.ndarray, cols: np.ndarray, shape: tuple[int, int] | None = None
                ) -> tuple[np.ndarray, np.ndarray]:
    """Average `values` into a (rows, cols) grid. Returns (image with NaN where empty, counts).

    Uses np.bincount (sequential float64 accumulation, the same order as the notebook's np.add.at, but much faster).
    """
    if shape is None:
        shape = (int(rows.max()) + 1, int(cols.max()) + 1)
    flat = rows.astype(np.int64) * shape[1] + cols.astype(np.int64)
    size = shape[0] * shape[1]
    sums = np.bincount(flat, weights=np.asarray(values, dtype=np.float64), minlength=size).reshape(shape)
    counts = np.bincount(flat, minlength=size).reshape(shape)
    img = np.full(shape, np.nan)
    m = counts > 0
    img[m] = sums[m] / counts[m]
    return img, counts


def line_scan_image(phase: np.ndarray, t: np.ndarray, f_galvo: float = FIG9_GALVO_HZ,
                    n_pixels: int = FIG9_N_PIXELS, time_offset: float = FIG9_TIME_OFFSET_S
                    ) -> tuple[np.ndarray, np.ndarray]:
    """Phase-vs-(time row, scan pixel) image of a 1D galvo scan. Returns (phase_image, counts).

    `t` is the time of each sample. The Fig. 9 notebook uses t = np.linspace(0, 4.0, len(phase)) (not arange/fs);
    keep that to reproduce the paper image exactly.
    """
    ti, xi = scan_indices(t, f_galvo, n_pixels, time_offset)
    return bin_samples(phase, ti, xi, (int(ti.max()) + 1, n_pixels))


def phase_image_to_depth_cm(phase_image: np.ndarray, fc: float, fb: float = 0.0, limit_cm: float | None = None,
                            c: float = C_EXACT) -> np.ndarray:
    """Relative depth [cm] from a phase image, as in the Fig. 9 notebook.

    depth = c / (4 pi (fc + fb)) * (psi - min psi),  psi = -phi: the phase is negated, shifted so the minimum is 0,
    and converted with the round-trip factor (eq. 5). Pixels deeper than `limit_cm` become NaN (background).
    """
    p = -np.asarray(phase_image, dtype=np.float64)
    p = p - np.nanmin(p)
    d = (c / (4.0 * np.pi * (fc + fb))) * p * 100.0
    if limit_cm is not None:
        d[d > limit_cm] = np.nan
    return d


def depth_to_rgb(depth_cm: np.ndarray, limit_cm: float = FIG9_DEPTH_LIMIT_CM, cmap: str = "jet") -> np.ndarray:
    """uint8 RGB image as saved by the notebook: jet over [0, limit], NaN/0 -> white, flipped so time runs upward."""
    from matplotlib import colormaps
    z = np.nan_to_num(depth_cm, nan=0.0)
    rgb = (colormaps[cmap](np.clip(z / limit_cm, 0, 1))[:, :, :3] * 255).astype(np.uint8)
    rgb[z == 0] = [255, 255, 255]
    return np.flipud(rgb)
