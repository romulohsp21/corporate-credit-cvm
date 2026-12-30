"""Apply sample rules (docs/design.md, section 5) and build the analysis panel."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config as C
from .ratios import add_ratios


def load_registry() -> pd.DataFrame:
    cad = pd.read_csv(C.RAW / "cad_cia_aberta.csv", sep=";", encoding="latin-1", dtype=str)
    cad["active"] = cad["SIT"].map(C.norm) == "ativo"
    cad = cad.sort_values(["CNPJ_CIA", "active", "DT_REG"]).drop_duplicates("CNPJ_CIA", keep="last")
    cad = cad.rename(columns={"CNPJ_CIA": "cnpj"})
    cad["sector_raw"] = cad["SETOR_ATIV"]
    cad["sector"] = cad["SETOR_ATIV"].map(C.sector_group)
    cad["financial_sector"] = cad["SETOR_ATIV"].map(C.is_financial_sector)
    return cad[["cnpj", "DENOM_COMERC", "SIT", "active", "sector_raw", "sector", "financial_sector",
                "CONTROLE_ACIONARIO"]]


def load_selic() -> pd.DataFrame:
    s = pd.DataFrame(json.loads((C.RAW / "selic_sgs4189.json").read_text()))
    s["date"] = pd.to_datetime(s["data"], format="%d/%m/%Y")
    s["selic"] = s["valor"].astype(float)
    annual = s.groupby(s["date"].dt.year)["selic"].agg(selic_avg="mean", selic_dec="last", n="size")
    annual.index.name = "fiscal_year"
    return annual.reset_index()


def build_panel(st: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (panel, sample_flow table)."""
    cad = load_registry()
    df = st.merge(cad, on="cnpj", how="left")
    df["sector"] = df["sector"].fillna("Holdings & other")
    df["financial_sector"] = df["financial_sector"].fillna(False).astype(bool)
    df = add_ratios(df)
    flow = [("All company-years in DFP files FY2014-FY2025", len(df))]

    layout_ok = (df["desc_ebit"].fillna("").str.startswith("resultado antes do resultado financeiro")
                 & df["desc_st_debt_parent"].fillna("").str.startswith("emprestimos e financiamentos"))
    nonfin = layout_ok & ~df["financial_sector"]
    df = df[nonfin]
    flow.append(("Non-financial (sector and layout checks)", len(df)))
    df = df[(df["total_assets"] >= C.MIN_ASSETS) & (df["revenue"] > 0)]
    flow.append(("Total assets >= BRL 50m and revenue > 0", len(df)))
    df = df[df["identity_gap"] <= C.IDENTITY_TOL]
    flow.append(("Assets = liabilities + equity within 1%", len(df)))
    df = df[(df["fiscal_year"] >= C.FIRST_YEAR) & (df["fiscal_year"] <= C.LAST_YEAR)].copy()

    df["dec_fye"] = pd.to_datetime(df["dt_fim"]).dt.month == 12
    selic = load_selic()
    df = df.merge(selic[["fiscal_year", "selic_avg", "selic_dec"]], on="fiscal_year", how="left")
    df = add_lags(df)
    flow.append(("  of which FY2015-FY2025 (descriptive panel)", int((df["fiscal_year"] >= C.PANEL_START).sum())))
    df.to_parquet(C.PROCESSED / "panel.parquet", index=False)
    return df, pd.DataFrame(flow, columns=["step", "company_years"])


LAG_VARS = ["leverage", "st_share", "log_assets", "ebitda_margin", "coverage", "stressed",
            "nd_ebitda", "leverage_incl_leases", "selic_avg", "fin_exp_abs", "gross_debt", "basis"]


def add_lags(df: pd.DataFrame) -> pd.DataFrame:
    """Lag by one fiscal year within firm; lags are missing if the previous year is not in the data."""
    df = df.sort_values(["cnpj", "fiscal_year"]).copy()
    prev = df[["cnpj", "fiscal_year"] + LAG_VARS].copy()
    prev["fiscal_year"] = prev["fiscal_year"] + 1
    prev = prev.rename(columns={v: f"{v}_l1" for v in LAG_VARS})
    out = df.merge(prev, on=["cnpj", "fiscal_year"], how="left")
    out["d_selic"] = out["selic_avg"] - out["selic_avg_l1"]
    return out
