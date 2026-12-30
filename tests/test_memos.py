"""Checks on the generated memo workbooks (run `python run_all.py` first; skipped otherwise)."""
import pandas as pd
import pytest

from src import config as C
from src.workbook import P_ROW, FormulaEvaluator

BOOKS = sorted(C.MEMOS.glob("memo*.xlsx")) if C.MEMOS.exists() else []
pytestmark = pytest.mark.skipif(len(BOOKS) != 2, reason="run run_all.py first")


@pytest.mark.parametrize("book", BOOKS, ids=lambda p: p.stem)
def test_workbook_formulas_match_python_projection_and_memo_view(book):
    ev = FormulaEvaluator(book)
    stem = book.stem
    for sheet, case in (("Stress", "stress"), ("Base", "base")):
        py = pd.read_csv(C.TAB / f"{stem}_projection_{case}.csv", index_col=0)
        for k in ("net_debt", "interest", "fcf"):
            for col, y in zip("CDE", ("2026", "2027", "2028")):
                assert ev.value(sheet, f"{col}{P_ROW[k]}") == pytest.approx(py.loc[k, y] / 1000, rel=1e-6)
        for col, y in zip("CDE", ("2026", "2027", "2028")):
            assert ev.value(sheet, f"{col}{P_ROW['nd_ebitda']}") == pytest.approx(py.loc["nd_ebitda", y], rel=1e-6)
    view = ev.value("Summary", "B8")
    memo_text = book.with_suffix(".md").read_text(encoding="utf-8")
    assert f"| **Credit view (rule, stress case)** | **{view}** |" in memo_text


def test_projection_formulas_are_live_formulas():
    from openpyxl import load_workbook
    ws = load_workbook(BOOKS[0])["Stress"]
    assert str(ws[f"C{P_ROW['interest']}"].value).startswith("=")
    assert "Assumptions!" in str(ws[f"C{P_ROW['revenue']}"].value)
