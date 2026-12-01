"""Create a Zenodo record from MANIFEST.json and upload the data files. Needs `pip install requests`.

    export ZENODO_TOKEN=...                       # token with deposit:write and deposit:actions
    python scripts/upload_zenodo.py               # make a draft and upload; nothing is public yet
    python scripts/upload_zenodo.py --deposition 123456    # continue an existing draft
    python scripts/upload_zenodo.py --deposition 123456 --publish
    python scripts/upload_zenodo.py --sandbox     # same, on sandbox.zenodo.org (separate account and token)

Publishing cannot be undone. Look at the draft on zenodo.org first.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

REPO = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sandbox", action="store_true")
    ap.add_argument("--deposition", type=int)
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()

    host = "https://sandbox.zenodo.org" if args.sandbox else "https://zenodo.org"
    token = os.environ.get("ZENODO_TOKEN")
    if not token:
        sys.exit("set ZENODO_TOKEN first")
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {token}"
    api = host + "/api/deposit/depositions"

    if args.deposition:
        dep = s.get(f"{api}/{args.deposition}")
    else:
        dep = s.post(api, json={})
    dep.raise_for_status()
    dep = dep.json()
    dep_id, bucket = dep["id"], dep["links"]["bucket"]
    have = {f["filename"]: f["filesize"] for f in s.get(f"{api}/{dep_id}/files").json()}

    man = json.loads((REPO / "MANIFEST.json").read_text())
    for f in man["files"]:
        if have.get(f["name"]) == f["bytes"]:
            print("already there", f["name"])
            continue
        print(f"uploading {f['name']} ({f['bytes'] / 1e6:.0f} MB)", flush=True)
        for attempt in range(1, 6):             # Zenodo sometimes answers 500 or 504; just try again
            with open(REPO / f["path"], "rb") as fh:
                r = s.put(f"{bucket}/{f['name']}", data=fh, headers={"Content-Type": "application/octet-stream"})
            if r.ok:
                break
            print(f"  attempt {attempt} failed ({r.status_code})", flush=True)
            time.sleep(20 * attempt)
        r.raise_for_status()

    meta = json.loads((Path(__file__).parent / "zenodo_metadata.json").read_text())
    s.put(f"{api}/{dep_id}", json={"metadata": meta}).raise_for_status()
    dep = s.get(f"{api}/{dep_id}").json()
    print("draft:", dep["links"]["html"])
    print("reserved DOI:", dep["metadata"].get("prereserve_doi", {}).get("doi"))
    if args.publish:
        s.post(f"{api}/{dep_id}/actions/publish").raise_for_status()
        print("published")
    return 0


if __name__ == "__main__":
    sys.exit(main())
