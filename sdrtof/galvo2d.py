"""2D galvo (Lissajous) depth-image reconstruction, paper Sec. 6.3(b, c), Figs. 1(e), 1(f), 10 and 11.

Two galvo mirrors steer the laser spot with sinusoidal drives: a fast horizontal axis (f_fast = 100 Hz) and a slow
vertical axis (f_slow = 1 Hz). SDR-ToF samples the returned tone continuously (10 MS/s, or 5 MS/s for the Fig. 1(e)
capture), so every complex baseband sample z_i = I + jQ belongs to one beam position. The galvos have no encoder or
trigger; the position is a sinusoid model

    x(n) = sin(2 pi f_fast (n - tau_x) / fs + phi_fast)        phi_fast = phi_slow = -pi/2
    y(n) = sin(2 pi f_slow (n - tau_y) / fs + phi_slow)

normalised to [-1, 1] and mapped to pixel coordinates  x_px = (x + 1)/2 * (Nx - 1),  y_px = (y + 1)/2 * (Ny - 1).
The drive amplitudes only set the aspect ratio (Nx : Ny); after normalisation they cancel.

One *frame* is half a slow period, N = fs / (2 f_slow) samples (0.5 s at 1 Hz -> 2 fps): the slow axis sweeps
bottom -> top in one frame and top -> bottom in the next. The same trajectory (computed once for n = 0 .. N-1) is
reused for every frame, and the frame orientation is fixed afterwards by flips (`orient_frame`). Synchronisation is
a hand-tuned `start_idx` (first sample of frame 0) and a fast-axis delay tau_x, found by eye in the original notebooks
(no calibration file exists).

Gridding (paper Sec. 6.3, "splatting"): each complex sample is spread onto the grid with a Gaussian weight
w_i(x) = exp(-|x - x_i|^2 / 2 sigma^2) (sigma = 2 px; 5 px for the "26" target) and the weighted mean is taken,

    Z(x) = sum_i w_i(x) z_i / sum_i w_i(x).

Averaging the complex IQ (not the phase) is what the originals do; it is robust to the +-pi wrap. Depth then follows
eq. (5) with the paper's phase convention arg{(I + jQ)^*} (Fig. 10 caption):

    d(x) = -K arg Z(x),     K = c / (4 pi (fc + fb)),     c = 299 792 458 m/s (as in the galvo notebooks).

The depth maps are relative (the absolute offset of ~25 cm on the paper colourbars was set at figure layout time).

Same maths as the original notebooks in 2dgalvo/ (pawn/galvo_2d_pawn_usrp_analysis_RamM25.ipynb,
king_queen/galvo_2d_kingQueen_usrp_analysis_RamM25.ipynb, target_26/galvo2d_reconstruction.ipynb,
fan_cube_circle/galvo2d_reconstruction_circle_cube.ipynb). The per-sample Python loop of `splat_grid_fast` is
replaced by a numba kernel (identical arithmetic) with a pure-numpy fallback.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

try:
    from numba import njit
    HAVE_NUMBA = True
except ImportError:  # pragma: no cover
    HAVE_NUMBA = False

    def njit(*a, **k):
        return (lambda f: f) if not (a and callable(a[0])) else a[0]

SPEED_OF_LIGHT = 299_792_458.0  # the galvo notebooks use the exact value (sdrtof.depth uses 3e8)


# --------------------------------------------------------------------------------------------- scene presets

@dataclass(frozen=True)
class GalvoScene:
    """Parameters of one figure, copied from its original notebook.

    start_idx is the absolute sample index (in the .bin file) of frame 0. The originals indexed into a slice that
    began after `skip_s` + `slice_offset_s`; `notebook_start_idx` keeps their number for cross-reference.
    """
    name: str
    bin_path: str                # relative to the release root
    fs: float
    fc: float
    fb: float
    nx: int
    ny: int
    sigma_pix: float
    tx_tau: int                  # fast-axis delay [samples]
    ty_tau: int                  # slow-axis delay [samples]
    start_idx: int               # absolute file index of frame 0
    notebook_start_idx: int
    frame_scheme: str            # "minus_i" (pawn/king/26) or "fan"
    final_flipud: bool           # pawn/king/26 flip every frame vertically after the even-frame flip; fan does not
    iq_cal: tuple | None         # (t_start, duration) of the IQ-imbalance calibration window, None = no correction
    n_frames_full: int
    f_fast: float = 100.0
    f_slow: float = 1.0
    notes: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def samples_per_frame(self) -> int:
        return int(self.fs / (2 * self.f_slow))

    @property
    def samples_per_fast_half(self) -> int:
        return int(self.fs / (2 * self.f_fast))

    @property
    def samples_per_pixel(self) -> float:
        return self.samples_per_frame / (self.nx * self.ny)


# Pawn / king-queen notebooks: skip 0.25 s, IQ-correct on the first 1 s after the skip, then work on x_corr[7.2 s:],
# so their start_idx is relative to file index 0.25 s + 7.2 s = 74 500 000 samples.
_OFFSET_MAY = int(0.25 * 10e6) + int(7.2 * 10e6)

PAWN = GalvoScene(
    name="pawn (Fig. 10 top)",
    bin_path="2dgalvo/pawn/rx_iq_sc16_10msps_Fc900_Fb10_2dgalvo_chesspiece_100hz_1hz_2v_1_8v_test_iter_20s.bin",
    fs=10e6, fc=900e6, fb=10e3, nx=250, ny=225, sigma_pix=2.0, tx_tau=11428, ty_tau=0,
    start_idx=_OFFSET_MAY + 74_951_360, notebook_start_idx=74_951_360,
    frame_scheme="minus_i", final_flipud=True, iq_cal=(0.25, 1.0), n_frames_full=2,
)

KING_QUEEN = GalvoScene(
    name="queen & king (Fig. 10 bottom)",
    bin_path="2dgalvo/king_queen/rx_iq_sc16_10msps_Fc900_Fb10_kingQueen_3v_4v_100hz_1hz_10s.bin",
    fs=10e6, fc=900e6, fb=10e3, nx=400, ny=300, sigma_pix=2.0, tx_tau=5409, ty_tau=0,
    start_idx=_OFFSET_MAY + 9_499_768, notebook_start_idx=9_499_768,
    frame_scheme="minus_i", final_flipud=True, iq_cal=(0.25, 1.0), n_frames_full=2,
)

TARGET_26 = GalvoScene(
    name='"26" target (Fig. 1(e))',
    bin_path="2dgalvo/target_26/rx_iq_sc16_5msps_26_marker_5s.bin",
    fs=5e6, fc=900e6, fb=10e3, nx=300, ny=300, sigma_pix=5.0, tx_tau=0, ty_tau=0,
    start_idx=3_405_050, notebook_start_idx=3_405_050,
    frame_scheme="minus_i", final_flipud=True, iq_cal=None, n_frames_full=2,
    notes="5 MS/s capture; no IQ correction and no PLL in the original notebook.",
)

FAN_CUBE_CIRCLE = GalvoScene(
    name="rotating fan + cube + cylinder (Fig. 11, Fig. 1(f))",
    bin_path="2dgalvo/fan_cube_circle/rx_iq_sc16_10msps_TxRxFb_900_900_10_fan_cube_circle_100hz_1hz_4v_3v_20s.bin",
    fs=10e6, fc=900e6, fb=10e3, nx=400, ny=300, sigma_pix=2.0, tx_tau=0, ty_tau=0,
    start_idx=4_115_660, notebook_start_idx=4_115_660,
    frame_scheme="fan", final_flipud=False, iq_cal=None, n_frames_full=30,
    notes="No IQ correction in the original notebook; 30 frames = 15 s.",
)

SCENES = {"pawn": PAWN, "king_queen": KING_QUEEN, "target_26": TARGET_26, "fan_cube_circle": FAN_CUBE_CIRCLE}


# --------------------------------------------------------------------------------------------- scan model

def lissajous_xy(fs: float, n: int, f_fast: float = 100.0, f_slow: float = 1.0, phi_fast: float = -np.pi / 2,
                 phi_slow: float = -np.pi / 2, tx_tau: int = 0, ty_tau: int = 0, t0: float = 0.0
                 ) -> tuple[np.ndarray, np.ndarray]:
    """Normalised galvo position (x, y) in [-1, 1] for samples n = 0 .. n-1 (originals' `galvo_xy_sinusoid`).

    tx_tau / ty_tau are integer sample delays of the fast / slow axis. Each axis is divided by its max |value| over
    the window, as in the original, so the curve spans exactly [-1, 1].
    """
    k = np.arange(n, dtype=np.float64)
    x = np.sin(2 * np.pi * f_fast * (t0 + (k - tx_tau) / fs) + phi_fast)
    y = np.sin(2 * np.pi * f_slow * (t0 + (k - ty_tau) / fs) + phi_slow)
    return x / np.max(np.abs(x)), y / np.max(np.abs(y))


def to_pixels(x: np.ndarray, y: np.ndarray, nx: int, ny: int) -> tuple[np.ndarray, np.ndarray]:
    """Map normalised [-1, 1] positions to floating-point pixel coordinates [0, nx-1] x [0, ny-1]."""
    return (x + 1.0) * 0.5 * (nx - 1), (y + 1.0) * 0.5 * (ny - 1)


def scene_trajectory(scene: GalvoScene) -> tuple[np.ndarray, np.ndarray]:
    """Pixel trajectory (xf, yf) for one frame of `scene` (samples_per_frame long)."""
    x, y = lissajous_xy(scene.fs, scene.samples_per_frame, scene.f_fast, scene.f_slow,
                        tx_tau=scene.tx_tau, ty_tau=scene.ty_tau)
    return to_pixels(x, y, scene.nx, scene.ny)


def frame_starts(start_idx: int, n_frames: int, samples_per_frame: int, scheme: str = "minus_i",
                 samples_per_fast_half: int = 50_000) -> np.ndarray:
    """First sample of each frame, as the originals step through the capture.

    "minus_i": start + i N - i     (pawn, king & queen, "26": a 1-sample-per-frame drift correction)
    "fan":     start + i N - (N_fast_half if i even else 0)     (fan notebook; even frames start one fast half-period
               = 5 ms earlier)
    """
    i = np.arange(n_frames)
    if scheme == "minus_i":
        return start_idx + i * samples_per_frame - i
    if scheme == "fan":
        return start_idx + i * samples_per_frame - np.where(i % 2 == 0, samples_per_fast_half, 0)
    raise ValueError(f"unknown frame scheme {scheme!r}")


# --------------------------------------------------------------------------------------------- gridding

def gaussian_kernel_table(sigma_pix: float, radius: int | None = None, n_sub: int = 32) -> tuple[np.ndarray, int]:
    """1D Gaussian weights for every sub-pixel bin: table[b, j] = exp(-(j - r - (b + 0.5)/n_sub)^2 / 2 sigma^2)."""
    r = int(np.ceil(3 * sigma_pix)) if radius is None else int(radius)
    offs = np.arange(-r, r + 1, dtype=np.float64)
    frac = (np.arange(n_sub, dtype=np.float64) + 0.5) / n_sub
    return np.exp(-((offs[None, :] - frac[:, None]) ** 2) / (2.0 * sigma_pix * sigma_pix)), r


@njit(cache=True)
def _splat_gaussian_nb(dr, di, xf, yf, nx, ny, table, r, n_sub):
    numr = np.zeros((ny, nx))
    numi = np.zeros((ny, nx))
    den = np.zeros((ny, nx))
    for i in range(len(dr)):
        cx = int(np.floor(xf[i]))
        cy = int(np.floor(yf[i]))
        bx = min(int((xf[i] - cx) * n_sub), n_sub - 1)
        by = min(int((yf[i] - cy) * n_sub), n_sub - 1)
        for jy in range(2 * r + 1):
            py = cy - r + jy
            if py < 0 or py >= ny:
                continue
            wy = table[by, jy]
            for jx in range(2 * r + 1):
                px = cx - r + jx
                if px < 0 or px >= nx:
                    continue
                w = wy * table[bx, jx]
                den[py, px] += w
                numr[py, px] += w * dr[i]
                numi[py, px] += w * di[i]
    return numr, numi, den


def _splat_gaussian_np(dr, di, xf, yf, nx, ny, table, r, n_sub):
    """Same sums as the numba kernel, looping over the (2r+1)^2 kernel taps instead of the samples."""
    cx = np.floor(xf).astype(np.int64)
    cy = np.floor(yf).astype(np.int64)
    bx = np.minimum(((xf - cx) * n_sub).astype(np.int64), n_sub - 1)
    by = np.minimum(((yf - cy) * n_sub).astype(np.int64), n_sub - 1)
    numr = np.zeros(ny * nx)
    numi = np.zeros(ny * nx)
    den = np.zeros(ny * nx)
    for jy in range(2 * r + 1):
        py = cy - r + jy
        oky = (py >= 0) & (py < ny)
        wy = table[by, jy]
        for jx in range(2 * r + 1):
            px = cx - r + jx
            ok = oky & (px >= 0) & (px < nx)
            idx = (py * nx + px)[ok]
            w = (wy * table[bx, jx])[ok]
            den += np.bincount(idx, w, ny * nx)
            numr += np.bincount(idx, w * dr[ok], ny * nx)
            numi += np.bincount(idx, w * di[ok], ny * nx)
    return numr.reshape(ny, nx), numi.reshape(ny, nx), den.reshape(ny, nx)


def splat(data: np.ndarray, xf: np.ndarray, yf: np.ndarray, nx: int, ny: int, mode: str = "gaussian",
          sigma_pix: float = 2.0, radius: int | None = None, n_sub: int = 32, use_numba: bool | None = None
          ) -> tuple[np.ndarray, np.ndarray]:
    """Grid samples at float pixel coordinates (xf, yf) onto a (ny, nx) image (originals' `splat_grid_fast`).

    mode "gaussian": weighted mean with a truncated Gaussian kernel (radius = ceil(3 sigma)), the kernel looked up
                     from `n_sub` sub-pixel bins exactly as the original; this is what made all paper figures.
    mode "nearest":  per-pixel plain mean of the samples whose rounded position is that pixel.
    mode "bilinear": each sample shared among its 4 neighbours with bilinear weights.

    `data` may be complex (IQ, the normal case) or real. Returns (image, den) where den is the summed weight
    ("dwell mass") and image is NaN where den == 0.
    """
    data = np.asarray(data)
    xf = np.asarray(xf, dtype=np.float64)
    yf = np.asarray(yf, dtype=np.float64)
    if not (len(data) == len(xf) == len(yf)):
        raise ValueError(f"data, xf, yf must have the same length: {len(data)}, {len(xf)}, {len(yf)}")
    is_c = np.iscomplexobj(data)
    dr = np.ascontiguousarray(data.real, dtype=np.float64)
    di = np.ascontiguousarray(data.imag, dtype=np.float64) if is_c else np.zeros_like(dr)
    mode = mode.lower()

    if mode == "gaussian":
        table, r = gaussian_kernel_table(sigma_pix, radius, n_sub)
        fn = _splat_gaussian_nb if (HAVE_NUMBA if use_numba is None else use_numba) else _splat_gaussian_np
        numr, numi, den = fn(dr, di, xf, yf, int(nx), int(ny), table, int(r), int(n_sub))
        valid = den > 1e-12
    elif mode in ("nearest", "bilinear"):
        if mode == "nearest":
            xi = np.clip(np.rint(xf).astype(np.int64), 0, nx - 1)
            yi = np.clip(np.rint(yf).astype(np.int64), 0, ny - 1)
            taps = [(yi * nx + xi, np.ones_like(xf))]
        else:
            x2 = np.clip(xf, 0.0, nx - 1 - 1e-9)
            y2 = np.clip(yf, 0.0, ny - 1 - 1e-9)
            x0, y0 = np.floor(x2).astype(np.int64), np.floor(y2).astype(np.int64)
            x1, y1 = np.minimum(x0 + 1, nx - 1), np.minimum(y0 + 1, ny - 1)
            wx, wy = x2 - x0, y2 - y0
            taps = [(y0 * nx + x0, (1 - wx) * (1 - wy)), (y0 * nx + x1, wx * (1 - wy)),
                    (y1 * nx + x0, (1 - wx) * wy), (y1 * nx + x1, wx * wy)]
        den = np.zeros(ny * nx)
        numr = np.zeros(ny * nx)
        numi = np.zeros(ny * nx)
        for idx, w in taps:
            den += np.bincount(idx, w, ny * nx)
            numr += np.bincount(idx, w * dr, ny * nx)
            numi += np.bincount(idx, w * di, ny * nx)
        den, numr, numi = den.reshape(ny, nx), numr.reshape(ny, nx), numi.reshape(ny, nx)
        valid = den > (0 if mode == "nearest" else 1e-12)
    else:
        raise ValueError("mode must be 'nearest', 'bilinear' or 'gaussian'")

    if is_c:
        img = np.full((ny, nx), np.nan + 1j * np.nan, dtype=np.complex128)
        img[valid] = (numr[valid] + 1j * numi[valid]) / den[valid]
    else:
        img = np.full((ny, nx), np.nan)
        img[valid] = numr[valid] / den[valid]
    return img, den


# --------------------------------------------------------------------------------------------- IQ -> depth

def rad_to_m(fc: float, fb: float = 0.0) -> float:
    """K = c / (4 pi (fc + fb)) with the exact c used by the galvo notebooks."""
    return SPEED_OF_LIGHT / (4 * np.pi * (fc + fb))


def mix_to_dc(x: np.ndarray, fs: float, fb: float, n0: int = 0) -> np.ndarray:
    """Open-loop downconversion of a slice that starts at absolute file index n0.

    The LO phase is referenced to sample 0 of the file, as when the originals mixed the whole capture, so the
    absolute phase (= absolute depth) of a slice matches theirs. (sdrtof.pll.downconvert starts its LO at the slice.)
    """
    n = np.arange(n0, n0 + len(x), dtype=np.float64)
    return (x * np.exp(-2j * np.pi * fb * n / fs).astype(np.complex64)).astype(np.complex64)


def depth_from_iq_image(img: np.ndarray, fc: float, fb: float = 0.0) -> np.ndarray:
    """Depth [m] = -K arg(Z): the paper's arg{(I + jQ)^*} convention (larger = farther). NaN stays NaN."""
    return -rad_to_m(fc, fb) * np.angle(img)


def wrap_shift(phase: np.ndarray, threshold: float) -> np.ndarray:
    """Move a wrapped phase cut: values below `threshold` get +2 pi (fan notebook used threshold = -0.24 rad)."""
    p = np.array(phase, dtype=np.float64, copy=True)
    p[p < threshold] += 2 * np.pi
    return p


def orient_frame(img: np.ndarray, frame_index: int, final_flipud: bool = True) -> np.ndarray:
    """Undo the alternating slow-axis direction: even frames are rotated 180 deg (fliplr + flipud), then (pawn, king,
    "26") every frame is flipped vertically. Display with origin="lower", as the originals do."""
    out = np.fliplr(np.flipud(img)) if frame_index % 2 == 0 else img
    return np.flipud(out) if final_flipud else out


def fill_nans(img: np.ndarray, iters: int = 120, bilateral: bool = True, bilateral_d: int = 7,
              sigma_space: float = 7.0, sigma_depth: float = 0.8) -> np.ndarray:
    """Hole filling of the originals' `fill_nans_then_bilateral_fast` (used for the `_jet.png` / `plt_frame` outputs).

    NaN pixels start at the image median and are relaxed with `iters` passes of a 4-neighbour average (harmonic
    inpainting); with OpenCV present the filled image is bilateral-filtered. Pixels that had data are always kept
    unchanged (preserve_original_non_nan=True in all originals), so only holes are affected.
    """
    img = np.asarray(img, dtype=np.float32)
    nan = np.isnan(img)
    if not nan.any():
        return img.copy()
    if nan.all():
        return np.zeros_like(img)
    from scipy.ndimage import convolve
    k = np.array([[0, 1, 0], [1, 0, 1], [0, 1, 0]], dtype=np.float32) / 4.0
    filled = img.copy()
    filled[nan] = np.nanmedian(img)
    for _ in range(int(iters)):
        filled[nan] = convolve(filled, k, mode="reflect")[nan]
    if bilateral:
        try:
            import cv2
            filled = cv2.bilateralFilter(filled, d=int(bilateral_d), sigmaColor=float(sigma_depth),
                                         sigmaSpace=float(sigma_space)).astype(np.float32)
        except ImportError:  # pragma: no cover
            pass
    filled[~nan] = img[~nan]
    return filled


# --------------------------------------------------------------------------------------------- full pipeline

def reconstruct_frames(y: np.ndarray, y_start: int, scene: GalvoScene, n_frames: int, mode: str = "gaussian",
                       use_numba: bool | None = None) -> tuple[list[np.ndarray], list[np.ndarray], np.ndarray]:
    """Splat `n_frames` frames of downconverted IQ `y` (whose first sample is file index `y_start`).

    Returns (complex IQ images in raw grid orientation, dwell maps, absolute frame start indices).
    """
    xf, yf = scene_trajectory(scene)
    n = scene.samples_per_frame
    starts = frame_starts(scene.start_idx, n_frames, n, scene.frame_scheme, scene.samples_per_fast_half)
    imgs, dens = [], []
    for s in starts:
        a = int(s - y_start)
        if a < 0 or a + n > len(y):
            raise ValueError(f"frame at file index {s} is outside the loaded slice")
        img, den = splat(y[a:a + n], xf, yf, scene.nx, scene.ny, mode, scene.sigma_pix, use_numba=use_numba)
        imgs.append(img)
        dens.append(den)
    return imgs, dens, starts


def reconstruct_scene(scene: GalvoScene, n_frames: int, root=".", mode: str = "gaussian"
                      ) -> tuple[list[np.ndarray], list[np.ndarray], np.ndarray]:
    """Load, correct, downconvert and splat frames 0 .. n_frames-1 of a shipped capture, one frame at a time.

    Follows the original notebook of each scene: optional blind IQ-imbalance correction estimated on `scene.iq_cal`
    (pawn, king & queen), open-loop mixing of fb to DC with the LO referenced to file sample 0, no PLL, then
    Gaussian splatting. Each frame is read through a memory map, so memory stays at a few hundred MB for any length.
    Returns (complex IQ images in raw grid orientation, dwell maps, absolute frame start indices).
    """
    from pathlib import Path

    from .io import load_iq
    from .iq import estimate_iq_correction

    path = Path(root) / scene.bin_path
    corr = None
    if scene.iq_cal is not None:
        xc, _ = load_iq(path, *scene.iq_cal)
        corr = estimate_iq_correction(xc)
    xf, yf = scene_trajectory(scene)
    n = scene.samples_per_frame
    starts = frame_starts(scene.start_idx, n_frames, n, scene.frame_scheme, scene.samples_per_fast_half)
    imgs, dens = [], []
    for s in starts:
        x, _ = load_iq(path, s / scene.fs, n / scene.fs)
        if corr is not None:
            x = corr.apply(x)
        img, den = splat(mix_to_dc(x, scene.fs, scene.fb, int(s)), xf, yf, scene.nx, scene.ny, mode,
                         scene.sigma_pix)
        imgs.append(img)
        dens.append(den)
    return imgs, dens, starts


def frames_slice(scene: GalvoScene, n_frames: int, pad: int = 0) -> tuple[int, int]:
    """(first file index, number of samples) needed to reconstruct frames 0 .. n_frames-1 of `scene`."""
    starts = frame_starts(scene.start_idx, n_frames, scene.samples_per_frame, scene.frame_scheme,
                          scene.samples_per_fast_half)
    a = int(starts.min()) - pad
    return a, int(starts.max()) + scene.samples_per_frame + pad - a


# --------------------------------------------------------------------------------------------- synthetic forward model

def forward_scan(depth_map: np.ndarray, xf: np.ndarray, yf: np.ndarray, fc: float, fb: float = 0.0,
                 amplitude=1.0, noise_std: float = 0.0, rng=None) -> np.ndarray:
    """Simulate downconverted IQ for a beam following (xf, yf) over a depth image [m] (bilinear lookup).

    z = A exp(-j d / K) (+ complex white noise), the inverse of `depth_from_iq_image`. `amplitude` may be a scalar or
    an image of the same shape as depth_map (scene reflectance).
    """
    from scipy.ndimage import map_coordinates
    coords = np.vstack([yf, xf])
    d = map_coordinates(depth_map, coords, order=1, mode="nearest")
    a = amplitude if np.isscalar(amplitude) else map_coordinates(np.asarray(amplitude, float), coords, order=1,
                                                                mode="nearest")
    z = a * np.exp(-1j * d / rad_to_m(fc, fb))
    if noise_std > 0:
        rng = np.random.default_rng(rng)
        z = z + noise_std / np.sqrt(2) * (rng.standard_normal(len(z)) + 1j * rng.standard_normal(len(z)))
    return z.astype(np.complex64)


# --------------------------------------------------------------------------------------------- reference comparison

def invert_colormap(rgb: np.ndarray, cmap: str = "jet", n: int = 256) -> np.ndarray:
    """Recover normalised values in [0, 1] from a colour-mapped RGB image (nearest LUT colour).

    Used to compare against the shipped `_jet.png` / `_empty_no_annotation.png` files, which store min-max normalised
    depth through a jet colormap (OpenCV's COLORMAP_JET differs from matplotlib's jet by at most a few LUT steps).
    """
    import matplotlib
    lut = (matplotlib.colormaps[cmap](np.linspace(0, 1, n))[:, :3] * 255).astype(np.float32)
    px = np.asarray(rgb, dtype=np.float32)[..., :3].reshape(-1, 3)
    out = np.empty(len(px), dtype=np.float32)
    for a in range(0, len(px), 65536):
        d = ((px[a:a + 65536, None, :] - lut[None]) ** 2).sum(-1)
        out[a:a + 65536] = d.argmin(1) / (n - 1)
    return out.reshape(np.asarray(rgb).shape[:2])


def normalise(img: np.ndarray) -> np.ndarray:
    lo, hi = np.nanmin(img), np.nanmax(img)
    return (img - lo) / (hi - lo if hi > lo else 1.0)
