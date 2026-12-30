"""Tiny DataFrame -> GitHub markdown table helper (avoids an extra dependency)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def fmt_cell(v, floatfmt: str = ".2f") -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return ""
    if isinstance(v, (bool, np.bool_)):
        return str(v)
    if isinstance(v, (int, np.integer)):
        return f"{v:,}" if abs(v) >= 10_000 else str(v)  # keeps years as 2025, not 2,025
    if isinstance(v, (float, np.floating)):
        return format(float(v), floatfmt)
    return str(v)


def to_md(df: pd.DataFrame, floatfmt: str = ".2f", index: bool = True) -> str:
    d = df.reset_index() if index else df
    cols = [str(c) for c in d.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in d.itertuples(index=False):
        lines.append("| " + " | ".join(fmt_cell(v, floatfmt) for v in row) + " |")
    return "\n".join(lines) + "\n"
