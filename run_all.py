"""End-to-end pipeline: download -> extract -> panel -> descriptives -> regression -> memos.

Usage:  python run_all.py
Raw files are cached in data/raw/ (delete the folder to force a fresh download).
"""
from __future__ import annotations

import time
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)

from src import config as C  # noqa: E402
from src import descriptives, download, extract, memo, panel, regression  # noqa: E402


def main() -> None:
    t0 = time.time()
    for d in (C.RAW, C.PROCESSED, C.FIG, C.TAB, C.MEMOS):
        d.mkdir(parents=True, exist_ok=True)
    print("[1/6] download (cached files are reused)")
    download.download_all()
    print("[2/6] extract standardized statements")
    st, audit = extract.build_statements()
    audit.to_csv(C.TAB / "extraction_audit.csv", index=False)
    print("[3/6] build panel and apply sample rules")
    p, flow = panel.build_panel(st)
    print(flow.to_string(index=False))
    print("[4/6] descriptive statistics and figures")
    descriptives.run(p, flow)
    print("[5/6] regressions")
    regression.run(p)
    print("[6/6] credit memos")
    for m in memo.run(p):
        print(f"  {m['name']}: credit view {m['view']} (stress peak ND/EBITDA {m['crit']['peak_nd_ebitda']:.2f}x, "
              f"min coverage {m['crit']['min_coverage']:.2f}x)")
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
