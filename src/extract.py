"""Read CVM DFP zips and build one row per company x fiscal year with the mapped accounts.

Output: data/processed/statements.parquet (BRL thousands).
"""
from __future__ import annotations

import io
import zipfile

import numpy as np
import pandas as pd

from . import config as C

STMT_FILES = {"BPA": ["BPA"], "BPP": ["BPP"], "DRE": ["DRE"], "DFC": ["DFC_MI", "DFC_MD"], "DVA": ["DVA"]}
USECOLS = ["CNPJ_CIA", "DT_REFER", "VERSAO", "DENOM_CIA", "CD_CVM", "ESCALA_MOEDA",
           "ORDEM_EXERC", "DT_FIM_EXERC", "CD_CONTA", "DS_CONTA", "VL_CONTA"]


def read_member(z: zipfile.ZipFile, name: str) -> pd.DataFrame:
    """Read one CSV member, keep current-year rows of the latest filing, scale to BRL thousands."""
    if name not in z.namelist():
        return pd.DataFrame(columns=USECOLS + ["value"])
    raw = z.read(name)
    df = pd.read_csv(io.BytesIO(raw), sep=";", encoding="latin-1", dtype=str, usecols=USECOLS)
    return clean_rows(df)


def clean_rows(df: pd.DataFrame) -> pd.DataFrame:
    """ÚLTIMO only; latest DT_REFER then highest VERSAO per company; values in BRL thousands."""
    df = df[df["ORDEM_EXERC"].map(C.norm) == "ultimo"].copy()
    if df.empty:
        return df.assign(value=pd.Series(dtype=float))
    df["VERSAO"] = pd.to_numeric(df["VERSAO"], errors="coerce")
    # latest DT_REFER, then the highest version within that DT_REFER
    last_ref = df.groupby("CNPJ_CIA")["DT_REFER"].transform("max")
    df = df[df["DT_REFER"] == last_ref]
    last_ver = df.groupby("CNPJ_CIA")["VERSAO"].transform("max")
    df = df[df["VERSAO"] == last_ver]
    v = pd.to_numeric(df["VL_CONTA"], errors="coerce")
    scale = np.where(df["ESCALA_MOEDA"].map(C.norm) == "unidade", 1 / 1000.0, 1.0)
    df["value"] = v * scale
    return df.drop_duplicates(["CNPJ_CIA", "CD_CONTA"], keep="first")


def da_from_cashflow(dfc: pd.DataFrame) -> pd.Series:
    """Fallback D&A: sum of |6.01.01.*| lines mentioning depreciation/amortization/depletion."""
    sub = dfc[dfc["CD_CONTA"].str.startswith("6.01.01.")].copy()
    d = sub["DS_CONTA"].map(C.norm)
    keep = d.str.contains("|".join(C.DA_KEYWORDS)) & ~d.str.contains("|".join(C.DA_EXCLUDE))
    sub = sub[keep]
    return sub.groupby("CNPJ_CIA")["value"].apply(lambda s: s.abs().sum())


def fin_expense_children(dre: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Direct sub-lines of 3.06.02 (financial expenses): sum of negative items and total.

    Some companies net FX / monetary-correction *gains* inside 3.06.02; the sum of the negative
    sub-lines recovers the gross expense in that case.
    """
    sub = dre[dre["CD_CONTA"].str.fullmatch(r"3\.06\.02\.\d+")]
    neg = sub.groupby("CNPJ_CIA")["value"].apply(lambda s: s.clip(upper=0).sum())
    tot = sub.groupby("CNPJ_CIA")["value"].sum()
    return neg, tot


def extract_year(year: int) -> tuple[pd.DataFrame, dict]:
    z = zipfile.ZipFile(C.RAW / f"dfp_cia_aberta_{year}.zip")
    out = {}
    audit = {"year": year, "desc_mismatch": 0}
    frames = {}
    for basis in ("con", "ind"):
        for stmt, members in STMT_FILES.items():
            parts = [read_member(z, f"dfp_cia_aberta_{m}_{basis}_{year}.csv") for m in members]
            parts = [p for p in parts if not p.empty]
            df = pd.concat(parts) if parts else pd.DataFrame(columns=USECOLS + ["value"])
            # a company files either the indirect (MI) or direct (MD) cash flow; keep first if both
            df = df.drop_duplicates(["CNPJ_CIA", "CD_CONTA"], keep="first")
            frames[(basis, stmt)] = df
        rows = {}
        for item, (stmt, code, descs) in C.ACCOUNTS.items():
            df = frames[(basis, stmt)]
            sel = df[df["CD_CONTA"] == code]
            ok = sel["DS_CONTA"].map(C.norm).map(lambda s: any(s.startswith(p) for p in descs))
            audit["desc_mismatch"] += int((~ok).sum()) if basis == "con" else 0
            rows[item] = sel[ok].set_index("CNPJ_CIA")["value"]
            # keep the description of layout-critical accounts for the financial filter
            if item in ("ebit", "st_debt_parent"):
                rows[f"desc_{item}"] = sel.set_index("CNPJ_CIA")["DS_CONTA"].map(C.norm)
        wide = pd.DataFrame(rows)
        wide["da_cfs"] = da_from_cashflow(frames[(basis, "DFC")])
        fe_neg, fe_sum = fin_expense_children(frames[(basis, "DRE")])
        wide["fin_exp_children_neg"] = fe_neg
        wide["fin_exp_children_sum"] = fe_sum
        meta = frames[(basis, "BPA")].drop_duplicates("CNPJ_CIA").set_index("CNPJ_CIA")
        wide["name"] = meta["DENOM_CIA"]
        wide["cd_cvm"] = meta["CD_CVM"]
        wide["dt_fim"] = meta["DT_FIM_EXERC"]
        wide["basis"] = basis
        out[basis] = wide
    con, ind = out["con"], out["ind"]
    use_con = con.index[con["total_assets"].fillna(0) > 0]
    ind = ind.drop(index=ind.index.intersection(use_con))
    res = pd.concat([con.loc[use_con], ind[ind["total_assets"].fillna(0) > 0]])
    res.index.name = "cnpj"
    res = res.reset_index()
    res["file_year"] = year
    res["fiscal_year"] = pd.to_datetime(res["dt_fim"]).dt.year
    audit["n_con"] = len(use_con)
    audit["n_ind_only"] = int((res["basis"] == "ind").sum())
    return res, audit


def build_statements() -> tuple[pd.DataFrame, pd.DataFrame]:
    frames, audits = [], []
    for y in range(C.FIRST_YEAR, C.LAST_YEAR + 1):
        df, a = extract_year(y)
        print(f"  {y}: {a['n_con']} consolidated, {a['n_ind_only']} individual-only")
        frames.append(df)
        audits.append(a)
    st = pd.concat(frames, ignore_index=True)
    # one row per company x fiscal year (a fiscal-year change could create two; keep latest file)
    st = st.sort_values(["cnpj", "fiscal_year", "file_year"]).drop_duplicates(
        ["cnpj", "fiscal_year"], keep="last")
    C.PROCESSED.mkdir(parents=True, exist_ok=True)
    st.to_parquet(C.PROCESSED / "statements.parquet", index=False)
    return st, pd.DataFrame(audits)
