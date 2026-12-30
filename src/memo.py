"""Part 3: rule-based selection of two companies, history, projection, memo (markdown) and Excel model."""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import replace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import config as C  # noqa: E402
from .mdtable import to_md  # noqa: E402
from .memo_notes import NOTES, GENERIC  # noqa: E402
from .panel import load_selic  # noqa: E402
from .projection import credit_view, derive_assumptions, project  # noqa: E402
from .workbook import HIST_ITEMS, build_workbook  # noqa: E402

BASE_YEAR = C.LAST_YEAR


# ------------------------------------------------------------------ selection
def eligibility(p: pd.DataFrame) -> pd.DataFrame:
    d = p[p["fiscal_year"].isin(C.MEMO_YEARS) & p["sector"].isin(C.MEMO_SECTORS)]

    def ok(g):
        return (len(g) == len(C.MEMO_YEARS) and (g["basis"] == "con").all() and g["dec_fye"].all()
                and (g["fin_exp_abs"] > 0).all() and g["da"].notna().all())
    complete = d.groupby("cnpj").apply(ok, include_groups=False).rename("complete_5y")
    last = d[d["fiscal_year"] == BASE_YEAR].set_index("cnpj").join(complete)
    last["complete_5y"] = last["complete_5y"].fillna(False).astype(bool)
    last["eligible"] = (last["complete_5y"] & last["active"].fillna(False).astype(bool)
                        & (last["gross_debt"] >= C.MEMO_MIN_DEBT) & (last["ebitda"] > 0))
    return last.sort_values(["sector", "revenue"], ascending=[True, False])


def select_companies(p: pd.DataFrame) -> dict[str, str]:
    el = eligibility(p)
    out = {}
    rows = []
    for s in C.MEMO_SECTORS:
        cand = el[(el["sector"] == s)]
        top = cand[cand["eligible"]]
        if top.empty:
            raise RuntimeError(f"no eligible company in {s}")
        out[s] = top.index[0]
        for cnpj, r in cand.head(8).iterrows():
            rows.append({"sector": s, "company": r["name"], "revenue_fy2025_brl_bn": r["revenue"] / 1e6,
                         "gross_debt_fy2025_brl_bn": r["gross_debt"] / 1e6, "complete_5y_consolidated": r["complete_5y"],
                         "registry_active": bool(r["active"]), "eligible": r["eligible"],
                         "selected": cnpj == out[s]})
    t = pd.DataFrame(rows).set_index("sector")
    t.to_csv(C.TAB / "memo_selection.csv")
    (C.TAB / "memo_selection.md").write_text(
        "Largest companies by FY2025 revenue in each memo sector and the eligibility filters "
        "(docs/design.md 7.1). Credit ratios play no role in the choice.\n\n" + to_md(t), encoding="utf-8")
    return out


# ------------------------------------------------------------------ facts from filings
def _fre_read(z, name):
    raw = z.read(name).decode("latin-1")
    return pd.read_csv(io.StringIO(raw), sep=";", dtype=str, engine="python", on_bad_lines="skip")


