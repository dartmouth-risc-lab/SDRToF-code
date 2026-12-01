"""Download SDR-ToF experiments from Zenodo, check them, and unpack them where the tutorials expect them.

    python scripts/fetch_data.py --list                     # what is available, with sizes and paper figures
    python scripts/fetch_data.py tuning-fork_512hz          # one experiment
    python scripts/fetch_data.py music 2dgalvo_king_queen   # a group name gets every experiment that starts with it
    python scripts/fetch_data.py --tutorials                # just what the tutorials need (~2.7 GB)
    python scripts/fetch_data.py --all                      # everything (~14 GB)

The Zenodo record has one zip per experiment. Each zip keeps the repository paths inside it, so it is unpacked in the
repository root and deleted afterwards. Experiments that are already present and pass their checksums are skipped.
"""
import argparse
import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
URL = "https://zenodo.org/records/{record}/files/{name}?download=1"
TUTORIALS = ["music_direct_mary", "tuning-fork_512hz", "power-tools_hackzall", "scan-1d_fan_blade",
             "2dgalvo_king_queen", "demo-interstellar"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 24):
            h.update(block)
    return h.hexdigest()


def present(archive):
    return all((REPO / f["path"]).is_file() and (REPO / f["path"]).stat().st_size == f["bytes"]
               and sha256(REPO / f["path"]) == f["sha256"] for f in archive["files"])


def progress(blocks, block_size, total):
    if total > 0:
        done = min(blocks * block_size, total)
        pct = 100 * done // total
        if pct != getattr(progress, "last", None):     # redraw only when the percentage changes
            progress.last = pct
            print(f"\r    {done / 1e6:8.0f} / {total / 1e6:.0f} MB ({pct}%)", end="", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("experiments", nargs="*", help="experiment names or group prefixes (see --list)")
    ap.add_argument("--list", action="store_true", help="show the experiments and exit")
    ap.add_argument("--tutorials", action="store_true", help="the experiments the tutorials use")
    ap.add_argument("--all", action="store_true", help="every experiment")
    args = ap.parse_args()

    man = json.loads((REPO / "MANIFEST.json").read_text())
    archives = {a["name"].removesuffix(".zip"): a for a in man["archives"]}

    if args.list or not (args.experiments or args.tutorials or args.all):
        print(f"{'experiment':36s} {'size':>8s}  {'paper':26s} description")
        for name, a in archives.items():
            mark = "*" if name in TUTORIALS else " "
            print(f"{name:35s}{mark} {a['bytes'] / 1e9:6.2f} GB  {a['figure']:26s} {a['description']}")
        print(f"\n* used by the tutorials.  Total {sum(a['bytes'] for a in archives.values()) / 1e9:.1f} GB.")
        print("Example: python scripts/fetch_data.py tuning-fork_512hz music")
        return 0

    wanted = list(archives) if args.all else list(TUTORIALS) if args.tutorials else []
    for key in args.experiments:
        hits = [n for n in archives if n.startswith(key)]
        if not hits:
            print(f"unknown experiment '{key}'. Run with --list to see the names.", file=sys.stderr)
            return 1
        wanted += [h for h in hits if h not in wanted]
    if not man.get("record"):
        print("MANIFEST.json has no Zenodo record number yet.", file=sys.stderr)
        return 1

    total = sum(archives[n]["bytes"] for n in wanted)
    print(f"{len(wanted)} experiment(s), up to {total / 1e9:.2f} GB")
    for name in wanted:
        a = archives[name]
        if present(a):
            print(f"  {name}: already here")
            continue
        zp = REPO / f".download_{a['name']}"
        print(f"  {name}: downloading {a['bytes'] / 1e9:.2f} GB")
        try:
            urllib.request.urlretrieve(URL.format(record=man["record"], name=a["name"]), zp, progress)
            print()
            if sha256(zp) != a["sha256"]:
                print(f"  {name}: checksum mismatch, the download is damaged. Run the command again.", file=sys.stderr)
                return 1
            with zipfile.ZipFile(zp) as z:
                z.extractall(REPO)
        finally:
            zp.unlink(missing_ok=True)
        if not present(a):
            print(f"  {name}: unpacked files do not match MANIFEST.json", file=sys.stderr)
            return 1
        print(f"  {name}: done")
    print("All requested experiments are in place and checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
