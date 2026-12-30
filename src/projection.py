"""3-year credit projection (docs/design.md, section 7.2) and assumption derivation.

Everything is in BRL thousands; rates are decimals (0.14 = 14%).
Only data up to the base fiscal year is used for company assumptions.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd

PROJ_YEARS = 3
TAX_RATE = 0.34
CASH_YIELD_SHARE = 0.90
PAYOUT = 0.25
STRESS_REV_SHOCK = -0.10
STRESS_MARGIN_PP = -0.03
STRESS_SELIC_PP = 0.03


@dataclass
class Assumptions:
    growth: list[float]            # revenue growth per projection year
    ebitda_margin: float
    da_pct: float
    selic: list[float]             # per projection year
    spread: float
    cash_yield_share: float = CASH_YIELD_SHARE
    tax_rate: float = TAX_RATE
    invest_pct: float = 0.0
    payout: float = PAYOUT
    notes: dict = field(default_factory=dict)

    def as_dict(self):
        return asdict(self)


def derive_assumptions(hist: pd.DataFrame, base_year: int, selic_annual: pd.DataFrame,
                       selic_path: list[float]) -> tuple[Assumptions, Assumptions]:
    """hist: one row per fiscal year (index) with revenue, ebitda, da, fin_exp_abs, gross_debt, icf.

    selic_annual: fiscal_year, selic_avg (percent). selic_path: projection Selic in percent.
    Returns (base, stress). Rows after base_year are ignored.
    """
    h = hist.loc[hist.index <= base_year].sort_index()
    yrs = [base_year - 2, base_year - 1, base_year]
    g = h["revenue"].pct_change().loc[yrs]
    growth = float(np.clip(np.median(g), 0.0, 0.10))
    margin = float((h["ebitda"] / h["revenue"]).loc[yrs].mean())
    da_pct = float((h["da"] / h["revenue"]).loc[yrs].mean())
    avg_debt = (h["gross_debt"] + h["gross_debt"].shift(1)) / 2
    s_avg = selic_annual.set_index("fiscal_year")["selic_avg"] / 100
    implied = (h["fin_exp_abs"] / avg_debt).loc[yrs]
    spread = float(np.clip((implied - s_avg.reindex(yrs)).mean(), 0.0, 0.10))
    invest = float(np.clip((-h["icf"] / h["revenue"]).loc[yrs].mean(), 0.0, None))
    selic = [x / 100 for x in selic_path]
    notes = {"implied_cost_by_year": implied.round(4).to_dict(), "growth_by_year": g.round(4).to_dict()}
    base = Assumptions([growth] * PROJ_YEARS, margin, da_pct, selic, spread, invest_pct=invest, notes=notes)
    stress = Assumptions([STRESS_REV_SHOCK] + [0.0] * (PROJ_YEARS - 1), margin + STRESS_MARGIN_PP, da_pct,
                         [s + STRESS_SELIC_PP for s in selic], spread, invest_pct=invest, notes=notes)
    return base, stress


def project(base: dict, a: Assumptions, base_year: int) -> pd.DataFrame:
    """base: dict with revenue, ebitda, da, ebit, fin_exp_abs, net_income, gross_debt, cash_total for the
    base year. Returns a DataFrame indexed by item with columns [base_year, base_year+1, ...]."""
    cols = [base_year] + [base_year + i for i in range(1, PROJ_YEARS + 1)]
    r = {k: {} for k in ["revenue", "ebitda", "da", "ebit", "selic", "cost_of_debt", "interest",
                         "interest_income", "pretax", "tax", "net_income", "investing", "dividends",
                         "fcf", "gross_debt", "cash", "net_debt", "nd_ebitda", "coverage"]}
    y0 = base_year
    r["revenue"][y0] = base["revenue"]
    r["ebitda"][y0] = base["ebitda"]
    r["da"][y0] = base["da"]
    r["ebit"][y0] = base["ebit"]
    r["interest"][y0] = base["fin_exp_abs"]
    r["net_income"][y0] = base["net_income"]
    r["gross_debt"][y0] = base["gross_debt"]
    r["cash"][y0] = base["cash_total"]
    r["net_debt"][y0] = base["gross_debt"] - base["cash_total"]
    r["nd_ebitda"][y0] = r["net_debt"][y0] / base["ebitda"]
    r["coverage"][y0] = base["ebit"] / base["fin_exp_abs"]
    for i, y in enumerate(cols[1:]):
        p = cols[i]
        rev = r["revenue"][p] * (1 + a.growth[i])
        ebitda = rev * a.ebitda_margin
        da = rev * a.da_pct
        ebit = ebitda - da
        selic = a.selic[i]
        cod = selic + a.spread
        interest = r["gross_debt"][p] * cod
        inc = r["cash"][p] * selic * a.cash_yield_share
        pretax = ebit - interest + inc
        tax = max(0.0, pretax) * a.tax_rate
        ni = pretax - tax
        inv = rev * a.invest_pct
        div = max(0.0, ni) * a.payout
        fcf = ebitda - tax - interest + inc - inv - div
        gd = max(0.0, r["gross_debt"][p] - fcf)
        cash = r["cash"][p] + max(0.0, fcf - r["gross_debt"][p])
        vals = dict(revenue=rev, ebitda=ebitda, da=da, ebit=ebit, selic=selic, cost_of_debt=cod,
                    interest=interest, interest_income=inc, pretax=pretax, tax=tax, net_income=ni,
                    investing=inv, dividends=div, fcf=fcf, gross_debt=gd, cash=cash, net_debt=gd - cash,
                    nd_ebitda=(gd - cash) / ebitda, coverage=ebit / interest if interest else np.nan)
        for k, v in vals.items():
            r[k][y] = v
    return pd.DataFrame(r).T.reindex(columns=cols)


def credit_view(stress: pd.DataFrame, cash_2025: float, st_debt_2025: float) -> tuple[str, dict]:
    """Rule from docs/design.md section 7.3, applied to projection years of the stress case."""
    proj = stress.iloc[:, 1:]
    nd = proj.loc["nd_ebitda"]
    peak_nd = float(np.inf if (proj.loc["ebitda"] <= 0).any() else nd.max())
    min_cov = float(proj.loc["coverage"].min())
    liquidity_ok = cash_2025 >= st_debt_2025
    if peak_nd > 4.5 or min_cov < 1.2:
        view = "Weak"
    elif peak_nd <= 3.0 and min_cov >= 2.0 and liquidity_ok:
        view = "Comfortable"
    else:
        view = "Watch"
    return view, {"peak_nd_ebitda": peak_nd, "min_coverage": min_cov, "cash_covers_st_debt": liquidity_ok}
