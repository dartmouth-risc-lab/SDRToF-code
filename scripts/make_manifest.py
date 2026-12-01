"""Write MANIFEST.json: the data files that belong to the Zenodo record, with sizes and SHA-256.

    python scripts/make_manifest.py

Run it from a checkout where the data files are in place. fetch_data.py and upload_zenodo.py both read the result.
"""
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

DATA = [
    "music/direct_mary/rx_iq_sc16_10msps_TxRxFb_900_900_10_marylamb_10s.bin",
    "music/direct_mary/rx_meta_10msps_TxRxFb_900_900_10_marylamb_10s.csv",
    "music/direct_mary/rawAudio_marylamb.wav",
    "music/reference_mic/Marylamb-laptop.wav",
    "tuning-fork/rx_iq_sc16_10msps_TxRxFb_900_900_10_512hz_iter1_25s.bin",
    "tuning-fork/rx_meta_10msps_TxRxFb_900_900_10_512hz_iter1_25s.csv",
    "power-tools/hackzall_fig8e-h_fig1a/rx_iq_sc16_10msps_TxRxFb_900_900_10_hacksaw_iter1_10s.bin",
    "power-tools/hackzall_fig8e-h_fig1a/rx_meta_10msps_TxRxFb_900_900_10_hacksaw_iter1_10s.csv",
    "scan-1d/fan_blade/rx_iq_sc16_10msps_TxRxFb_900_900_10_motor_ndf_atten_200hz_2vpp_10s.bin",
    "scan-1d/fan_blade/rx_meta_10msps_TxRxFb_900_900_10_motor_ndf_atten_200hz_2vpp_10s.csv",
    "scan-1d/fan_blade/depth_img_cm_jet.png",
    "2dgalvo/king_queen/rx_iq_sc16_10msps_Fc900_Fb10_kingQueen_3v_4v_100hz_1hz_10s.bin",
    "2dgalvo/king_queen/run_metadata_10msps_Fc900_Fb10_kingQueen_3v_4v_100hz_1hz_10s.json",
    "2dgalvo/king_queen/reference/frame_0000_empty_no_annotation.png",
    "demo-interstellar/A_mic_noVac_14.60s.wav",
    "demo-interstellar/A_sdrP_noVac_14.60s.wav",
    "demo-interstellar/B_mic_vac_9.20s.wav",
    "demo-interstellar/B_sdrP_vac_9.20s.wav",
    "demo-interstellar/interstellar_vacuum_demo_D_v1.mp4",
    "demo-interstellar/alignment.json",
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 24):
            h.update(block)
    return h.hexdigest()


def main():
    names = [Path(p).name for p in DATA]
    assert len(set(names)) == len(names), "file names must be unique (Zenodo has no folders)"
    old = REPO / "MANIFEST.json"
    record = json.loads(old.read_text()).get("record", "") if old.exists() else ""
    files = []
    for p in DATA:
        f = REPO / p
        files.append({"path": p, "name": f.name, "bytes": f.stat().st_size, "sha256": sha256(f)})
        print(f"{files[-1]['bytes'] / 1e6:9.1f} MB  {p}")
    (REPO / "MANIFEST.json").write_text(json.dumps({"record": record, "files": files}, indent=1) + "\n")
    print(f"{sum(f['bytes'] for f in files) / 1e9:.2f} GB in {len(files)} files -> MANIFEST.json")


if __name__ == "__main__":
    main()
