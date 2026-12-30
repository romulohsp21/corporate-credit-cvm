"""Part 2: what is associated with entering interest-coverage stress? (docs/design.md, section 6)."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import statsmodels.api as sm  # noqa: E402
from linearmodels.panel import PanelOLS  # noqa: E402

from . import config as C  # noqa: E402
from .mdtable import to_md  # noqa: E402

MAIN_X = ["leverage_l1", "st_share_l1", "log_assets_l1", "ebitda_margin_l1", "log_coverage_l1"]
NAMES = {"leverage_l1": "Gross debt / assets (t-1)", "st_share_l1": "Short-term share of debt (t-1)",
         "log_assets_l1": "log total assets (t-1)", "ebitda_margin_l1": "EBITDA margin (t-1)",
         "log_coverage_l1": "log interest coverage (t-1)", "lev_x_dselic": "Leverage (t-1) x change in Selic (t)",
         "nd_ebitda_l1": "Net debt / EBITDA (t-1)", "leverage_incl_leases_l1": "Debt incl. leases / assets (t-1)"}


def winsorize(s: pd.Series, lo=0.01, hi=0.99) -> pd.Series:
    a, b = s.quantile([lo, hi])
    return s.clip(a, b)


def estimation_sample(p: pd.DataFrame) -> pd.DataFrame:
    """Firm-years t with data in t-1 and t, coverage defined in both years, not stressed in t-1,
    gross debt / assets >= 5% in t-1."""
    d = p[(p["fiscal_year"] >= C.PANEL_START) & (p["fiscal_year"] <= C.LAST_YEAR)].copy()
    d = d[d["coverage"].notna() & d["coverage_l1"].notna()]
    d = d[d["coverage_l1"] >= C.STRESS_THRESHOLD]
    d = d[d["leverage_l1"] >= C.MIN_LEVERAGE_REG]
    d["log_coverage_l1"] = np.log(d["coverage_l1"])
    d = d.dropna(subset=MAIN_X + ["stressed"])
    for v in MAIN_X + ["nd_ebitda_l1", "leverage_incl_leases_l1"]:
        d[v] = winsorize(d[v])
    d["lev_x_dselic"] = d["leverage_l1"] * d["d_selic"]
    d["d_coverage"] = d["coverage"].clip(-5, 20) - d["coverage_l1"].clip(-5, 20)
    return d


def _panel_ols(d: pd.DataFrame, y: str, xs: list[str], entity=False) -> dict:
    dd = d.set_index(["cnpj", "fiscal_year"])
    mod = PanelOLS(dd[y], dd[xs], time_effects=True, entity_effects=entity)
    r = mod.fit(cov_type="clustered", cluster_entity=True)
    return {"params": r.params, "se": r.std_errors, "p": r.pvalues, "nobs": int(r.nobs),
            "nfirms": int(dd.index.get_level_values(0).nunique()), "ymean": float(dd[y].mean()),
            "r2": float(r.rsquared_within if entity else r.rsquared)}


def _logit(d: pd.DataFrame, y: str, xs: list[str]) -> dict:
    X = pd.get_dummies(d["fiscal_year"], prefix="yr", drop_first=True, dtype=float)
    X = pd.concat([d[xs], X], axis=1)
    X = sm.add_constant(X)
    groups = pd.factorize(d["cnpj"])[0]
    r = sm.Logit(d[y], X).fit(disp=0, cov_type="cluster", cov_kwds={"groups": groups})
    # average marginal effects, comparable to LPM coefficients
    me = r.get_margeff(at="overall")
    idx = [X.columns.get_loc(x) - 1 for x in xs]  # margeff excludes the constant
    return {"params": pd.Series(me.margeff[idx], index=xs), "se": pd.Series(me.margeff_se[idx], index=xs),
            "p": pd.Series(me.pvalues[idx], index=xs), "nobs": int(r.nobs),
            "nfirms": int(d["cnpj"].nunique()), "ymean": float(d[y].mean()), "r2": float(r.prsquared)}


def _stars(p):
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.1 else ""


def results_table(models: dict[str, dict]) -> pd.DataFrame:
    rows = []
    allx = []
    for m in models.values():
        allx += [x for x in m["params"].index if x not in allx]
    for x in allx:
        r1, r2 = {"term": NAMES.get(x, x)}, {"term": ""}
        for k, m in models.items():
            if x in m["params"].index:
                r1[k] = f"{m['params'][x]:.3f}{_stars(m['p'][x])}"
                r2[k] = f"({m['se'][x]:.3f})"
            else:
                r1[k] = r2[k] = ""
        rows += [r1, r2]
    for lab, key, f in [("Observations", "nobs", "{:,}"), ("Firms", "nfirms", "{:,}"),
                        ("Mean of outcome", "ymean", "{:.3f}"), ("R2 (within / pseudo)", "r2", "{:.3f}")]:
        rows.append({"term": lab, **{k: f.format(m[key]) for k, m in models.items()}})
    return pd.DataFrame(rows).set_index("term")


def coef_long(models: dict[str, dict]) -> pd.DataFrame:
    out = []
    for k, m in models.items():
        for x in m["params"].index:
            out.append({"model": k, "term": x, "coef": m["params"][x], "se": m["se"][x], "p": m["p"][x],
                        "nobs": m["nobs"], "nfirms": m["nfirms"]})
    return pd.DataFrame(out)


def binned_figure(d: pd.DataFrame) -> None:
    d = d.copy()
    d["lev_q"] = pd.qcut(d["leverage_l1"], 5, labels=False) + 1
    d["st_q"] = pd.qcut(d["st_share_l1"].rank(method="first"), 5, labels=False) + 1
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True)
    for a, q, lab in [(ax[0], "lev_q", "Quintile of gross debt / assets (t-1)"),
                      (ax[1], "st_q", "Quintile of short-term share of debt (t-1)")]:
        g = d.groupby(q)["stressed"].agg(["mean", "count"])
        se = np.sqrt(g["mean"] * (1 - g["mean"]) / g["count"])
        a.bar(g.index, g["mean"] * 100, yerr=se * 196, color="tab:orange", alpha=0.8, capsize=3)
        a.set_xlabel(lab)
    ax[0].set_ylabel("% entering stress in t (EBIT/fin. exp. < 1.5x)")
    fig.suptitle("Raw stress-entry rates, firms not stressed in t-1 (bars: 95% CI)", fontsize=9)
    fig.tight_layout()
    fig.savefig(C.FIG / "fig5_stress_entry_by_quintile.png")
    plt.close(fig)


def run(p: pd.DataFrame) -> dict:
    d = estimation_sample(p)
    main = {
        "(1) LPM, year FE [MAIN]": _panel_ols(d, "stressed", MAIN_X),
        "(2) + leverage x dSelic [H2]": _panel_ols(d, "stressed", MAIN_X + ["lev_x_dselic"]),
    }
    t = results_table(main)
    t.to_csv(C.TAB / "regression_main.csv")
    note = ("\nLinear probability model; outcome = 1 if EBIT / financial expenses < 1.5x in t. Sample: firm-years "
            "FY2015-FY2025 not stressed in t-1 with gross debt >= 5% of assets in t-1. Year fixed effects; "
            "standard errors clustered by firm in parentheses. *** p<0.01, ** p<0.05, * p<0.1. "
            "Descriptive associations, not causal effects.\n")
    (C.TAB / "regression_main.md").write_text(to_md(t) + note, encoding="utf-8")

    rob = {"(R1) Logit AME": _logit(d, "stressed", MAIN_X),
           "(R2) LPM firm+year FE": _panel_ols(d, "stressed", MAIN_X, entity=True),
           "(R3) Delta coverage (OLS)": _panel_ols(d, "d_coverage", MAIN_X)}
    d4 = d.dropna(subset=["nd_ebitda_l1"])
    x4 = ["nd_ebitda_l1"] + MAIN_X[1:]
    rob["(R4) ND/EBITDA instead of leverage"] = _panel_ols(d4, "stressed", x4)
    d5 = d[(d["basis"] == "con") & (d["basis_l1"] == "con")]
    rob["(R5) Consolidated only"] = _panel_ols(d5, "stressed", MAIN_X)
    x6 = ["leverage_incl_leases_l1"] + MAIN_X[1:]
    rob["(R6) Debt incl. leases"] = _panel_ols(d, "stressed", x6)
    tr = results_table(rob)
    tr.to_csv(C.TAB / "regression_robustness.csv")
    note_r = ("\nRobustness checks (added for transparency; the main specification is model (1) in "
              "regression_main.md). R1 reports average marginal effects of a logit with year dummies; "
              "R3's outcome is the change in coverage with coverage clipped to [-5, 20]. All: SE clustered "
              "by firm. *** p<0.01, ** p<0.05, * p<0.1.\n")
    (C.TAB / "regression_robustness.md").write_text(to_md(tr) + note_r, encoding="utf-8")
    coef_long({**main, **rob}).to_csv(C.TAB / "regression_coefficients_long.csv", index=False)
    desc = d[MAIN_X + ["stressed", "d_selic"]].describe().T
    desc.to_csv(C.TAB / "regression_sample_summary.csv")
    (C.TAB / "regression_sample_summary.md").write_text(to_md(desc, ".3f"), encoding="utf-8")
    binned_figure(d)
    return {"main": main, "robust": rob, "sample": d}
