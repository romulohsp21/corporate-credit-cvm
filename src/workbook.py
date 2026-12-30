"""Excel export of a memo model with live formulas, plus a tiny formula evaluator used in tests
to check that the Excel formulas reproduce the Python projection."""
from __future__ import annotations

import re

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from .projection import Assumptions

HIST_ITEMS = [  # (key, label, kind) kind: amount (BRL million) or ratio
    ("revenue", "Net revenue", "amount"), ("ebitda", "EBITDA (EBIT + D&A)", "amount"),
    ("da", "D&A", "amount"), ("ebit", "EBIT", "amount"), ("fin_exp_abs", "Gross financial expenses", "amount"),
    ("net_income", "Net income", "amount"), ("ocf", "Operating cash flow", "amount"),
    ("icf", "Investing cash flow", "amount"), ("gross_debt", "Gross debt (excl. leases)", "amount"),
    ("st_debt", "  of which short-term", "amount"), ("leases", "Lease liabilities (reported lines)", "amount"),
    ("cash_total", "Cash + ST investments", "amount"), ("net_debt", "Net debt", "amount"),
    ("equity", "Equity", "amount"), ("total_assets", "Total assets", "amount"),
    ("ebitda_margin", "EBITDA margin", "ratio"), ("nd_ebitda", "Net debt / EBITDA (x)", "ratio"),
    ("coverage", "EBIT / fin. expenses (x)", "ratio"), ("st_share", "Short-term share of debt", "ratio"),
    ("current_ratio", "Current ratio (x)", "ratio"), ("ocf_debt", "OCF / gross debt", "ratio"),
    ("selic_avg", "Selic, annual average (%)", "ratio"),
]
H_ROW = {k: 4 + i for i, (k, _, _) in enumerate(HIST_ITEMS)}

A_ROWS = [("growth1", "Revenue growth, year 1"), ("growth2", "Revenue growth, year 2"),
          ("growth3", "Revenue growth, year 3"), ("ebitda_margin", "EBITDA margin"),
          ("da_pct", "D&A / revenue"), ("selic1", "Selic, year 1"), ("selic2", "Selic, year 2"),
          ("selic3", "Selic, year 3"), ("spread", "Credit spread over Selic (cost of debt)"),
          ("cash_yield_share", "Interest income on cash, share of Selic"), ("tax_rate", "Income tax rate"),
          ("invest_pct", "Investing outflow / revenue"), ("payout", "Dividend payout (of positive net income)")]
A_ROW = {k: 4 + i for i, (k, _) in enumerate(A_ROWS)}

P_ROWS = [("revenue", "Net revenue"), ("ebitda", "EBITDA"), ("da", "D&A"), ("ebit", "EBIT"),
          ("selic", "Selic"), ("cost_of_debt", "Cost of debt"), ("interest", "Interest / fin. expenses"),
          ("interest_income", "Interest income on cash"), ("pretax", "Pre-tax income"), ("tax", "Income tax"),
          ("net_income", "Net income"), ("investing", "Investing outflow"), ("dividends", "Dividends"),
          ("fcf", "Free cash flow after dividends"), ("gross_debt", "Gross debt"), ("cash", "Cash"),
          ("net_debt", "Net debt"), ("nd_ebitda", "Net debt / EBITDA (x)"), ("coverage", "EBIT / interest (x)")]
P_ROW = {k: 4 + i for i, (k, _) in enumerate(P_ROWS)}

BOLD = Font(bold=True)
INPUT = PatternFill("solid", fgColor="FFF2CC")
HEAD = PatternFill("solid", fgColor="DDEBF7")


def _a(key: str, col: str) -> str:
    return f"Assumptions!${col}${A_ROW[key]}"


