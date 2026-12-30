import numpy as np
import pandas as pd
import pytest

from src.projection import derive_assumptions, project
from src.workbook import P_ROW, FormulaEvaluator, build_workbook

YEARS = [2021, 2022, 2023, 2024, 2025]


def _hist():
    h = pd.DataFrame({
        "revenue": [100.0, 110, 120, 126, 135], "ebitda": [20.0, 22, 25, 27, 28], "da": [5.0, 5, 6, 6, 7],
        "fin_exp_abs": [6.0, 7, 9, 9, 11], "gross_debt": [60.0, 65, 70, 72, 80], "icf": [-10.0, -9, -11, -12, -13],
        "ebit": [15.0, 17, 19, 21, 21], "net_income": [5.0, 6, 6, 7, 6], "cash_total": [10.0, 12, 11, 9, 14],
        "st_debt": [8.0, 9, 10, 9, 10],
    }, index=YEARS)
    h.index.name = "fiscal_year"
    return h


SELIC = pd.DataFrame({"fiscal_year": YEARS + [2026], "selic_avg": [4.4, 12.4, 13.2, 10.8, 14.3, 14.2]})
PATH = [14.2, 13.65, 13.65]


def _base_vals(h):
    return h.loc[2025, ["revenue", "ebitda", "da", "ebit", "fin_exp_abs", "net_income", "gross_debt",
                        "cash_total"]].to_dict()


def test_no_future_data_used():
    h = _hist()
    b1, s1 = derive_assumptions(h, 2025, SELIC, PATH)
    future = h.copy()
    future.loc[2026] = [1e9] * future.shape[1]   # absurd post-base-year values must be ignored
    b2, s2 = derive_assumptions(future, 2025, SELIC, PATH)
    assert b1.as_dict() == b2.as_dict() and s1.as_dict() == s2.as_dict()
    p1 = project(_base_vals(h), b1, 2025)
    p2 = project(_base_vals(future), b2, 2025)
    pd.testing.assert_frame_equal(p1, p2)


def test_projection_identities_and_stress_is_worse():
    h = _hist()
    b, s = derive_assumptions(h, 2025, SELIC, PATH)
    pb, ps = project(_base_vals(h), b, 2025), project(_base_vals(h), s, 2025)
    for pr in (pb, ps):
        assert np.allclose(pr.loc["net_debt"], pr.loc["gross_debt"] - pr.loc["cash"])
        assert np.allclose(pr.loc["ebit"], pr.loc["ebitda"] - pr.loc["da"])
        # debt roll-forward: gross debt falls by FCF (cash only grows once debt is fully repaid)
        for y in (2026, 2027, 2028):
            assert pr.loc["gross_debt", y] == pytest.approx(max(0, pr.loc["gross_debt", y - 1] - pr.loc["fcf", y]))
    assert (ps.loc["nd_ebitda", 2026:] > pb.loc["nd_ebitda", 2026:]).all()
    assert (ps.loc["coverage", 2026:] < pb.loc["coverage", 2026:]).all()
    assert s.selic[0] == pytest.approx(b.selic[0] + 0.03)


def test_excel_formulas_reproduce_python_projection(tmp_path):
    h = _hist()
    h["net_debt"] = h["gross_debt"] - h["cash_total"]
    b, s = derive_assumptions(h, 2025, SELIC, PATH)
    path = tmp_path / "model.xlsx"
    build_workbook(path, "TEST CO", h, b, s, {}, 2025)
    ev = FormulaEvaluator(path)
    for sheet, a in (("Base", b), ("Stress", s)):
        py = project(_base_vals(h), a, 2025) / 1000  # workbook is in BRL million (history / 1000)
        for k in ["revenue", "ebitda", "interest", "fcf", "gross_debt", "cash", "net_debt"]:
            for col, y in zip("CDE", (2026, 2027, 2028)):
                assert ev.value(sheet, f"{col}{P_ROW[k]}") == pytest.approx(py.loc[k, y], rel=1e-9, abs=1e-12)
        raw = project(_base_vals(h), a, 2025)  # ratios are scale-free
        for k in ["nd_ebitda", "coverage"]:
            for col, y in zip("CDE", (2026, 2027, 2028)):
                assert ev.value(sheet, f"{col}{P_ROW[k]}") == pytest.approx(raw.loc[k, y], rel=1e-9)
    assert ev.value("Summary", "B8") in {"Comfortable", "Watch", "Weak"}


def test_credit_view_rule_thresholds():
    from src.projection import credit_view
    cols = [2025, 2026, 2027, 2028]

    def frame(nd, cov):
        return pd.DataFrame({c: {"nd_ebitda": n, "coverage": v, "ebitda": 1.0} for c, n, v in zip(cols, nd, cov)})
    assert credit_view(frame([2, 2, 2.5, 3.0], [3, 3, 2.5, 2.0]), 10, 5)[0] == "Comfortable"
    assert credit_view(frame([2, 2, 2.5, 3.0], [3, 3, 2.5, 2.0]), 4, 5)[0] == "Watch"     # liquidity fails
    assert credit_view(frame([2, 4, 4.5, 4.0], [3, 1.5, 1.3, 1.2]), 10, 5)[0] == "Watch"
    assert credit_view(frame([2, 4, 4.6, 4.0], [3, 2, 2, 2]), 10, 5)[0] == "Weak"
    assert credit_view(frame([2, 1, 1, 1], [3, 3, 1.1, 3]), 10, 5)[0] == "Weak"
