import numpy as np
import pandas as pd
import pytest

from src.extract import clean_rows
from src.ratios import add_ratios


def _row(**kw):
    base = dict(total_assets=1000.0, current_assets=400.0, cash=50.0, st_investments=30.0, total_liab_eq=1000.0,
                current_liab=200.0, st_debt_parent=100.0, st_loans=60.0, st_debentures=30.0, st_leases=10.0,
                noncurrent_liab=300.0, lt_debt_parent=250.0, lt_loans=150.0, lt_debentures=50.0, lt_leases=50.0,
                equity=500.0, revenue=800.0, gross_profit=300.0, ebit=120.0, fin_result=-40.0, fin_income=20.0,
                fin_expenses=-60.0, pretax_income=80.0, net_income=55.0, ocf=110.0, icf=-70.0, fcf_fin=-20.0,
                da_dva=30.0, da_cfs=30.0, fin_exp_children_neg=np.nan, fin_exp_children_sum=np.nan)
    base.update(kw)
    return base


def test_debt_cash_and_core_ratios():
    r = add_ratios(pd.DataFrame([_row()])).iloc[0]
    assert r["st_debt"] == 90 and r["lt_debt"] == 200      # leases excluded
    assert r["gross_debt"] == 290 and r["leases"] == 60
    assert r["net_debt"] == 290 - 80
    assert r["ebitda"] == 150                               # EBIT + D&A
    assert r["nd_ebitda"] == pytest.approx(210 / 150)
    assert r["coverage"] == pytest.approx(120 / 60)          # EBIT / |fin. expenses|
    assert r["current_ratio"] == pytest.approx(2.0)
    assert r["st_share"] == pytest.approx(90 / 290)
    assert r["ocf_debt"] == pytest.approx(110 / 290)
    assert r["stressed"] == 0.0


def test_parent_used_when_subaccounts_do_not_reconcile():
    # filer reports totals only; sub-accounts are zero (seen in real CVM data)
    r = add_ratios(pd.DataFrame([_row(st_loans=0.0, st_debentures=0.0, st_leases=0.0)])).iloc[0]
    assert r["st_debt"] == 100 and bool(r["debt_from_parent"])


def test_fin_expenses_ignore_gains_netted_inside_the_line():
    # 3.06.02 = -10 made of -70 interest and +60 FX gain -> gross expense 70
    r = add_ratios(pd.DataFrame([_row(fin_expenses=-10.0, fin_exp_children_neg=-70.0,
                                      fin_exp_children_sum=-10.0)])).iloc[0]
    assert r["fin_exp_abs"] == 70 and r["coverage"] == pytest.approx(120 / 70)


def test_undefined_ratios():
    r = add_ratios(pd.DataFrame([_row(fin_expenses=0.0, ebit=-50.0, da_dva=20.0, da_cfs=20.0)])).iloc[0]
    assert np.isnan(r["coverage"]) and np.isnan(r["stressed"])   # no gross fin. expenses -> undefined
    assert np.isnan(r["nd_ebitda"])                              # EBITDA <= 0 -> undefined, not negative


def test_clean_rows_keeps_last_year_latest_version_and_scales_units():
    df = pd.DataFrame({
        "CNPJ_CIA": ["A"] * 4 + ["B"] * 2, "DT_REFER": ["2025-12-31"] * 6, "VERSAO": ["1", "2", "2", "2", "1", "1"],
        "DENOM_CIA": ["a"] * 4 + ["b"] * 2, "CD_CVM": ["1"] * 6,
        "ESCALA_MOEDA": ["MIL", "MIL", "MIL", "MIL", "UNIDADE", "UNIDADE"],
        "ORDEM_EXERC": ["ÚLTIMO", "ÚLTIMO", "PENÚLTIMO", "ÚLTIMO", "ÚLTIMO", "PENÚLTIMO"],
        "DT_FIM_EXERC": ["2025-12-31"] * 6, "CD_CONTA": ["1", "1", "1", "3.01", "1", "1"],
        "DS_CONTA": ["Ativo Total"] * 3 + ["Receita"] + ["Ativo Total"] * 2,
        "VL_CONTA": ["10", "20", "99", "5", "7000", "1"]})
    out = clean_rows(df).set_index(["CNPJ_CIA", "CD_CONTA"])["value"]
    assert out[("A", "1")] == 20          # version 2 wins, PENÚLTIMO dropped
    assert out[("A", "3.01")] == 5
    assert out[("B", "1")] == 7.0         # UNIDADE -> BRL thousands
    assert len(out) == 3