def projection_formulas(col_a: str, hist_col: str) -> dict[str, str | float | None]:
    """Formulas of a projection sheet (cell -> formula). col_a = assumptions column (B base, C stress)."""
    f: dict[str, str | float | None] = {}
    R = P_ROW
    for k in ["revenue", "ebitda", "da", "ebit", "net_income", "gross_debt"]:
        f[f"B{R[k]}"] = f"=History!{hist_col}{H_ROW[k]}"
    f[f"B{R['interest']}"] = f"=History!{hist_col}{H_ROW['fin_exp_abs']}"
    f[f"B{R['cash']}"] = f"=History!{hist_col}{H_ROW['cash_total']}"
    f[f"B{R['net_debt']}"] = f"=B{R['gross_debt']}-B{R['cash']}"
    f[f"B{R['nd_ebitda']}"] = f"=B{R['net_debt']}/B{R['ebitda']}"
    f[f"B{R['coverage']}"] = f"=B{R['ebit']}/B{R['interest']}"
    for i, c in enumerate(["C", "D", "E"]):
        p = chr(ord(c) - 1)
        n = i + 1
        f[f"{c}{R['revenue']}"] = f"={p}{R['revenue']}*(1+{_a(f'growth{n}', col_a)})"
        f[f"{c}{R['ebitda']}"] = f"={c}{R['revenue']}*{_a('ebitda_margin', col_a)}"
        f[f"{c}{R['da']}"] = f"={c}{R['revenue']}*{_a('da_pct', col_a)}"
        f[f"{c}{R['ebit']}"] = f"={c}{R['ebitda']}-{c}{R['da']}"
        f[f"{c}{R['selic']}"] = f"={_a(f'selic{n}', col_a)}"
        f[f"{c}{R['cost_of_debt']}"] = f"={c}{R['selic']}+{_a('spread', col_a)}"
        f[f"{c}{R['interest']}"] = f"={p}{R['gross_debt']}*{c}{R['cost_of_debt']}"
        f[f"{c}{R['interest_income']}"] = f"={p}{R['cash']}*{c}{R['selic']}*{_a('cash_yield_share', col_a)}"
        f[f"{c}{R['pretax']}"] = f"={c}{R['ebit']}-{c}{R['interest']}+{c}{R['interest_income']}"
        f[f"{c}{R['tax']}"] = f"=MAX(0,{c}{R['pretax']})*{_a('tax_rate', col_a)}"
        f[f"{c}{R['net_income']}"] = f"={c}{R['pretax']}-{c}{R['tax']}"
        f[f"{c}{R['investing']}"] = f"={c}{R['revenue']}*{_a('invest_pct', col_a)}"
        f[f"{c}{R['dividends']}"] = f"=MAX(0,{c}{R['net_income']})*{_a('payout', col_a)}"
        f[f"{c}{R['fcf']}"] = (f"={c}{R['ebitda']}-{c}{R['tax']}-{c}{R['interest']}+{c}{R['interest_income']}"
                               f"-{c}{R['investing']}-{c}{R['dividends']}")
        f[f"{c}{R['gross_debt']}"] = f"=MAX(0,{p}{R['gross_debt']}-{c}{R['fcf']})"
        f[f"{c}{R['cash']}"] = f"={p}{R['cash']}+MAX(0,{c}{R['fcf']}-{p}{R['gross_debt']})"
        f[f"{c}{R['net_debt']}"] = f"={c}{R['gross_debt']}-{c}{R['cash']}"
        f[f"{c}{R['nd_ebitda']}"] = f"={c}{R['net_debt']}/{c}{R['ebitda']}"
        f[f"{c}{R['coverage']}"] = f"={c}{R['ebit']}/{c}{R['interest']}"
    return f


def _assump_values(a: Assumptions) -> dict[str, float]:
    return {"growth1": a.growth[0], "growth2": a.growth[1], "growth3": a.growth[2],
            "ebitda_margin": a.ebitda_margin, "da_pct": a.da_pct, "selic1": a.selic[0], "selic2": a.selic[1],
            "selic3": a.selic[2], "spread": a.spread, "cash_yield_share": a.cash_yield_share,
            "tax_rate": a.tax_rate, "invest_pct": a.invest_pct, "payout": a.payout}


