"""Checks on the processed panel (run `python run_all.py` first; skipped otherwise)."""
import numpy as np
import pandas as pd
import pytest

from src import config as C

PANEL = C.PROCESSED / "panel.parquet"
pytestmark = pytest.mark.skipif(not PANEL.exists(), reason="run run_all.py first")


@pytest.fixture(scope="module")
def p():
    return pd.read_parquet(PANEL)


def test_assets_equal_liabilities_plus_equity(p):
    gap = (p["total_assets"] - p["total_liab_eq"]).abs() / p["total_assets"]
    assert (gap <= C.IDENTITY_TOL).all()


def test_liabilities_components_add_up(p):
    comp = p[["current_liab", "noncurrent_liab", "equity"]].sum(axis=1)
    gap = (p["total_liab_eq"] - comp).abs() / p["total_liab_eq"]
    assert gap.median() < 1e-6
    assert (gap <= 0.01).mean() > 0.97


def test_one_row_per_firm_year_and_no_financials(p):
    assert not p.duplicated(["cnpj", "fiscal_year"]).any()
    assert not p["financial_sector"].any()
    assert p["desc_ebit"].str.startswith("resultado antes do resultado financeiro").all()


def test_units_are_brl_thousands(p):
    # a sanity bound: no non-financial company has assets above BRL 5 trillion (=5e9 thousand)
    assert p["total_assets"].max() < 5e9
    assert p["total_assets"].min() >= C.MIN_ASSETS


def test_lags_come_from_previous_fiscal_year(p):
    q = p.dropna(subset=["leverage_l1"]).sample(200, random_state=0)
    idx = p.set_index(["cnpj", "fiscal_year"])["leverage"]
    for _, r in q.iterrows():
        assert np.isclose(idx[(r["cnpj"], r["fiscal_year"] - 1)], r["leverage_l1"], equal_nan=True)


def test_gross_debt_non_negative_and_consistent(p):
    assert (p["gross_debt"] >= 0).all()
    assert np.allclose(p["net_debt"], p["gross_debt"] - p["cash_total"])
