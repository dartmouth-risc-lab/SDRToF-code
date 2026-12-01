"""sdrtof - processing code for "SDR-ToF" (SIGGRAPH Asia 2026, ACM TOG 45(6):224).

Modules
-------
io       load USRP captures of every metadata era (rx_meta_*.csv, run_metadata_*.json, FMCW json)
iq       blind IQ-imbalance estimation / correction (Fig. 4)
filters  multi-stage FIR decimation 10 MS/s -> 156.25 kS/s (Fig. 13/14)
pll      drift-removing digital PLL, paper form of the loop gain (Fig. 5)
depth    phase -> depth, depth noise vs bandwidth (Fig. 6)
vibration displacement, velocity, spectra, strike detection (Figs. 1c, 7a, 8)
audio    phase -> audio, spectral gating (Fig. 7, Supp. Figs. 4/5)
scan1d   1D galvo line-scan reconstruction (Fig. 9)
unwrap   temporal and dual-frequency phase unwrapping (Fig. 12)
galvo2d  2D Lissajous galvo reconstruction (Figs. 1e, 10, 11)
mtf      slanted-edge MTF (Supp. Fig. 2)
"""

from .io import Capture, load_iq, open_capture  # noqa: F401
from .iq import IQCorrection, apply_iq_correction, estimate_iq_correction  # noqa: F401
from .filters import decimate  # noqa: F401
from .pll import downconvert, process_phase_pll  # noqa: F401
from .depth import depth_noise_vs_bandwidth, phase_to_depth, rad_to_m  # noqa: F401

__version__ = "1.0.0"