def build_workbook(path, company: str, hist: pd.DataFrame, base: Assumptions, stress: Assumptions,
                   notes: dict[str, str], base_year: int) -> None:
    """hist: index = fiscal years, columns include HIST_ITEMS keys; amounts in BRL thousands."""
    wb = Workbook()
    ws = wb.active
    ws.title = "README"
    lines = [f"{company} - credit model (educational; not a credit or investment recommendation)",
             "Source: CVM DFP filings (consolidated), BCB SGS 4189 (Selic). Amounts in BRL million.",
             "Sheets: History (as filed), Assumptions (yellow cells are inputs - edit them),",
             "Base and Stress (projection formulas linked to Assumptions), Summary (credit-view rule).",
             "Model: revenue x margin -> EBITDA; interest = opening gross debt x (Selic + spread);",
             "free cash flow after tax, interest, investing and dividends repays (or adds to) gross debt;",
             "cash is held at the base-year level unless debt is fully repaid. No working-capital change."]
    for i, t in enumerate(lines, 1):
        ws.cell(i, 1, t).font = BOLD if i == 1 else Font()
    ws.column_dimensions["A"].width = 110

    years = list(hist.index)
    wh = wb.create_sheet("History")
    wh["A1"] = f"{company} - history as filed (BRL million; ratios in x or decimals)"
    wh["A1"].font = BOLD
    wh.cell(3, 1, "Item").font = BOLD
    for j, y in enumerate(years):
        c = wh.cell(3, 2 + j, f"FY{y}")
        c.font, c.fill = BOLD, HEAD
    for k, label, kind in HIST_ITEMS:
        r = H_ROW[k]
        wh.cell(r, 1, label)
        for j, y in enumerate(years):
            v = hist.loc[y, k] if k in hist.columns else None
            if v is not None and pd.notna(v):
                v = float(v) / 1000 if kind == "amount" else float(v)
                cell = wh.cell(r, 2 + j, v)
                cell.number_format = "#,##0" if kind == "amount" else "0.00"
    wh.column_dimensions["A"].width = 36
    hist_col = get_column_letter(1 + len(years))  # base year column (last)
    assert years[-1] == base_year

    wa = wb.create_sheet("Assumptions")
    wa["A1"] = "Assumptions (yellow = input). Rates as decimals."
    wa["A1"].font = BOLD
    for j, h in enumerate(["Driver", "Base", "Stress", "How it was set"]):
        c = wa.cell(3, 1 + j, h)
        c.font, c.fill = BOLD, HEAD
    bv, sv = _assump_values(base), _assump_values(stress)
    for k, label in A_ROWS:
        r = A_ROW[k]
        wa.cell(r, 1, label)
        for col, vals in [(2, bv), (3, sv)]:
            c = wa.cell(r, col, vals[k])
            c.fill, c.number_format = INPUT, "0.00%"
        wa.cell(r, 4, notes.get(k, ""))
    wa.column_dimensions["A"].width = 42
    wa.column_dimensions["D"].width = 95

    for name, col_a in [("Base", "B"), ("Stress", "C")]:
        wp = wb.create_sheet(name)
        wp["A1"] = f"{name} case projection (BRL million) - formulas linked to Assumptions!{col_a}"
        wp["A1"].font = BOLD
        for j, h in enumerate(["Item", f"FY{base_year}A"] + [f"FY{base_year + i}E" for i in (1, 2, 3)]):
            c = wp.cell(3, 1 + j, h)
            c.font, c.fill = BOLD, HEAD
        for k, label in P_ROWS:
            wp.cell(P_ROW[k], 1, label)
        for ref, formula in projection_formulas(col_a, hist_col).items():
            wp[ref] = formula
            k = [kk for kk, rr in P_ROW.items() if rr == int(re.sub(r"\D", "", ref))][0]
            wp[ref].number_format = ("0.00%" if k in ("selic", "cost_of_debt") else
                                     "0.00" if k in ("nd_ebitda", "coverage") else "#,##0")
        wp.column_dimensions["A"].width = 34
        for c in "BCDE":
            wp.column_dimensions[c].width = 14

    wsum = wb.create_sheet("Summary")
    wsum["A1"] = "Credit-view rule (docs/design.md 7.3), applied to the stress case FY+1..FY+3"
    wsum["A1"].font = BOLD
    R = P_ROW
    rows = [("Peak net debt / EBITDA, stress (x)", f"=MAX(Stress!C{R['nd_ebitda']}:E{R['nd_ebitda']})"),
            ("Minimum EBIT / interest, stress (x)", f"=MIN(Stress!C{R['coverage']}:E{R['coverage']})"),
            ("Cash >= short-term debt in base year",
             f"=History!{hist_col}{H_ROW['cash_total']}>=History!{hist_col}{H_ROW['st_debt']}"),
            ("Peak net debt / EBITDA, base (x)", f"=MAX(Base!C{R['nd_ebitda']}:E{R['nd_ebitda']})"),
            ("Minimum EBIT / interest, base (x)", f"=MIN(Base!C{R['coverage']}:E{R['coverage']})"),
            ("Credit view (rule)",
             '=IF(OR(B3>4.5,B4<1.2),"Weak",IF(AND(B3<=3,B4>=2,B5),"Comfortable","Watch"))')]
    for i, (lab, fml) in enumerate(rows):
        wsum.cell(3 + i, 1, lab)
        wsum.cell(3 + i, 2, fml).number_format = "0.00"
    wsum.cell(10, 1, "Note: peak ND/EBITDA is only meaningful while projected EBITDA stays positive.")
    wsum.column_dimensions["A"].width = 44
    wsum.column_dimensions["B"].width = 16
    wb.save(path)


