"""Build the GitHub Pages project page (docs/index.html) from this repo's own outputs.

Reads results/tables, results/memos and data/processed/panel.parquet (produced by `python run_all.py`),
embeds the numbers as JSON, inlines site/style.css and writes one self-contained docs/index.html.
No network calls at build time. Standard library + pandas only.

Usage:  python site/build_site.py
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pandas as pd

AUTHOR = "Rômulo Henrique Sabino Pereira"
REPO = "corporate-credit-cvm"
GITHUB = f"https://github.com/romulohsp21/{REPO}"
PAGE_URL = f"https://romulohsp21.github.io/{REPO}/"

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
TAB = ROOT / "results" / "tables"
MEMOS = ROOT / "results" / "memos"
PANEL = ROOT / "data" / "processed" / "panel.parquet"
OUT = ROOT / "docs" / "index.html"

PANEL_START, LAST_YEAR = 2015, 2025
STRESS_THRESHOLD = 1.5

# Constants of the memo projection, copied from src/projection.py (docs/design.md 7.2). tests/test_site.py checks
# that these, plus the assumptions backed out of the projection CSVs below, reproduce those CSVs exactly.
TAX_RATE, CASH_YIELD_SHARE, PAYOUT = 0.34, 0.90, 0.25
STRESS_REV_SHOCK, STRESS_MARGIN_PP, STRESS_SELIC_PP = -0.10, -0.03, 0.03

SECTOR_PT = {
    "Utilities - electric power": "Energia elétrica",
    "Utilities - water & gas": "Saneamento, água e gás",
    "Oil, gas & petrochemicals": "Petróleo, gás e petroquímica",
    "Mining & metals": "Mineração e siderurgia",
    "Pulp & paper": "Papel e celulose",
    "Industrials & machinery": "Indústria e máquinas",
    "Construction & real estate": "Construção e imobiliário",
    "Retail & wholesale": "Comércio (atacado e varejo)",
    "Consumer goods": "Bens de consumo",
    "Food & agribusiness": "Alimentos e agronegócio",
    "Transport & logistics": "Transporte e logística",
    "Telecom, media & tech": "Telecom, mídia e tecnologia",
    "Health & education": "Saúde e educação",
    "Holdings & other": "Holdings e outros",
}

MEMO_FILES = [
    {"key": "memo1_neoenergia_s_a", "short": "Neoenergia", "name": "NEOENERGIA S.A.",
     "desc": "distribuição, transmissão e geração de energia elétrica"},
    {"key": "memo2_vibra_energia_s_a", "short": "Vibra", "name": "VIBRA ENERGIA S/A",
     "desc": "distribuição de combustíveis"},
]
VIEW_PT = {"Comfortable": "Confortável", "Watch": "Atenção", "Weak": "Fraca"}


# ----------------------------------------------------------------------------- formatting (pt-BR)
def br(x: float, d: int = 2) -> str:
    """1234.5 -> '1.234,50' (Brazilian separators)."""
    s = f"{x:,.{d}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def brx(x: float, d: int = 2) -> str:
    return br(x, d) + "x"


def brpct(x: float, d: int = 0) -> str:
    """share (0.44) -> '44%'."""
    return br(100 * x, d) + "%"


def rnd(x, d=4):
    if x is None or (isinstance(x, float) and not math.isfinite(x)) or pd.isna(x):
        return None
    return round(float(x), d)


# ----------------------------------------------------------------------------- results
def read_results() -> dict:
    med = pd.read_csv(TAB / "ratios_by_year_median.csv", index_col="fiscal_year")
    reg = pd.read_csv(TAB / "regression_coefficients_long.csv")
    flow = pd.read_csv(TAB / "sample_flow.csv")
    basis = pd.read_csv(TAB / "statement_basis_counts.csv", index_col=0)["company_years"]
    sel = pd.read_csv(TAB / "memo_selection.csv")
    cov_sec = pd.read_csv(TAB / "sector_year_coverage_median.csv", index_col="sector")
    nd_sec = pd.read_csv(TAB / "sector_year_nd_ebitda_median.csv", index_col="sector")
    return dict(med=med, reg=reg, flow=flow, basis=basis, sel=sel, cov_sec=cov_sec, nd_sec=nd_sec)


def coef(reg: pd.DataFrame, model_prefix: str, term: str) -> dict:
    r = reg[reg["model"].str.startswith(model_prefix) & (reg["term"] == term)].iloc[0]
    return {"coef": float(r["coef"]), "se": float(r["se"]), "p": float(r["p"]), "nobs": int(r["nobs"]),
            "nfirms": int(r["nfirms"])}


def headline(R: dict) -> dict:
    """The KPI numbers, straight from results/tables (formatted pt-BR)."""
    m = R["med"]
    lev = coef(R["reg"], "(1)", "leverage_l1")
    fe = coef(R["reg"], "(R2)", "leverage_l1")
    return {
        "cov_2021": brx(m.loc[2021, "coverage"]), "cov_2025": brx(m.loc[2025, "coverage"]),
        "stress_2021": brpct(m.loc[2021, "share_stressed"]), "stress_2025": brpct(m.loc[2025, "share_stressed"]),
        "nd_2021": brx(m.loc[2021, "nd_ebitda"]), "nd_2025": brx(m.loc[2025, "nd_ebitda"]),
        "selic_2021": brpct(m.loc[2021, "selic_avg"] / 100, 1), "selic_2025": brpct(m.loc[2025, "selic_avg"] / 100, 1),
        "lev_coef": br(lev["coef"], 3), "lev_se": br(lev["se"], 3),
        "fe_coef": br(fe["coef"], 2), "fe_se": br(fe["se"], 2),
        "n_company_years": br(int(R["flow"].iloc[-1]["company_years"]), 0),
    }


def memo_date() -> str:
    """'Written YYYY-MM-DD' line of the memos -> 'DD/MM/YYYY' (date of the results)."""
    txt = (MEMOS / f"{MEMO_FILES[0]['key']}.md").read_text(encoding="utf-8")
    y, mth, d = re.search(r"Written (\d{4})-(\d{2})-(\d{2})", txt).groups()
    return f"{d}/{mth}/{y}"


# ----------------------------------------------------------------------------- memo projection inputs
def backed_out_assumptions(pb: pd.DataFrame, ps: pd.DataFrame) -> dict:
    """Recover the projection assumptions from the base/stress projection CSVs (exact up to float round-off):
    growth = R_t/R_{t-1}-1, margin = EBITDA/R, D&A% = D&A/R, spread = cost_of_debt - Selic, invest% = investing/R.
    These are not stored as numbers in results/, so they are derived here from existing outputs."""
    y = [c for c in pb.columns][1:]
    rev = pb.loc["revenue"]
    growth = [float(rev[y[i]] / rev[pb.columns[i]] - 1) for i in range(3)]
    return {
        "growth": growth,
        "margin": float(pb.loc["ebitda", y[0]] / rev[y[0]]),
        "da": float(pb.loc["da", y[0]] / rev[y[0]]),
        "selic": [float(pb.loc["selic", c]) for c in y],
        "spread": float(pb.loc["cost_of_debt", y[0]] - pb.loc["selic", y[0]]),
        "inv": float(pb.loc["investing", y[0]] / rev[y[0]]),
        "cy": CASH_YIELD_SHARE, "tax": TAX_RATE, "payout": PAYOUT,
        "stress": {"g1": STRESS_REV_SHOCK, "g23": 0.0, "dm": STRESS_MARGIN_PP, "ds": STRESS_SELIC_PP},
        # stress CSV check values (the stress case must equal these shocks applied to the base assumptions)
        "stress_margin_check": float(ps.loc["ebitda", y[0]] / ps.loc["revenue", y[0]]),
    }


def memo_block(spec: dict, p: pd.DataFrame, R: dict) -> dict:
    key = spec["key"]
    pb = pd.read_csv(TAB / f"{key}_projection_base.csv", index_col=0)
    ps = pd.read_csv(TAB / f"{key}_projection_stress.csv", index_col=0)
    pb.columns = pb.columns.astype(int)
    ps.columns = ps.columns.astype(int)
    a = backed_out_assumptions(pb, ps)
    assert abs(a["stress_margin_check"] - (a["margin"] + STRESS_MARGIN_PP)) < 1e-9, key
    y0 = LAST_YEAR
    base0 = {"revenue": pb.loc["revenue", y0], "ebitda": pb.loc["ebitda", y0], "da": pb.loc["da", y0],
             "ebit": pb.loc["ebit", y0], "fin_exp_abs": pb.loc["interest", y0], "net_income": pb.loc["net_income", y0],
             "gross_debt": pb.loc["gross_debt", y0], "cash_total": pb.loc["cash", y0]}
    base0 = {k: float(v) for k, v in base0.items()}
    cnpj = p.loc[(p["name"] == spec["name"]) & (p["fiscal_year"] == LAST_YEAR), "cnpj"].iloc[0]
    h = p[(p["cnpj"] == cnpj) & p["fiscal_year"].between(2021, LAST_YEAR)].set_index("fiscal_year").sort_index()
    assert len(h) == 5, spec["name"]
    assert abs(h.loc[y0, "cash_total"] - base0["cash_total"]) < 1, key
    txt = (MEMOS / f"{key}.md").read_text(encoding="utf-8")
    view_stress = re.search(r"\*\*Credit view \(rule, stress case\)\*\* \| \*\*(\w+)\*\*", txt).group(1)
    view_base = re.search(r"Credit view if the base case were used \| (\w+)", txt).group(1)
    sel = R["sel"]
    sector = sel.loc[sel["company"] == spec["name"], "sector"].iloc[0]
    return {
        "key": key, "short": spec["short"], "name": spec["name"], "desc": spec["desc"],
        "sector": SECTOR_PT[sector],
        "md": f"{GITHUB}/blob/main/results/memos/{key}.md",
        "xlsx": f"{GITHUB}/blob/main/results/memos/{key}.xlsx",
        "view_stress": view_stress, "view_base": view_base,
        "base0": base0, "a": a,
        "st_debt_2025": float(h.loc[y0, "st_debt"]),
        "hist": {"years": [int(v) for v in h.index], "nd": [rnd(v, 6) for v in h["nd_ebitda"]],
                 "cov": [rnd(v, 6) for v in h["coverage"]]},
        "proj_years": [int(c) for c in pb.columns],
    }


# ----------------------------------------------------------------------------- panel (per firm-year)
def firm_year_data(p: pd.DataFrame) -> tuple[list, dict, pd.DataFrame]:
    d = p[p["fiscal_year"].between(PANEL_START, LAST_YEAR)].copy()
    d = d.sort_values(["cnpj", "fiscal_year"])
    last = d.groupby("cnpj").tail(1).set_index("cnpj")
    names = d.groupby("cnpj")["name"].apply(lambda s: sorted(set(s.dropna())))
    order = last.sort_values("name").index
    fid = {c: i for i, c in enumerate(order)}
    firms = [{"n": last.loc[c, "name"], "s": last.loc[c, "sector"],
              "a": " | ".join(x for x in names[c] if x != last.loc[c, "name"])} for c in order]
    sectors = list(SECTOR_PT)
    sid = {s: i for i, s in enumerate(sectors)}
    for f in firms:
        f["s"] = sid[f["s"]]
    nx = ((d["ebitda"] <= 0) & (d["net_debt"] > 0)).astype(int)
    fy = {
        "f": [fid[c] for c in d["cnpj"]], "y": d["fiscal_year"].astype(int).tolist(),
        "c": [rnd(v, 4) for v in d["coverage"]], "n": [rnd(v, 4) for v in d["nd_ebitda"]], "x": nx.tolist(),
    }
    return firms, fy, d


def check_against_results(fy: dict, firms: list, R: dict) -> None:
    """Recompute, from the rounded embedded values, what the page's JS computes and compare it with results/.
    Guards against rounding changing a share or a median."""
    df = pd.DataFrame(fy)
    df["s"] = [firms[i]["s"] for i in df["f"]]
    med = R["med"]
    for y, g in df.groupby("y"):
        c = g["c"].dropna()
        assert abs(c.median() - med.loc[y, "coverage"]) < 1e-3, ("coverage median", y)
        assert abs((c < STRESS_THRESHOLD).mean() - med.loc[y, "share_stressed"]) < 1e-12, ("share stressed", y)
        n = g["n"].dropna()
        assert abs(n.median() - med.loc[y, "nd_ebitda"]) < 1e-3, ("nd median", y)
        gt3 = ((g["n"] > 3) | (g["x"] == 1)).mean()
        assert abs(gt3 - med.loc[y, "share_nd_ebitda_gt3"]) < 1e-12, ("share nd>3", y)
        assert len(g) == med.loc[y, "n_firms"], ("n firms", y)
    sectors = list(SECTOR_PT)
    for (si, y), g in df.groupby(["s", "y"]):
        name = sectors[si]
        want = R["cov_sec"].loc[name, str(y)]
        assert abs(g["c"].dropna().median() - want) < 1e-3, ("sector coverage", name, y)
        want = R["nd_sec"].loc[name, str(y)]
        if pd.notna(want):
            assert abs(g["n"].dropna().median() - want) < 1e-3, ("sector nd", name, y)


# ----------------------------------------------------------------------------- page
def build() -> Path:
    R = read_results()
    if not PANEL.exists():
        raise SystemExit("data/processed/panel.parquet not found: run `python run_all.py` first")
    p = pd.read_parquet(PANEL)
    firms, fy, d = firm_year_data(p)
    check_against_results(fy, firms, R)
    H = headline(R)
    med = R["med"]
    reg = R["reg"]
    memos = [memo_block(m, p, R) for m in MEMO_FILES]

    data = {
        "years": list(range(PANEL_START, LAST_YEAR + 1)),
        "sectors": [SECTOR_PT[s] for s in SECTOR_PT],
        "firms": firms, "fy": fy,
        "selic": [rnd(v, 6) for v in med["selic_avg"]],
        "memos": memos,
    }
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    js = js.replace("</", "<\\/")

    css = (SITE / "style.css").read_text(encoding="utf-8")
    tpl = TEMPLATE
    lev = coef(reg, "(1)", "leverage_l1")
    repl = {
        "CSS": css, "DATA": js, "AUTHOR": AUTHOR, "DATE": memo_date(), "GITHUB": GITHUB,
        "N_CY": H["n_company_years"], "N_FIRMS": br(len(firms), 0),
        "COV21": H["cov_2021"], "COV25": H["cov_2025"], "ST21": H["stress_2021"], "ST25": H["stress_2025"],
        "ND21": H["nd_2021"], "ND25": H["nd_2025"], "SEL21": H["selic_2021"], "SEL25": H["selic_2025"],
        "LEV": H["lev_coef"], "LEVSE": H["lev_se"], "FE": H["fe_coef"], "FESE": H["fe_se"],
        "LEV10": br(lev["coef"] * 10, 1),
        "MAX1517": brpct(med.loc[[2015, 2016], "share_stressed"].min()) + "–" + brpct(med.loc[[2015, 2016], "share_stressed"].max()),
        "IND_PCT": brpct(R["basis"]["ind"] / R["basis"].sum()),
    }
    rm = pd.read_csv(TAB / "regression_main.csv")
    r2 = rm.loc[rm.iloc[:, 0] == "R2 (within / pseudo)"].iloc[0, 1]
    repl["R2"] = br(float(r2), 2)
    for k, v in repl.items():
        tpl = tpl.replace(f"%%{k}%%", str(v))
    left = re.findall(r"%%[A-Z0-9_]+%%", tpl)
    assert not left, left
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(tpl, encoding="utf-8")
    (OUT.parent / ".nojekyll").touch()
    return OUT


# Page skeleton (HTML + JS) with %%PLACEHOLDERS%%; kept as a separate file so it can be edited as HTML.
TEMPLATE = (SITE / "template.html").read_text(encoding="utf-8")

if __name__ == "__main__":
    out = build()
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KB)")
