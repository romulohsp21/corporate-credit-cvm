"""Part 1: distribution of credit ratios by year and sector."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import config as C  # noqa: E402
from .mdtable import to_md  # noqa: E402

RATIOS = ["nd_ebitda", "coverage", "ebitda_coverage", "leverage", "st_share", "current_ratio",
          "ocf_debt", "gross_margin", "ebitda_margin", "ebit_margin", "net_margin"]
LABELS = {"nd_ebitda": "Net debt / EBITDA (x)", "coverage": "EBIT / fin. expenses (x)",
          "ebitda_coverage": "EBITDA / fin. expenses (x)", "leverage": "Gross debt / assets",
          "st_share": "Short-term share of debt", "current_ratio": "Current ratio (x)",
          "ocf_debt": "OCF / gross debt", "gross_margin": "Gross margin", "ebitda_margin": "EBITDA margin",
          "ebit_margin": "EBIT margin", "net_margin": "Net margin"}

plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.alpha": 0.3, "font.size": 9})


def _md(df: pd.DataFrame, path, floatfmt=".2f") -> None:
    path.write_text(to_md(df, floatfmt), encoding="utf-8")


def save_table(df: pd.DataFrame, name: str, floatfmt=".2f") -> None:
    df.to_csv(C.TAB / f"{name}.csv")
    _md(df, C.TAB / f"{name}.md", floatfmt)


def yearly_medians(p: pd.DataFrame) -> pd.DataFrame:
    g = p.groupby("fiscal_year")
    out = g[RATIOS].median()
    out.insert(0, "n_firms", g.size())
    out["share_stressed"] = g["stressed"].mean()
    out["share_ebitda_nonpos"] = g.apply(lambda d: (d["ebitda"] <= 0).mean(), include_groups=False)
    out["share_nd_ebitda_gt3"] = g.apply(
        lambda d: ((d["nd_ebitda"] > 3) | (d["ebitda"] <= 0) & (d["net_debt"] > 0)).mean(), include_groups=False)
    out["selic_avg"] = g["selic_avg"].first()
    return out


def yearly_aggregates(p: pd.DataFrame) -> pd.DataFrame:
    g = p.groupby("fiscal_year")
    s = g[["net_debt", "gross_debt", "ebitda", "ebit", "fin_exp_abs", "revenue", "total_assets"]].sum()
    out = pd.DataFrame({
        "agg_nd_ebitda": s["net_debt"] / s["ebitda"],
        "agg_coverage": s["ebit"] / s["fin_exp_abs"],
        "agg_leverage": s["gross_debt"] / s["total_assets"],
        "agg_gross_debt_brl_bn": s["gross_debt"] / 1e6,
    })
    # the two largest groups dominate the aggregates; show the aggregate without them
    big = p.groupby("cnpj")["total_assets"].max().nlargest(2).index
    q = p[~p["cnpj"].isin(big)].groupby("fiscal_year")[["net_debt", "ebitda", "ebit", "fin_exp_abs"]].sum()
    out["agg_nd_ebitda_ex_top2"] = q["net_debt"] / q["ebitda"]
    out["agg_coverage_ex_top2"] = q["ebit"] / q["fin_exp_abs"]
    return out


def implied_cost(p: pd.DataFrame) -> pd.Series:
    """Median of financial expenses / average gross debt (firms with debt >= 5% of assets)."""
    q = p[(p["gross_debt"] > 0) & (p["gross_debt_l1"] > 0) & (p["leverage"] >= 0.05)]
    avg = (q["gross_debt"] + q["gross_debt_l1"]) / 2
    return (q["fin_exp_abs"] / avg).groupby(q["fiscal_year"]).median()


def key_figure(p: pd.DataFrame, med: pd.DataFrame) -> None:
    yrs = med.index
    q = p.groupby("fiscal_year")["nd_ebitda"].quantile([0.25, 0.75]).unstack()
    cost = implied_cost(p)
    fig, ax = plt.subplots(1, 3, figsize=(12, 3.6))
    ax[0].plot(yrs, med["selic_avg"], color="black", marker="o", label="Selic, annual average")
    ax[0].plot(cost.index, cost * 100, color="tab:red", marker="s",
               label="Median fin. expenses / avg gross debt")
    ax[0].set_title("Policy rate and implied cost of debt (%)")
    ax[0].legend(fontsize=7, loc="upper left")
    ax[1].fill_between(yrs, q[0.25], q[0.75], color="tab:blue", alpha=0.15, label="Interquartile range")
    ax[1].plot(yrs, med["nd_ebitda"], color="tab:blue", marker="o", label="Median")
    ax[1].axvline(2018.5, color="grey", ls=":", lw=1)
    ax[1].text(2018.6, ax[1].get_ylim()[1] * 0.92, "IFRS 16", fontsize=7, color="grey")
    ax[1].set_title("Net debt / EBITDA (x), firms with EBITDA > 0")
    ax[1].legend(fontsize=7, loc="upper right")
    ax[2].bar(yrs, med["share_stressed"] * 100, color="tab:orange", alpha=0.8,
              label="% of firms with EBIT / fin. exp. < 1.5x")
    a2 = ax[2].twinx()
    a2.plot(yrs, med["coverage"], color="tab:green", marker="o", label="Median coverage (rhs)")
    a2.spines["top"].set_visible(False)
    a2.grid(False)
    ax[2].set_title("Interest-coverage stress")
    h1, l1 = ax[2].get_legend_handles_labels()
    h2, l2 = a2.get_legend_handles_labels()
    ax[2].legend(h1 + h2, l1 + l2, fontsize=7, loc="lower left")
    ax[2].set_ylim(0, 75)
    for a in ax:
        a.set_xticks(list(yrs)[::2])
    fig.suptitle("Brazilian listed non-financial companies, FY2015-FY2025 (CVM DFP filings)", fontsize=10)
    fig.text(0.01, 0.005, "Source: CVM open data (DFP), BCB SGS 4189. Gross debt excludes leases. "
             "Educational analysis, not a credit recommendation.", fontsize=6.5, color="grey")
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(C.FIG / "fig1_leverage_coverage_selic.png")
    plt.close(fig)


def sector_heatmap(p: pd.DataFrame, var: str, fname: str, vmin, vmax, cmap) -> pd.DataFrame:
    t = p.pivot_table(index="sector", columns="fiscal_year", values=var, aggfunc="median")
    n = p.groupby("sector").size()
    t = t.loc[n.sort_values(ascending=False).index]
    fig, ax = plt.subplots(figsize=(10, 5))
    im = ax.imshow(t.values, aspect="auto", cmap=cmap, vmin=vmin, vmax=vmax)
    ax.set_xticks(range(t.shape[1]), t.columns)
    ax.set_yticks(range(t.shape[0]), [f"{s} (n={n[s]})" for s in t.index])
    for i in range(t.shape[0]):
        for j in range(t.shape[1]):
            v = t.values[i, j]
            if np.isfinite(v):
                ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=7)
    ax.grid(False)
    fig.colorbar(im, ax=ax, shrink=0.8)
    ax.set_title(f"Median {LABELS[var]} by sector and fiscal year (n = company-years)")
    fig.tight_layout()
    fig.savefig(C.FIG / fname)
    plt.close(fig)
    return t


def sector_boxplot(p: pd.DataFrame, year: int) -> None:
    d = p[p["fiscal_year"] == year]
    order = d.groupby("sector")["nd_ebitda"].median().sort_values().index
    fig, ax = plt.subplots(1, 2, figsize=(12, 5), sharey=True)
    for a, var, lim in [(ax[0], "nd_ebitda", (-3, 10)), (ax[1], "coverage", (-3, 10))]:
        data = [d.loc[d["sector"] == s, var].dropna().clip(*lim) for s in order]
        a.boxplot(data, vert=False, showfliers=False, widths=0.6)
        a.set_yticks(range(1, len(order) + 1), order)
        a.set_title(f"{LABELS[var]}, FY{year} (clipped to {lim})")
    ax[1].axvline(1.5, color="tab:red", ls="--", lw=1)
    fig.tight_layout()
    fig.savefig(C.FIG / f"fig4_sector_distribution_{year}.png")
    plt.close(fig)


def run(p: pd.DataFrame, flow: pd.DataFrame) -> dict:
    C.FIG.mkdir(parents=True, exist_ok=True)
    C.TAB.mkdir(parents=True, exist_ok=True)
    save_table(flow.set_index("step"), "sample_flow", ".0f")
    d = p[p["fiscal_year"] >= C.PANEL_START]
    med = yearly_medians(d)
    save_table(med, "ratios_by_year_median")
    agg = yearly_aggregates(d)
    save_table(agg, "ratios_by_year_aggregate")
    cost = implied_cost(d).rename("median_finexp_over_avg_debt").to_frame()
    cost["selic_avg_pct"] = med["selic_avg"]
    save_table(cost, "implied_cost_of_debt")
    sec = d[d["fiscal_year"] == C.LAST_YEAR].groupby("sector")
    sec_t = sec[RATIOS].median()
    sec_t.insert(0, "n_firms", sec.size())
    sec_t["share_stressed"] = sec["stressed"].mean()
    save_table(sec_t.sort_values("nd_ebitda"), f"ratios_by_sector_{C.LAST_YEAR}_median")
    key_figure(d, med)
    h1 = sector_heatmap(d, "nd_ebitda", "fig2_sector_nd_ebitda_heatmap.png", 0, 5, "Reds")
    h2 = sector_heatmap(d, "coverage", "fig3_sector_coverage_heatmap.png", 0, 4, "RdYlGn")
    save_table(h1, "sector_year_nd_ebitda_median")
    save_table(h2, "sector_year_coverage_median")
    sector_boxplot(d, C.LAST_YEAR)
    da = d["da_source"].value_counts().rename("company_years").to_frame()
    save_table(da, "da_source_counts", ".0f")
    basis = d["basis"].value_counts().rename("company_years").to_frame()
    save_table(basis, "statement_basis_counts", ".0f")
    return {"median": med, "aggregate": agg, "cost": cost}