def fre_facts(cnpj: str) -> dict:
    path = C.RAW / f"fre_cia_aberta_{C.FRE_YEAR}.zip"
    z = zipfile.ZipFile(path)
    pre = f"fre_cia_aberta_{{}}_{C.FRE_YEAR}.csv"
    out = {}

    def latest(df):
        df = df[df["CNPJ_Companhia"] == cnpj]
        if df.empty:
            return df
        v = pd.to_numeric(df["Versao"], errors="coerce")
        return df[v == v.max()]
    a = latest(_fre_read(z, pre.format("posicao_acionaria")))
    ctrl = a[a["Acionista_Controlador"] == "S"]
    out["controllers"] = [(r["Acionista"], float(r["Percentual_Total_Acoes_Circulacao"] or "nan"))
                          for _, r in ctrl.iterrows() if pd.isna(r.get("Acionista_Relacionado"))]
    e = latest(_fre_read(z, pre.format("empregado_posicao_local")))
    qcols = [c for c in e.columns if c.startswith("Quantidade_")]
    out["employees"] = int(e[qcols].apply(pd.to_numeric, errors="coerce").sum().sum()) if len(e) else None
    s = latest(_fre_read(z, pre.format("participacao_sociedade")))
    s = s.assign(book=pd.to_numeric(s["Valor_Contabil"], errors="coerce"),
                 stake=pd.to_numeric(s["Participacao_Emissor"], errors="coerce"))
    out["n_subsidiaries"] = len(s)
    out["top_subsidiaries"] = s.sort_values("book", ascending=False).head(6)[["Razao_Social", "stake"]].values.tolist()
    v = latest(_fre_read(z, pre.format("outro_valor_mobiliario")))
    if len(v):
        v = v.assign(balance=pd.to_numeric(v["Saldo_Devedor"], errors="coerce") / 1e6,
                     issue=pd.to_datetime(v["Data_Emissao"], errors="coerce"),
                     maturity=pd.to_datetime(v["Data_Vencimento"], errors="coerce"))
        v["remuneration"] = v["Caracteristicas_Valores_Mobiliarios_Divida"].map(_remuneration)
        v["has_covenant_text"] = v["Caracteristicas_Valores_Mobiliarios_Divida"].fillna("").map(
            lambda t: bool(re.search(r"covenant|índice financeiro|indice financeiro|dívida líquida|divida liquida",
                                     t, re.I)))
    out["securities"] = v
    out["fre_version"] = None if v is None or not len(v) else v["Versao"].iloc[0]
    return out


def _remuneration(text) -> str:
    """Indexer mentioned in the FRE free text (keyword search; free text is not standardized)."""
    t = str(text or "")
    cdi = bool(re.search(r"\bCDI\b|Taxa DI|\bDI\s*-\s*Dep|\bDI\"|\bDI over|di[áa]rias dos DI|dos DI\b", t, re.I))
    ipca = bool(re.search(r"IPCA|Pre[çc]os ao Consumidor Amplo", t, re.I))
    if cdi and ipca:
        return "CDI and IPCA (multi-series)"
    return "CDI (floating)" if cdi else "IPCA (inflation-linked)" if ipca else "not identified in text"


def balance_composition(cnpj: str, year: int = BASE_YEAR) -> dict:
    """Selected non-current asset lines (fixed codes) from the consolidated balance sheet."""
    z = zipfile.ZipFile(C.RAW / f"dfp_cia_aberta_{year}.zip")
    df = pd.read_csv(z.open(f"dfp_cia_aberta_BPA_con_{year}.csv"), sep=";", encoding="latin-1", dtype=str)
    df = df[(df["CNPJ_CIA"] == cnpj) & (df["ORDEM_EXERC"].map(C.norm) == "ultimo")]
    scale = np.where(df["ESCALA_MOEDA"].map(C.norm) == "unidade", 1 / 1000, 1.0)
    df = df.assign(value=pd.to_numeric(df["VL_CONTA"]) * scale)
    want = {"1.02.01": "Long-term receivables (incl. concession/contract assets where reported)",
            "1.02.02": "Investments", "1.02.03": "Property, plant and equipment", "1.02.04": "Intangible assets",
            "1.01.03": "Trade receivables (current)", "1.01.04": "Inventories (current)"}
    tot = float(df.loc[df["CD_CONTA"] == "1", "value"].iloc[0])
    return {lab: float(df.loc[df["CD_CONTA"] == c, "value"].sum()) / tot for c, lab in want.items()}


# ------------------------------------------------------------------ memo pieces
def history(p: pd.DataFrame, cnpj: str) -> pd.DataFrame:
    h = p[(p["cnpj"] == cnpj) & p["fiscal_year"].isin(C.MEMO_YEARS)].set_index("fiscal_year").sort_index()
    return h


