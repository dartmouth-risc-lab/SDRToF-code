"""
sdrtof.io - format-agnostic loaders for SDR-ToF USRP captures.

Two on-disk formats were produced during the project (see usrp_n210/apps/usrp_full_duplex.cpp history):

Era A (Jan - early May 2026, C++ app writing CSV):
    rx_iq_sc16_<fs>msps_[<name>_]TxRxFb_<txMHz>_<rxMHz>_<fbkHz>_<name>_<dur>s.bin
    rx_meta_<same tag>.csv   header "seq,nsamps,has_time,time_full,time_frac,err_code";
                             only blocks with UHD errors are logged, so it is usually header-only.
    Very early files: rx_iq_sc16_5msps_<name>_<dur>s.bin (no Tx/Rx tag).
    All acquisition parameters live only in the filename.

Era B (May 3 2026 onward, C++ app writing JSON):
    rx_iq_sc16_<fs>msps_Fc<MHz>_Fb<kHz>_<name>_<dur>s.bin
    run_metadata_<same tag>.json   {"run", "files", "requested", "applied", "capture", ...}
    files.iq_bin is a path relative to the original data root (e.g. "May07/music/x.bin"),
    which no longer exists after the files were moved, so we always look next to the json.

Both store interleaved int16 I,Q (sc16), 4 bytes per complex sample, full scale 32768.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SC16_SCALE = 32768.0

_ERA_A = re.compile(r"(?P<fs>\d+(?:\.\d+)?)msps_.*?TxRxFb_(?P<tx>\d+)_(?P<rx>\d+)_(?P<fb>\d+(?:\.\d+)?)")
_ERA_B = re.compile(r"(?P<fs>\d+(?:\.\d+)?)msps_Fc(?P<fc>\d+(?:\.\d+)?)_Fb(?P<fb>\d+(?:\.\d+)?)")
_FS_ONLY = re.compile(r"(?P<fs>\d+(?:\.\d+)?)msps")


@dataclass
class Capture:
    bin_path: Path
    fs: float                    # complex sample rate [S/s]
    tx_freq: float | None        # carrier / LO [Hz]
    rx_freq: float | None
    fb: float | None             # baseband tone [Hz]
    meta_path: Path | None = None
    meta: dict = field(default_factory=dict)

    @property
    def n_samples(self) -> int:
        return self.bin_path.stat().st_size // 4

    @property
    def duration_s(self) -> float:
        return self.n_samples / self.fs

    def __repr__(self) -> str:
        f = lambda v, s: "?" if v is None else f"{v / s:g}"
        return (f"Capture({self.bin_path.name}: fs={f(self.fs, 1e6)} MS/s, "
                f"fc={f(self.tx_freq, 1e6)} MHz, fb={f(self.fb, 1e3)} kHz, "
                f"{self.duration_s:.2f} s, meta={self.meta_path.name if self.meta_path else None})")


def _bin_for(meta_path: Path) -> Path:
    """Find the IQ .bin that belongs to an rx_meta_*.csv / run_metadata_*.json, looking in the same folder."""
    name = meta_path.name
    if name.startswith("run_metadata_"):
        stem = name[len("run_metadata_"):-len(".json")]
    elif name.startswith("rx_meta_"):
        stem = name[len("rx_meta_"):-len(".csv")]
    else:
        raise ValueError(f"not a metadata file: {meta_path}")
    # The .bin repeats the tag with "rx_iq_sc16_" in front; Era A inserts the scene name in different places,
    # so fall back to matching on the shared tokens.
    exact = meta_path.with_name(f"rx_iq_sc16_{stem}.bin")
    if exact.exists():
        return exact
    tokens = set(stem.split("_"))
    cands = [p for p in meta_path.parent.glob("rx_iq_sc16_*.bin")
             if set(p.stem[len("rx_iq_sc16_"):].split("_")) == tokens]
    if len(cands) == 1:
        return cands[0]
    raise FileNotFoundError(f"no unique .bin next to {meta_path} (candidates: {[c.name for c in cands]})")


def _meta_for(bin_path: Path) -> Path | None:
    stem = bin_path.stem[len("rx_iq_sc16_"):]
    for cand in (bin_path.with_name(f"run_metadata_{stem}.json"), bin_path.with_name(f"rx_meta_{stem}.csv")):
        if cand.exists():
            return cand
    tokens = set(stem.split("_"))
    for pat in ("run_metadata_*.json", "rx_meta_*.csv"):
        for p in bin_path.parent.glob(pat):
            tag = p.stem.split("_", 2)[2] if p.name.startswith("run_metadata_") else p.stem[len("rx_meta_"):]
            if set(tag.split("_")) == tokens:
                return p
    return None


def open_capture(path: str | Path, fc: float | None = None, fb: float | None = None) -> Capture:
    """Describe a capture given its .bin, rx_meta_*.csv or run_metadata_*.json path.

    `fc` / `fb` [Hz] fill in parameters the file does not record (the earliest captures, e.g. the 5 MS/s "26"
    target, name only the sample rate; all paper captures used fc = 900 MHz, fb = 10 kHz unless named otherwise).
    """
    path = Path(path).expanduser().resolve()
    if path.suffix == ".bin":
        bin_path, meta_path = path, _meta_for(path)
    else:
        meta_path, bin_path = path, _bin_for(path)

    cap = _from_filename(bin_path, meta_path)
    if meta_path is not None and meta_path.suffix == ".json":
        # Prefer what the radio reported ("applied"), then what was asked for ("requested"), then the filename.
        # Later JSON variants (e.g. the FMCW runs) omit some keys.
        cap.meta = meta = json.loads(meta_path.read_text())
        # The FMCW runs (schema "fmcw-run/1") keep these under "rf" and "waveform" instead.
        a = meta.get("applied") or {**meta.get("rf", {}), **meta.get("waveform", {})}
        r = meta.get("requested", {})
        pick = lambda key, default: float(a.get(key, r.get(key, default)) or default) if (
            a.get(key, r.get(key)) is not None) else default
        cap.fs = pick("sample_rate_sps", cap.fs)
        cap.tx_freq = pick("tx_center_freq_hz", cap.tx_freq)
        cap.rx_freq = pick("rx_center_freq_hz", cap.rx_freq)
        cap.fb = pick("tx_tone_freq_hz", cap.fb)
    if cap.tx_freq is None and fc is not None:
        cap.tx_freq = cap.rx_freq = float(fc)
    if cap.fb is None and fb is not None:
        cap.fb = float(fb)
    return cap


def _from_filename(bin_path: Path, meta_path: Path | None) -> Capture:
    meta: dict = {}
    name = bin_path.name
    if m := _ERA_B.search(name):
        fc = float(m["fc"]) * 1e6
        return Capture(bin_path, float(m["fs"]) * 1e6, fc, fc, float(m["fb"]) * 1e3, meta_path, meta)
    if m := _ERA_A.search(name):
        return Capture(bin_path, float(m["fs"]) * 1e6, float(m["tx"]) * 1e6, float(m["rx"]) * 1e6,
                       float(m["fb"]) * 1e3, meta_path, meta)
    m = _FS_ONLY.search(name)
    return Capture(bin_path, float(m["fs"]) * 1e6 if m else float("nan"), None, None, None, meta_path, meta)


def load_iq(path: str | Path, t_start: float = 0.0, duration: float | None = None,
            mmap: bool = True, **defaults) -> tuple[np.ndarray, Capture]:
    """Return (complex64 samples in [-1, 1), Capture) for a time window of a capture.

    Uses a memory map so multi-GB captures can be sliced without loading them fully.
    """
    cap = open_capture(path, **defaults)   # defaults: fc=, fb= for captures that do not record them
    i0 = int(round(t_start * cap.fs))
    n = cap.n_samples - i0 if duration is None else min(int(round(duration * cap.fs)), cap.n_samples - i0)
    raw = (np.memmap(cap.bin_path, dtype=np.int16, mode="r") if mmap
           else np.fromfile(cap.bin_path, dtype=np.int16))
    iq = raw[2 * i0: 2 * (i0 + n)].astype(np.float32).view(np.complex64) / SC16_SCALE
    return iq, cap


def read_rx_events(meta_path: str | Path) -> np.ndarray:
    """Era A rx_meta_*.csv (or Era B rx_events_*.csv) as a structured array; empty if header-only."""
    data = np.genfromtxt(meta_path, delimiter=",", names=True, dtype=None, encoding=None)
    return np.atleast_1d(data) if data.size else data


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        print(open_capture(p))
