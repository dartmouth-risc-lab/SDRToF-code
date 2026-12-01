"""Multi-stage Kaiser FIR decimation, paper Fig. 13 / Fig. 14.

`decimate` calls the vendored canonical IQ_Filter (sdrtof/_iq_filter.py) with the settings the paper figures use:
10 MS/s -> /8 -> /4 -> /2 -> 156.25 kS/s, 20 kHz measurement bandwidth, 5 kHz final transition band.
The output is trimmed for FIR group delay and start-up transient, so it is shorter than len(x) / prod(factors).
"""

from __future__ import annotations

import contextlib
import io

import numpy as np

from . import _iq_filter

PAPER_FACTORS = (8, 4, 2)
PAPER_BW_HZ = 20e3
PAPER_TRANSITION_HZ = 5e3


def decimate(x: np.ndarray, fs: float, factors=PAPER_FACTORS, bw_hz: float = PAPER_BW_HZ,
             transition_hz: float = PAPER_TRANSITION_HZ, verbose: bool = False) -> tuple[np.ndarray, float]:
    """Return (decimated complex IQ, output sample rate)."""
    fs_out = fs / float(np.prod(factors))
    out = io.StringIO()
    with contextlib.redirect_stdout(out) if not verbose else contextlib.nullcontext():
        y, fs_final = _iq_filter.IQ_filter(x, fs, fs_out, bw_hz, 0.0, transition_hz, DECIM_FACTORS=list(factors))
    return y, fs_final
