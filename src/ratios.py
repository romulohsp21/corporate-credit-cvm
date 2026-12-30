"""Credit ratio definitions (docs/design.md, section 4). Inputs in BRL thousands."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import STRESS_THRESHOLD


def _sum_debt(df: pd.DataFrame, loans: str, debs: str, leases: str, parent: str):
    """Return (debt excl. leases, leases, flag_parent_used).

    Sub-accounts are used only if loans + debentures + leases reconcile with the parent account
    (within 1%). Many filers fill only the parent (sub-accounts reported as 0); then the parent is
    used as debt and leases cannot be separated (they stay inside debt, leases = 0).
    """
    # a handful of filings report a debt line with a negative sign (a sign error): take magnitudes
    parent = df[parent].abs()
    df = df.assign(**{c: df[c].abs() for c in (loans, debs, leases)})
    sub3 = df[[loans, debs, leases]].fillna(0).sum(axis=1)
    reconciles = (sub3 - parent.fillna(0)).abs() <= 0.01 * parent.abs().fillna(0) + 1.0
    use_parent = parent.notna() & ~reconciles
    debt = df[[loans, debs]].fillna(0).sum(axis=1).where(~use_parent, parent)
    lease = df[leases].fillna(0).where(~use_parent, 0.0)
    return debt, lease, use_parent


def financial_expenses(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Gross financial expenses (positive number) and the source used.

    1. If the direct sub-lines of 3.06.02 reconcile with 3.06.02 and contain negative items, use the
       absolute sum of the negative items (FX/monetary *gains* netted inside the line are ignored).
    2. Otherwise |3.06.02|.
    If 3.06.02 is zero or missing (some filers report only the net result 3.06), gross financial
    expenses are unknown and coverage is left undefined (the net result would understate them).
    """
    par = df["fin_expenses"]
    neg = df.get("fin_exp_children_neg", pd.Series(np.nan, index=df.index))
    tot = df.get("fin_exp_children_sum", pd.Series(np.nan, index=df.index))
    rec = (tot - par).abs() <= 0.01 * par.abs() + 1.0
    use_children = rec & (neg < 0)
    out = par.abs().where(~use_children, neg.abs())
    src = pd.Series(np.where(use_children, "3.06.02 negative sub-lines", "3.06.02"), index=df.index)
    src = src.where(out.fillna(0) > 0, "none (only net result or zero)")
    out = out.where(out > 0)
    return out, src


def safe_div(num, den, positive_den: bool = False):
    num = pd.Series(num, dtype=float)
    den = pd.Series(den, dtype=float)
    bad = (den == 0) | den.isna() | (den <= 0 if positive_den else False)
    out = num / den.where(~bad)
    return out.replace([np.inf, -np.inf], np.nan)


def add_ratios(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["st_debt"], st_l, f1 = _sum_debt(df, "st_loans", "st_debentures", "st_leases", "st_debt_parent")
    df["lt_debt"], lt_l, f2 = _sum_debt(df, "lt_loans", "lt_debentures", "lt_leases", "lt_debt_parent")
    df["debt_from_parent"] = f1 | f2
    df[["st_debt", "lt_debt"]] = df[["st_debt", "lt_debt"]].fillna(0.0)
    df["gross_debt"] = df["st_debt"] + df["lt_debt"]
    df["leases"] = st_l + lt_l
    df["gross_debt_incl_leases"] = df["gross_debt"] + df["leases"]
    df["cash_total"] = df[["cash", "st_investments"]].fillna(0.0).sum(axis=1)
    df["net_debt"] = df["gross_debt"] - df["cash_total"]
    df["net_debt_incl_leases"] = df["gross_debt_incl_leases"] - df["cash_total"]

    # D&A: DVA 7.04.01 first (fixed account), cash-flow text match as fallback
    dva = df["da_dva"].abs().where(df["da_dva"].abs() > 0)
    cfs = df["da_cfs"].abs().where(df["da_cfs"].abs() > 0)
    df["da"] = dva.fillna(cfs)
    df["da_source"] = np.where(dva.notna(), "DVA", np.where(cfs.notna(), "cash flow", "missing"))
    df["ebitda"] = df["ebit"] + df["da"]

    fin_exp, df["fin_exp_source"] = financial_expenses(df)
    df["fin_exp_abs"] = fin_exp
    df["coverage"] = safe_div(df["ebit"], fin_exp, positive_den=True)
    df["ebitda_coverage"] = safe_div(df["ebitda"], fin_exp, positive_den=True)
    df["nd_ebitda"] = safe_div(df["net_debt"], df["ebitda"], positive_den=True)
    df["nd_ebitda_incl_leases"] = safe_div(df["net_debt_incl_leases"], df["ebitda"], positive_den=True)
    df["current_ratio"] = safe_div(df["current_assets"], df["current_liab"], positive_den=True)
    df["ocf_debt"] = safe_div(df["ocf"], df["gross_debt"], positive_den=True)
    df["st_share"] = safe_div(df["st_debt"], df["gross_debt"], positive_den=True)
    df["leverage"] = safe_div(df["gross_debt"], df["total_assets"], positive_den=True)
    df["leverage_incl_leases"] = safe_div(df["gross_debt_incl_leases"], df["total_assets"], positive_den=True)
    df["cash_to_st_debt"] = safe_div(df["cash_total"], df["st_debt"], positive_den=True)
    rev = df["revenue"]
    df["gross_margin"] = safe_div(df["gross_profit"], rev, positive_den=True)
    df["ebitda_margin"] = safe_div(df["ebitda"], rev, positive_den=True)
    df["ebit_margin"] = safe_div(df["ebit"], rev, positive_den=True)
    df["net_margin"] = safe_div(df["net_income"], rev, positive_den=True)
    df["log_assets"] = np.log(df["total_assets"].where(df["total_assets"] > 0))
    df["stressed"] = np.where(df["coverage"].notna(), (df["coverage"] < STRESS_THRESHOLD).astype(float), np.nan)
    df["identity_gap"] = safe_div((df["total_assets"] - df["total_liab_eq"]).abs(), df["total_assets"],
                                  positive_den=True)
    return df
