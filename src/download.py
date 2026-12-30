"""Download raw open data (CVM DFP, CVM registry, CVM FRE, BCB Selic) into data/raw/.

Files already present are not downloaded again (delete data/raw to force a refresh).
The access date of each file is recorded in data/raw/manifest.json.
"""
from __future__ import annotations

import datetime as dt
import json
import time

import requests

from . import config as C


def _get(url: str, dest, retries: int = 3) -> None:
    for attempt in range(retries):
        try:
            with requests.get(url, stream=True, timeout=120,
                              headers={"User-Agent": "research-script/1.0"}) as r:
                r.raise_for_status()
                tmp = dest.with_suffix(dest.suffix + ".part")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                tmp.replace(dest)
            return
        except requests.RequestException as e:  # pragma: no cover - network
            if attempt == retries - 1:
                raise
            print(f"  retry {url}: {e}")
            time.sleep(5)


def download_all(force: bool = False) -> dict:
    C.RAW.mkdir(parents=True, exist_ok=True)
    man_path = C.RAW / "manifest.json"
    manifest = json.loads(man_path.read_text()) if man_path.exists() else {}
    today = dt.date.today().isoformat()
    jobs = [(C.DFP_URL.format(year=y), C.RAW / f"dfp_cia_aberta_{y}.zip")
            for y in range(C.FIRST_YEAR, C.LAST_YEAR + 1)]
    jobs += [(C.CAD_URL, C.RAW / "cad_cia_aberta.csv"),
             (C.FRE_URL.format(year=C.FRE_YEAR), C.RAW / f"fre_cia_aberta_{C.FRE_YEAR}.zip"),
             (C.SELIC_URL, C.RAW / "selic_sgs4189.json")]
    for url, dest in jobs:
        if dest.exists() and not force and dest.stat().st_size > 0:
            continue
        print(f"  downloading {url}")
        _get(url, dest)
        manifest[dest.name] = {"url": url, "accessed": today, "bytes": dest.stat().st_size}
    for url, dest in jobs:  # files cached before the manifest existed
        manifest.setdefault(dest.name, {"url": url, "accessed": today, "bytes": dest.stat().st_size})
    man_path.write_text(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    download_all()