def selic_path() -> list[float]:
    s = load_selic().set_index("fiscal_year")
    y1 = BASE_YEAR + 1
    if y1 in s.index:
        return [float(s.loc[y1, "selic_avg"]), float(s.loc[y1, "selic_dec"]), float(s.loc[y1, "selic_dec"])]
    last = float(s["selic_dec"].iloc[-1])
    return [last] * 3


def memo_chart(name: str, h: pd.DataFrame, pb: pd.DataFrame, ps: pd.DataFrame, fname: str) -> None:
    yrs = list(h.index)
    py = list(pb.columns)
    fig, ax = plt.subplots(1, 3, figsize=(12, 3.4))
    ax[0].bar(yrs, h["revenue"] / 1e6, color="tab:blue", alpha=0.7, label="Revenue (BRL bn)")
    ax[0].bar(py[1:], pb.loc["revenue"].iloc[1:] / 1e6, color="tab:blue", alpha=0.3, label="Base projection")
    a2 = ax[0].twinx()
    a2.plot(yrs, h["ebitda_margin"] * 100, color="black", marker="o", label="EBITDA margin % (rhs)")
    a2.grid(False)
    ax[0].set_title("Revenue and EBITDA margin")
    h1, l1 = ax[0].get_legend_handles_labels()
    h2, l2 = a2.get_legend_handles_labels()
    ax[0].legend(h1 + h2, l1 + l2, fontsize=6.5, loc="upper left")
    ax[0].set_ylim(0, max(h["revenue"].max(), pb.loc["revenue"].max()) / 1e6 * 1.45)
    a2.set_ylim(0, h["ebitda_margin"].max() * 100 * 1.6)
    for a, k, t, lim in [(ax[1], "nd_ebitda", "Net debt / EBITDA (x)", (3.0, 4.5)),
                         (ax[2], "coverage", "EBIT / financial expenses (x)", (2.0, 1.2))]:
        a.plot(yrs, h[k], color="black", marker="o", label="History (as filed)")
        a.plot(py, pb.loc[k], color="tab:green", marker="s", ls="--", label="Base")
        a.plot(py, ps.loc[k], color="tab:red", marker="^", ls="--", label="Stress")
        for v, c in zip(lim, ["tab:orange", "tab:red"]):
            a.axhline(v, color=c, ls=":", lw=1)
        a.set_title(t)
        a.legend(fontsize=6.5)
    for a in ax:
        a.set_xticks(yrs + py[1:])
        a.tick_params(axis="x", labelsize=7)
    fig.suptitle(f"{name}: history FY2021-FY2025 and projection FY2026-FY2028 (dotted: credit-view thresholds)",
                 fontsize=9)
    fig.tight_layout()
    fig.savefig(C.MEMOS / fname)
    plt.close(fig)


def bn(x, d=1):
    return "" if pd.isna(x) else f"{x / 1e6:,.{d}f}"


def hist_table(h: pd.DataFrame) -> pd.DataFrame:
    rows = {
        "Net revenue (BRL bn)": h["revenue"] / 1e6, "Revenue growth": h["revenue"].pct_change() * 100,
        "EBITDA (BRL bn)": h["ebitda"] / 1e6, "EBITDA margin (%)": h["ebitda_margin"] * 100,
        "EBIT (BRL bn)": h["ebit"] / 1e6, "Gross financial expenses (BRL bn)": h["fin_exp_abs"] / 1e6,
        "Net income (BRL bn)": h["net_income"] / 1e6, "Operating cash flow (BRL bn)": h["ocf"] / 1e6,
        "Investing cash flow (BRL bn)": h["icf"] / 1e6,
        "Gross debt excl. leases (BRL bn)": h["gross_debt"] / 1e6, "Cash + ST investments (BRL bn)": h["cash_total"] / 1e6,
        "Net debt (BRL bn)": h["net_debt"] / 1e6, "Net debt / EBITDA (x)": h["nd_ebitda"],
        "EBIT / fin. expenses (x)": h["coverage"], "EBITDA / fin. expenses (x)": h["ebitda_coverage"],
        "Short-term share of debt (%)": h["st_share"] * 100, "Current ratio (x)": h["current_ratio"],
        "OCF / gross debt (%)": h["ocf_debt"] * 100, "Cash / short-term debt (x)": h["cash_to_st_debt"],
        "Selic, annual average (%)": h["selic_avg"],
    }
    t = pd.DataFrame(rows).T
    t.columns = [f"FY{c}" for c in t.columns]
    t.index.name = "Item"
    return t