# --------------------------------------------------------------------------- evaluator
_RANGE = re.compile(r"(?:([A-Za-z_]+)!)?\$?([A-Z]{1,2})\$?(\d+):\$?([A-Z]{1,2})\$?(\d+)")
_REF = re.compile(r"(?:([A-Za-z_]+)!)?\$?([A-Z]{1,2})\$?(\d+)(?![\d(])")


class FormulaEvaluator:
    """Evaluates the small subset of Excel used here: + - * / ( ), comparisons, MAX, MIN, IF, AND, OR,
    cell references (optionally sheet-qualified) and simple ranges."""

    def __init__(self, path):
        self.wb = load_workbook(path)  # formulas, not cached values
        self.cache: dict[tuple[str, str], object] = {}

    def value(self, sheet: str, ref: str):
        key = (sheet, ref)
        if key in self.cache:
            return self.cache[key]
        raw = self.wb[sheet][ref].value
        if isinstance(raw, str) and raw.startswith("="):
            val = self._eval(sheet, raw[1:])
        else:
            val = 0.0 if raw is None else raw
        self.cache[key] = val
        return val

    def _range(self, sheet, c1, r1, c2, r2):
        from openpyxl.utils import column_index_from_string as ci
        out = []
        for cc in range(ci(c1), ci(c2) + 1):
            for rr in range(int(r1), int(r2) + 1):
                out.append(self.value(sheet, f"{get_column_letter(cc)}{rr}"))
        return out

    def _eval(self, sheet: str, expr: str):
        strings: list[str] = []

        def keep_str(m):
            strings.append(m.group(0))
            return f"@@{len(strings) - 1}@@"
        e = re.sub(r'"[^"]*"', keep_str, expr)
        e = _RANGE.sub(lambda m: f'_rng("{m.group(1) or sheet}","{m.group(2)}",{m.group(3)},'
                                 f'"{m.group(4)}",{m.group(5)})', e)
        e = _REF.sub(lambda m: f'_v("{m.group(1) or sheet}","{m.group(2)}{m.group(3)}")', e)
        e = e.replace("<>", "!=")
        for fn in ("MAX", "MIN", "IF", "AND", "OR"):
            e = re.sub(rf"\b{fn}\(", f"_{fn.lower()}(", e)
        for i, s in enumerate(strings):
            e = e.replace(f"@@{i}@@", s)

        def flat(args):
            out = []
            for a in args:
                out += a if isinstance(a, list) else [a]
            return out
        env = {"_v": self.value, "_rng": lambda s, c1, r1, c2, r2: self._range(s, c1, r1, c2, r2),
               "_max": lambda *a: max(flat(a)), "_min": lambda *a: min(flat(a)),
               "_if": lambda c, a, b: a if c else b, "_and": lambda *a: all(flat(a)),
               "_or": lambda *a: any(flat(a))}
        return eval(e, {"__builtins__": {}}, env)  # noqa: S307 - our own formulas only
