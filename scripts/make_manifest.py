"""Pack the SDR-ToF data into one zip per experiment and write MANIFEST.json.

    python scripts/make_manifest.py --src ../../datasets_code --src . --out ../zenodo_zips

Zenodo has no folders, so each experiment becomes one zip whose members keep their repository paths
(e.g. `tuning-fork/rx_iq_...bin`). Unzipping in the repository root puts every file where the tutorials expect it.
Sources are searched in order; a path found in a later source replaces the earlier one.
fetch_data.py and upload_zenodo.py both read MANIFEST.json.
"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# name: (paper figure, description, [folders or files], [substrings of paths to leave out])
EXPERIMENTS = {
    "music_direct_mary": ("Fig. 7(b)", "Speaker playing 'Mary had a little lamb', laser on the cone; laptop-microphone reference",
                          ["music/direct_mary", "music/reference_mic"], []),
    "music_direct_guitar": ("Fig. 7(b), Supp. Figs. 4-5", "Speaker playing guitar notes C-A, laser on the cone; static capture; spectral-gating notebook",
                            ["music/direct_guitar", "music/code"], []),
    "music_indirect_mary": ("Fig. 7(c)", "'Mary had a little lamb' recovered indirectly from an object near the speaker; static capture",
                            ["music/indirect_mary"], []),
    "music_indirect_guitar_chipbag": ("Fig. 7(c)", "Guitar recovered from a chip bag next to the speaker; static capture",
                                      ["music/indirect_guitar_chipbag"], []),
    "tuning-fork_426hz": ("Fig. 7(a)", "426 Hz tuning fork, laser on the tip (iter0) and the middle (iter1)",
                          ["tuning-fork"], ["512hz", "reference_figures_fig1c", "tuningFork_results"]),
    "tuning-fork_512hz": ("Fig. 1(c)", "512 Hz tuning fork struck once (structural damping)",
                          ["tuning-fork"], ["426hz", "tuningFork_results"]),
    "power-tools_multitool": ("Fig. 8(a-d)", "Milwaukee Multi-Tool (~300 Hz)", ["power-tools/multitool_fig8a-d"], []),
    "power-tools_hackzall": ("Fig. 8(e-h), Fig. 1(a)", "Hackzall reciprocating saw (~50 Hz)",
                             ["power-tools/hackzall_fig8e-h_fig1a"], []),
    "scan-1d_fan_blade": ("Fig. 9, Fig. 1(d)", "Spinning fan blade, 1D galvo line scan at 200 Hz", ["scan-1d/fan_blade"], []),
    "scan-1d_phase_unwrap_temporal": ("Fig. 12(a-c)", "Temporal phase unwrapping", ["scan-1d/phase_unwrap_temporal"], []),
    "scan-1d_three_reflectors_dual_freq": ("Fig. 12(d-f)", "Three reflectors scanned at 900 and 1000 MHz (dual-frequency unwrapping)",
                                           ["scan-1d/three_reflectors_dual_freq"], []),
    "2dgalvo_pawn": ("Fig. 10 (top)", "2D galvo scan of a chess pawn", ["2dgalvo/pawn"], ["iter_10s"]),
    "2dgalvo_king_queen": ("Fig. 10 (bottom)", "2D galvo scan of a chess king and queen", ["2dgalvo/king_queen"], []),
    "2dgalvo_fan_cube_circle": ("Fig. 11, Fig. 1(f)", "2D galvo scan of a rotating fan next to a cube and a cylinder",
                                ["2dgalvo/fan_cube_circle"], []),
    "2dgalvo_target_26": ("Fig. 1(e)", "2D galvo scan of a '26' target (5 MS/s)", ["2dgalvo/target_26"], []),
    "supp_amplitude_vs_phase": ("Supp. Fig. 1", "Liquid-crystal shutter at 10 Hz and 100 Hz: phase ignores amplitude changes",
                                ["supplementary/amp-phase-fig1"], []),
    "supp_lateral_resolution": ("Supp. Fig. 2", "Slanted-edge scans along the fast (x) and slow (y) galvo axes (MTF50)",
                                ["supplementary/lateral-resolution-fig2"], ["_DUPLICATE", "WRONG_", "CLAUDE_MTF.md", "MTF_paper_notes.md"]),
    "demo-interstellar": ("Demo video", "Optical microphone in a vacuum chamber: finished audio and video (not raw captures)",
                          ["demo-interstellar"], []),
}
SKIP = [".ipynb_checkpoints", "__pycache__", "_not_used_in_paper", "_COPYRIGHTED", ".pytest_cache"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 24):
            h.update(block)
    return h.hexdigest()


def collect(sources, items, exclude):
    found = {}
    for src in sources:
        for item in items:
            p = src / item
            paths = [p] if p.is_file() else sorted(q for q in p.rglob("*") if q.is_file()) if p.is_dir() else []
            for q in paths:
                rel = q.relative_to(src).as_posix()
                if not any(s in rel for s in SKIP + exclude):
                    found[rel] = q
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", action="append", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", nargs="*", help="rebuild only these archives")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    old = REPO / "MANIFEST.json"
    old = json.loads(old.read_text()) if old.exists() else {}
    previous = {a["name"]: a for a in old.get("archives", [])}
    archives = []
    for name, (figure, desc, items, exclude) in EXPERIMENTS.items():
        if args.only and name not in args.only and name in previous:
            archives.append(previous[name])
            continue
        files = collect(args.src, items, exclude)
        assert files, f"{name}: no files found"
        zp = args.out / f"{name}.zip"
        members = []
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:   # raw I/Q does not compress
            for rel, q in sorted(files.items()):
                z.write(q, rel)
                members.append({"path": rel, "bytes": q.stat().st_size, "sha256": sha256(q)})
        archives.append({"name": f"{name}.zip", "figure": figure, "description": desc,
                         "bytes": zp.stat().st_size, "sha256": sha256(zp), "files": members})
        print(f"{zp.stat().st_size / 1e9:6.2f} GB  {name}.zip  ({len(members)} files)", flush=True)
    (REPO / "MANIFEST.json").write_text(json.dumps({"record": old.get("record", ""), "archives": archives}, indent=1) + "\n")
    print(f"{sum(a['bytes'] for a in archives) / 1e9:.2f} GB in {len(archives)} archives -> MANIFEST.json")


if __name__ == "__main__":
    main()