def proj_table(pb: pd.DataFrame, ps: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for lab, k, sc in [("Revenue (BRL bn)", "revenue", 1e6), ("EBITDA (BRL bn)", "ebitda", 1e6),
                       ("Interest (BRL bn)", "interest", 1e6), ("FCF after dividends (BRL bn)", "fcf", 1e6),
                       ("Net debt (BRL bn)", "net_debt", 1e6), ("Net debt / EBITDA (x)", "nd_ebitda", 1),
                       ("EBIT / interest (x)", "coverage", 1)]:
        for case, df in [("Base", pb), ("Stress", ps)]:
            r = {"item": f"{lab} - {case}"}
            for c in df.columns:
                v = df.loc[k, c]
                r[f"FY{c}{'A' if c == BASE_YEAR else 'E'}"] = np.nan if (k == "fcf" and c == BASE_YEAR) else v / sc
            rows.append(r)
    return pd.DataFrame(rows).set_index("item")


def assumptions_table(b, s) -> pd.DataFrame:
    pct = lambda x: f"{x * 100:.1f}%"  # noqa: E731
    rows = [("Revenue growth FY2026 / FY2027 / FY2028", " / ".join(pct(g) for g in b.growth),
             " / ".join(pct(g) for g in s.growth)),
            ("EBITDA margin", pct(b.ebitda_margin), pct(s.ebitda_margin)),
            ("D&A / revenue", pct(b.da_pct), pct(s.da_pct)),
            ("Selic FY2026 / FY2027 / FY2028", " / ".join(pct(x) for x in b.selic), " / ".join(pct(x) for x in s.selic)),
            ("Spread over Selic (calibrated FY2023-25)", pct(b.spread), pct(s.spread)),
            ("Interest income on cash", "90% of Selic", "90% of Selic"),
            ("Income tax on positive pre-tax income", pct(b.tax_rate), pct(s.tax_rate)),
            ("Investing outflow / revenue (FY2023-25 avg)", pct(b.invest_pct), pct(s.invest_pct)),
            ("Dividend payout", pct(b.payout), pct(s.payout))]
    return pd.DataFrame(rows, columns=["Driver", "Base", "Stress"]).set_index("Driver")


def sensitivities(base_vals: dict, b, s, margin_last: float) -> pd.DataFrame:
    cases = {
        "Base (rule)": b,
        "Stress (rule)": s,
        "A. Base drivers, EBITDA margin held at FY2025 level": replace(b, ebitda_margin=float(margin_last)),
        "B. Stress, margin cut proportional (-15% of base margin) instead of -3 pp":
            replace(s, ebitda_margin=b.ebitda_margin * 0.85),
        "C. Rates only: base operations, Selic +3 pp": replace(b, selic=list(s.selic)),
        "D. Revenue and margin shock only, base Selic": replace(s, selic=list(b.selic)),
    }
    rows = []
    for k, a in cases.items():
        pr = project(base_vals, a, BASE_YEAR).iloc[:, 1:]
        rows.append({"Case": k, "EBITDA margin": a.ebitda_margin * 100,
                     "Peak ND/EBITDA (x)": pr.loc["nd_ebitda"].max(), "Min EBIT/interest (x)": pr.loc["coverage"].min(),
                     "Net debt FY2028 (BRL bn)": pr.loc["net_debt"].iloc[-1] / 1e6})
    return pd.DataFrame(rows).set_index("Case")


def metrics_for_notes(h, b, crit, crit_base, view, view_base, sens) -> dict:
    """Numbers that the analyst text in memo_notes.py refers to (so the text never goes stale)."""
    y0, y1 = h.index[0], h.index[-1]
    sv = sens.iloc[:, 1:3].values
    return {
        "cov_first": h.loc[y0, "coverage"], "cov_last": h.loc[y1, "coverage"], "nd_first": h.loc[y0, "nd_ebitda"],
        "nd_last": h.loc[y1, "nd_ebitda"], "margin_last": h.loc[y1, "ebitda_margin"] * 100,
        "margin_avg": b.ebitda_margin * 100, "margin_min": h["ebitda_margin"].min() * 100,
        "margin_max": h["ebitda_margin"].max() * 100, "stress_margin": (b.ebitda_margin - 0.03) * 100,
        "stress_margin_cut": 0.03 / b.ebitda_margin * 100,
        "ocf_conv": (h["ocf"] / h["ebitda"]).mean() * 100, "invest_pct": b.invest_pct * 100,
        "debt_growth": (h.loc[y1, "gross_debt"] / h.loc[y0, "gross_debt"] - 1) * 100,
        "nd_change": (h.loc[y1, "net_debt"] - h.loc[y1 - 1, "net_debt"]) / 1e6,
        "icf_last": -h.loc[y1, "icf"] / 1e6, "st_share": h.loc[y1, "st_share"] * 100,
        "cash_st": h.loc[y1, "cash_to_st_debt"], "implied_last": b.notes["implied_cost_by_year"][y1] * 100,
        "selic_last": h.loc[y1, "selic_avg"], "spread": b.spread * 100,
        "peak_nd_s": crit["peak_nd_ebitda"], "min_cov_s": crit["min_coverage"],
        "peak_nd_b": crit_base["peak_nd_ebitda"], "min_cov_b": crit_base["min_coverage"],
        "view": view, "view_base": view_base,
        "sensA_nd": sv[2, 0], "sensA_cov": sv[2, 1], "sensB_nd": sv[3, 0], "sensB_cov": sv[3, 1],
        "sensC_nd": sv[4, 0], "sensC_cov": sv[4, 1], "sensD_nd": sv[5, 0], "sensD_cov": sv[5, 1],
        "rev_growth_2023": h["revenue"].pct_change().get(2023, np.nan) * 100,
        "ebitda_growth_2023": h["ebitda"].pct_change().get(2023, np.nan) * 100,
    }


def _assumption_notes(b) -> dict[str, str]:
    g = ", ".join(f"FY{k}: {v * 100:.1f}%" for k, v in b.notes["growth_by_year"].items())
    ic = ", ".join(f"FY{k}: {v * 100:.1f}%" for k, v in b.notes["implied_cost_by_year"].items())
    return {"growth1": f"Base: median FY2023-25 growth clipped to [0%, 10%] ({g}). Stress: -10% then 0%.",
            "growth2": "Base: same as year 1. Stress: 0%.", "growth3": "Base: same as year 1. Stress: 0%.",
            "ebitda_margin": "Base: FY2023-25 average. Stress: base - 3 pp.",
            "da_pct": "FY2023-25 average of D&A / revenue.",
            "selic1": "Observed 2026 average (BCB SGS 4189). Stress +3 pp.",
            "selic2": "Last observed monthly Selic held flat (assumption, not a forecast). Stress +3 pp.",
            "selic3": "As year 2.",
            "spread": f"FY2023-25 average of fin. expenses / avg gross debt minus Selic ({ic}), clipped to [0, 10pp].",
            "cash_yield_share": "Assumption: cash earns 90% of Selic.",
            "tax_rate": "Brazilian statutory IRPJ + CSLL (34%) on positive pre-tax income (conservative).",
            "invest_pct": "FY2023-25 average of -(investing cash flow) / revenue (capex proxy, incl. acquisitions).",
            "payout": "25% minimum mandatory dividend default under Brazilian corporate law."}


def write_memo(cnpj: str, sector: str, p: pd.DataFrame, idx: int) -> dict:
    h = history(p, cnpj)
    name = h["name"].iloc[-1]
    slug = re.sub(r"[^a-z0-9]+", "_", C.norm(name)).strip("_")
    selic_annual = load_selic()
    path = selic_path()
    b, s = derive_assumptions(h, BASE_YEAR, selic_annual, path)
    base_vals = h.loc[BASE_YEAR, ["revenue", "ebitda", "da", "ebit", "fin_exp_abs", "net_income",
                                  "gross_debt", "cash_total"]].to_dict()
    pb, ps = project(base_vals, b, BASE_YEAR), project(base_vals, s, BASE_YEAR)
    view, crit = credit_view(ps, h.loc[BASE_YEAR, "cash_total"], h.loc[BASE_YEAR, "st_debt"])
    view_base, crit_base = credit_view(pb, h.loc[BASE_YEAR, "cash_total"], h.loc[BASE_YEAR, "st_debt"])
    fre = fre_facts(cnpj)
    comp = balance_composition(cnpj)
    reg = p[p["cnpj"] == cnpj].iloc[-1]
    sens = sensitivities(base_vals, b, s, h.loc[BASE_YEAR, "ebitda_margin"])
    m = metrics_for_notes(h, b, crit, crit_base, view, view_base, sens)
    notes = {k: ([x.format(**m) for x in v] if isinstance(v, list) else v.format(**m))
             for k, v in NOTES.get(cnpj, GENERIC).items()}

    C.MEMOS.mkdir(parents=True, exist_ok=True)
    fig = f"memo{idx}_{slug}.png"
    memo_chart(name, h, pb, ps, fig)
    build_workbook(C.MEMOS / f"memo{idx}_{slug}.xlsx", name, h[[k for k, _, _ in HIST_ITEMS if k in h.columns]],
                   b, s, _assumption_notes(b), BASE_YEAR)
    pb.to_csv(C.TAB / f"memo{idx}_{slug}_projection_base.csv")
    ps.to_csv(C.TAB / f"memo{idx}_{slug}_projection_stress.csv")

    last = h.loc[BASE_YEAR]
    ht = hist_table(h)
    sec = fre["securities"]
    md = []
    md.append(f"# Credit memo {idx}: {name}\n")
    md.append(f"*Sector group: {sector} (CVM registry: {reg['sector_raw']}). Base year FY{BASE_YEAR} "
              f"(consolidated DFP, as filed). Written 2026-12-29.*\n")
    md.append("> **Educational analysis built from public CVM filings. It is not a credit rating, a credit "
              "recommendation or investment advice.** The company was chosen by a mechanical rule "
              "(docs/design.md, 7.1: largest FY2025 revenue among eligible companies in the sector), not for "
              "its credit quality.\n")
    md.append("## 1. Summary\n")
    md.append(f"| | |\n|---|---|\n| **Credit view (rule, stress case)** | **{view}** |\n"
              f"| Credit view if the base case were used | {view_base} |\n"
              f"| FY{BASE_YEAR} revenue / EBITDA | BRL {bn(last['revenue'])} bn / BRL {bn(last['ebitda'])} bn "
              f"({last['ebitda_margin'] * 100:.1f}% margin) |\n"
              f"| FY{BASE_YEAR} gross debt / net debt | BRL {bn(last['gross_debt'])} bn / BRL {bn(last['net_debt'])} bn |\n"
              f"| FY{BASE_YEAR} net debt / EBITDA | {last['nd_ebitda']:.2f}x |\n"
              f"| FY{BASE_YEAR} EBIT / gross financial expenses | {last['coverage']:.2f}x |\n"
              f"| Stress case: peak ND/EBITDA, min coverage (FY2026-28) | {crit['peak_nd_ebitda']:.2f}x, "
              f"{crit['min_coverage']:.2f}x |\n"
              f"| Base case: peak ND/EBITDA, min coverage (FY2026-28) | {crit_base['peak_nd_ebitda']:.2f}x, "
              f"{crit_base['min_coverage']:.2f}x |\n"
              f"| Cash covers short-term debt (FY{BASE_YEAR}) | {'yes' if crit['cash_covers_st_debt'] else 'no'} "
              f"({last['cash_to_st_debt']:.2f}x) |\n")
    md.append(f"\n{notes['summary']}\n")

    md.append("## 2. Business summary (from the filings)\n")
    ctrl = "; ".join(f"{n} ({pct:.1f}%)" for n, pct in fre["controllers"]) or "none declared in the FRE"
    subs = "; ".join(f"{n.strip()} ({st:.0f}%)" for n, st in fre["top_subsidiaries"])
    comp_s = "; ".join(f"{k}: {v * 100:.0f}%" for k, v in comp.items() if v > 0.01)
    md.append(f"- **Control (FRE {C.FRE_YEAR}):** {ctrl}. Registry control type: {reg['CONTROLE_ACIONARIO']}.\n"
              f"- **Scale:** total assets BRL {bn(last['total_assets'])} bn; equity BRL {bn(last['equity'])} bn; "
              f"{fre['employees']:,} employees reported in the FRE (issuer level).\n"
              f"- **Group structure (FRE):** {fre['n_subsidiaries']} investees listed; largest by book value: {subs}.\n"
              f"- **Asset mix, share of total assets (FY{BASE_YEAR}):** {comp_s}.\n")
    md.append(f"\n{notes['business']}\n")

    md.append(f"## 3. Five-year history (FY2021-FY{BASE_YEAR}, as filed)\n")
    md.append(to_md(ht, ".2f"))
    conv = (h["ocf"] / h["ebitda"]).mean()
    md.append(f"\nCash conversion: operating cash flow averaged {conv * 100:.0f}% of EBITDA over FY2021-FY{BASE_YEAR} "
              f"(the projection assumes no working-capital change; see section 5).\n")
    md.append(f"\n![history and projection]({fig})\n")
    md.append(f"\n{notes['history']}\n")

    md.append("## 4. Debt profile\n")
    lt = last["lt_debt"]
    md.append(f"- Gross debt (loans, financing and debentures; leases excluded) BRL {bn(last['gross_debt'])} bn: "
              f"short-term BRL {bn(last['st_debt'])} bn ({last['st_share'] * 100:.0f}%), long-term BRL {bn(lt)} bn.\n"
              f"- Balance-sheet split as filed: loans and financing lines (2.0x.0x.01) "
              f"BRL {bn(np.nansum([last['st_loans'], last['lt_loans']]))} bn, debenture lines (2.0x.0x.02) "
              f"BRL {bn(np.nansum([last['st_debentures'], last['lt_debentures']]))} bn"
              f"{'' if not last['debt_from_parent'] else ' (only totals reported)'}. A zero debenture line does not "
              f"mean there are no debentures: some filers report them inside the loans line (see the FRE table).\n"
              f"- Lease liabilities in the financing lines (2.0x.0x.03): BRL {bn(last['leases'])} bn "
              f"(excluded from gross debt; including them, ND/EBITDA would be {last['nd_ebitda_incl_leases']:.2f}x). "
              f"Leases reported elsewhere in the balance sheet are not captured.\n"
              f"- Liquidity: cash and short-term investments BRL {bn(last['cash_total'])} bn = "
              f"{last['cash_to_st_debt']:.2f}x short-term debt; current ratio {last['current_ratio']:.2f}x.\n"
              f"- Implied cost of debt (gross financial expenses / average gross debt) FY{BASE_YEAR}: "
              f"{b.notes['implied_cost_by_year'][BASE_YEAR] * 100:.1f}% vs average Selic {last['selic_avg']:.1f}%.\n")
    if sec is not None and len(sec):
        v = sec.copy()
        v = v[v["balance"] > 0]
        v["Maturity"] = v["maturity"].dt.strftime("%Y-%m")
        v["Issued"] = v["issue"].dt.strftime("%Y-%m")
        tb = v.sort_values("maturity")[["Valor_Mobiliario", "Identificacao_Valor_Mobiliario", "Issued", "Maturity",
                                        "balance", "remuneration"]]
        tb.columns = ["Type", "Issue", "Issued", "Maturity", "Outstanding (BRL m)", "Indexer (keyword search)"]
        tb["Issue"] = tb["Issue"].str.slice(0, 70)
        buckets = v.groupby(v["maturity"].dt.year.clip(upper=BASE_YEAR + 6))["balance"].sum()
        bl = ", ".join(f"{'≥' if y == BASE_YEAR + 6 else ''}{int(y)}: BRL {x:,.0f} m" for y, x in buckets.items())
        md.append(f"\n**Securities registered in the issuer's FRE {C.FRE_YEAR} (version {fre['fre_version']}).** "
                  f"Covers only securities issued by the listed entity itself or listed in its FRE (subsidiaries' "
                  f"own bank loans are not included); balances as reported in the FRE, which can be updated after "
                  f"year-end. Maturity buckets of the outstanding balance: {bl}.\n\n")
        md.append(to_md(tb.reset_index(drop=True).set_index("Type"), ".0f"))
    md.append(f"\n{notes['debt']}\n")

    md.append("## 5. Projection FY2026-FY2028\n")
    md.append("Mechanical model, identical for both memos (docs/design.md 7.2). Company assumptions use only "
              f"data up to FY{BASE_YEAR}. Excel version with live formulas: "
              f"`memo{idx}_{slug}.xlsx` (edit the yellow cells in *Assumptions*).\n\n")
    md.append(to_md(assumptions_table(b, s)))
    md.append("\n")
    md.append(to_md(proj_table(pb, ps), ".2f"))
    md.append("\nFY2025A column: as filed (interest = gross financial expenses). Projected interest is "
              "opening gross debt x (Selic + spread); the spread is calibrated on gross financial expenses "
              "(which include monetary correction, FX and lease interest), so it is conservative.\n")
    md.append(f"\n{notes['projection']}\n")
    md.append("\n**Exploratory sensitivities** (added after seeing the rule-based cases; they do not change the "
              "credit view, which is the rule's output):\n\n")
    md.append(to_md(sens, ".2f"))

    md.append("## 6. Key risks\n")
    md.append("".join(f"- {r}\n" for r in notes["risks"]))
    md.append("## 7. Mitigants\n")
    md.append("".join(f"- {r}\n" for r in notes["mitigants"]))
    md.append("## 8. Conclusion - credit view\n")
    md.append(f"**{view}** under the pre-specified rule (stress case: peak ND/EBITDA {crit['peak_nd_ebitda']:.2f}x "
              f"vs 3.0x/4.5x thresholds; minimum EBIT/interest {crit['min_coverage']:.2f}x vs 2.0x/1.2x; "
              f"cash {'covers' if crit['cash_covers_st_debt'] else 'does not cover'} short-term debt).\n\n")
    md.append(f"{notes['conclusion']}\n\n**What would change the view.**\n")
    md.append("".join(f"- {r}\n" for r in notes["triggers"]))
    md.append("\n## Data notes\n- All figures are as first filed in the DFP of each year (no restatements). EBITDA = "
              "EBIT + D&A from the value-added statement; EBIT includes equity-method results and other operating "
              "items. Gross financial expenses include monetary correction, FX and lease interest.\n"
              "- Sources: CVM DFP (`dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/`), CVM FRE "
              f"(`.../DOC/FRE/DADOS/fre_cia_aberta_{C.FRE_YEAR}.zip`), CVM registry, BCB SGS 4189; accessed 2026-12-29.\n")
    text = "\n".join(md)
    (C.MEMOS / f"memo{idx}_{slug}.md").write_text(text, encoding="utf-8")
    return {"name": name, "slug": slug, "view": view, "crit": crit, "view_base": view_base, "crit_base": crit_base,
            "base": b, "stress": s, "pb": pb, "ps": ps, "hist": h}


def run(p: pd.DataFrame) -> list[dict]:
    C.MEMOS.mkdir(parents=True, exist_ok=True)
    sel = select_companies(p)
    out = []
    for i, (sector, cnpj) in enumerate(sel.items(), 1):
        out.append(write_memo(cnpj, sector, p, i))
    return out
