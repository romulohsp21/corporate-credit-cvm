"""Checks on the project page (site/build_site.py -> docs/index.html).

The build needs data/processed/panel.parquet (run `python run_all.py` first); those tests are skipped otherwise.
The checks on the committed docs/index.html run always.
"""
import importlib.util
import json
import re
import shutil
import subprocess

import pandas as pd
import pytest

from src import config as C
from src.projection import Assumptions, project

ROOT = C.ROOT
PAGE = ROOT / "docs" / "index.html"
PANEL = C.PROCESSED / "panel.parquet"
needs_panel = pytest.mark.skipif(not PANEL.exists(), reason="run run_all.py first")


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "site" / "build_site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _br(x, d):
    s = f"{x:,.{d}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _html():
    return PAGE.read_text(encoding="utf-8")


def _data(html):
    m = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    return json.loads(m.group(1))


@needs_panel
def test_build_runs_and_writes_page():
    out = _load_builder().build()
    assert out == PAGE and PAGE.exists() and PAGE.stat().st_size > 50_000
    assert (ROOT / "docs" / ".nojekyll").exists()


def test_page_is_self_contained_with_shared_css():
    html = _html()
    css = (ROOT / "site" / "style.css").read_text(encoding="utf-8")
    assert css.strip() in html
    assert "%%" not in html.split('<script type="application/json"')[0]


def test_embedded_json_parses():
    d = _data(_html())
    assert d["years"] == list(range(2015, 2026))
    n = len(d["fy"]["y"])
    assert all(len(v) == n for v in d["fy"].values())
    assert len(d["memos"]) == 2


def test_headline_numbers_equal_results():
    html = _html()
    med = pd.read_csv(C.TAB / "ratios_by_year_median.csv", index_col="fiscal_year")
    reg = pd.read_csv(C.TAB / "regression_coefficients_long.csv")
    lev = reg[reg["model"].str.startswith("(1)") & (reg["term"] == "leverage_l1")].iloc[0]
    fe = reg[reg["model"].str.startswith("(R2)") & (reg["term"] == "leverage_l1")].iloc[0]
    x = lambda v: _br(v, 2) + "x"  # noqa: E731
    pc = lambda v: _br(100 * v, 0) + "%"  # noqa: E731
    kpi = dict(re.findall(r'data-kpi="(\w+)">([^<]*)<', html))
    assert kpi["cov"] == f"{x(med.loc[2021, 'coverage'])} → {x(med.loc[2025, 'coverage'])}" == "1,80x → 1,18x"
    assert kpi["stress"] == f"{pc(med.loc[2021, 'share_stressed'])} → {pc(med.loc[2025, 'share_stressed'])}" == "44% → 60%"
    assert kpi["nd"] == f"{x(med.loc[2021, 'nd_ebitda'])} → {x(med.loc[2025, 'nd_ebitda'])}" == "1,57x → 2,11x"
    assert len(kpi) <= 3
    assert f"{_br(lev['coef'], 3)} (EP {_br(lev['se'], 3)}" in html and f"{_br(fe['coef'], 2)}, EP {_br(fe['se'], 2)}" in html
    flow = pd.read_csv(C.TAB / "sample_flow.csv")
    assert f"{_br(int(flow.iloc[-1]['company_years']), 0)} empresas-ano" in html  # 5.520
    # the embedded per-firm-year data reproduce the shares at the 1.5x threshold
    fy = pd.DataFrame(_data(html)["fy"])
    for y in (2021, 2025):
        c = fy.loc[fy["y"] == y, "c"].dropna()
        assert abs((c < 1.5).mean() - med.loc[y, "share_stressed"]) < 1e-12
        assert abs(c.median() - med.loc[y, "coverage"]) < 1e-3
    assert fy["f"].nunique() == 747 and len(fy) == int(flow.iloc[-1]["company_years"])


def _memo_assumptions(m, case):
    a = m["a"]
    sc = {"base": {"g1": a["growth"][0], "g23": a["growth"][1], "dm": 0.0, "ds": 0.0}, "stress": a["stress"]}[case]
    return Assumptions(growth=[sc["g1"], sc["g23"], sc["g23"]], ebitda_margin=a["margin"] + sc["dm"], da_pct=a["da"],
                       selic=[s + sc["ds"] for s in a["selic"]], spread=a["spread"], invest_pct=a["inv"],
                       cash_yield_share=a["cy"], tax_rate=a["tax"], payout=a["payout"])


@pytest.mark.parametrize("case", ["base", "stress"])
def test_memo_inputs_reproduce_projection_csv(case):
    """The assumptions embedded in the page, run through src/projection.py, give the CSVs in results/."""
    for m in _data(_html())["memos"]:
        want = pd.read_csv(C.TAB / f"{m['key']}_projection_{case}.csv", index_col=0)
        got = project(m["base0"], _memo_assumptions(m, case), 2025)
        for row in ["revenue", "ebitda", "interest", "fcf", "gross_debt", "net_debt", "nd_ebitda", "coverage"]:
            w, g = want.loc[row].astype(float).values, got.loc[row].astype(float).values
            ok = pd.isna(w)
            assert (abs(g[~ok] - w[~ok]) <= 1e-9 * (1 + abs(w[~ok]))).all(), (m["key"], case, row)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_js_projection_matches_csv(tmp_path):
    """Run the page's own JS projection (between /*PROJ_START*/ and /*PROJ_END*/) with node."""
    html = _html()
    js = html.split("/*PROJ_START*/")[1].split("/*PROJ_END*/")[0]
    data = _data(html)
    script = tmp_path / "proj.js"
    script.write_text(js + """
const D = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const out = D.memos.map(M => { const p = presets(M); const r = {};
  for (const k of Object.keys(p)) { const x = project(M.base0, assumptions(M.a, p[k]));
    r[k] = {rows: x, view: creditView(x, M.base0.cash_total, M.st_debt_2025)}; }
  return r; });
console.log(JSON.stringify(out));
""", encoding="utf-8")
    dj = tmp_path / "d.json"
    dj.write_text(json.dumps(data), encoding="utf-8")
    res = json.loads(subprocess.run(["node", str(script), str(dj)], capture_output=True, text=True, check=True).stdout)
    for m, r in zip(data["memos"], res):
        for case in ("base", "stress"):
            want = pd.read_csv(C.TAB / f"{m['key']}_projection_{case}.csv", index_col=0)
            for row in ["revenue", "ebitda", "interest", "net_debt", "nd_ebitda", "coverage"]:
                for i, col in enumerate(want.columns):
                    assert abs(r[case]["rows"][i][row] - want.loc[row, col]) <= 1e-9 * (1 + abs(want.loc[row, col]))
        assert r["stress"]["view"]["view"] == m["view_stress"] and r["base"]["view"]["view"] == m["view_base"]


def test_page_is_slim():
    """Study-friendly page: at most 3 KPIs, 3 panels and 4 display equations, a replication section, <= 5 limitations."""
    html = _html()
    body = html.split("<body>")[1].split('<script type="application/json"')[0]
    assert body.count('class="kpi"') <= 3
    assert body.count('<div class="panel">') <= 3
    assert body.count("$$") // 2 <= 4
    assert 'id="replicar"' in body and body.index('id="replicar"') > body.index('id="metodologia"')
    lim = body.split('id="limitacoes"')[1].split("<h2")[0]
    assert lim.count("<li>") <= 5 and "#limitations" in lim
    refs = body.split('id="referencias"')[1].split("</ul>")[0]
    assert 3 <= refs.count("<li>") <= 5
    assert "licença MIT" in body
