"""Download the data files from Zenodo into this folder and check them.

    python scripts/fetch_data.py --list              # what is available, with sizes
    python scripts/fetch_data.py music tuning-fork   # only these folders
    python scripts/fetch_data.py                     # everything (about 2.7 GB)

Files go to the paths listed in MANIFEST.json, which is where the tutorials look for them.
"""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
URL = "https://zenodo.org/records/{record}/files/{name}?download=1"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 24):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="*", help="top-level folders to fetch (default: all)")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    man = json.loads((REPO / "MANIFEST.json").read_text())
    files = [f for f in man["files"] if not args.folders or f["path"].split("/")[0] in args.folders]
    if not files:
        print("no files match; folders are:", sorted({f["path"].split("/")[0] for f in man["files"]}))
        return 1
    if args.list:
        for f in files:
            print(f"{f['bytes'] / 1e6:9.1f} MB  {f['path']}")
        return 0
    if not man["record"]:
        print("MANIFEST.json has no Zenodo record number yet.")
        return 1

    for f in files:
        dest = REPO / f["path"]
        if dest.exists() and dest.stat().st_size == f["bytes"] and sha256(dest) == f["sha256"]:
            print("have      ", f["path"])
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"download   {f['path']} ({f['bytes'] / 1e6:.1f} MB)")
        urllib.request.urlretrieve(URL.format(record=man["record"], name=f["name"]), dest)
        if sha256(dest) != f["sha256"]:
            print("checksum mismatch:", f["path"], file=sys.stderr)
            return 1
    print("done, all files checked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
