# Design document (written before the analysis)

Status: frozen on 2026-12-29 before any ratio, regression or memo result was computed.
Anything added after results were seen is labelled **robustness** or **exploratory** in the
code, tables and README. The only things inspected before writing this file were the file
layouts (column names, account codes and their descriptions), to make sure the account
mapping below is correct.

> Educational analysis built from public regulatory filings. It is **not** a credit rating,
> a credit recommendation or investment advice.

## 1. Questions

1. **Panel (descriptive).** How did leverage, interest coverage and liquidity of Brazilian
   listed non-financial companies evolve between FY2015 and FY2025, by sector, and in
   particular as the policy rate (Selic) went from 2% (2020–early 2021) to 13.75% (2022–23)
   and about 15% (2025)?
2. **Econometrics (descriptive, not causal).** Which balance-sheet characteristics observed
   in year *t−1* are associated with a firm *entering* interest-coverage stress in year *t*?
3. **Credit memos.** For two companies chosen by a mechanical rule (section 6), what does a
   standard corporate-credit reading of the filings look like, and how do the key ratios
   behave over 3 years under a base and a stress case?

## 2. Data

| Source | URL | Use |
|---|---|---|
| CVM – DFP (annual standardized financial statements), one zip per year 2014–2025 | `https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/dfp_cia_aberta_YYYY.zip` | Balance sheet (BPA/BPP), income statement (DRE), cash flow (DFC MI/MD), value-added statement (DVA) |
| CVM – company registry | `https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv` | Sector (`SETOR_ATIV`), status, control type |
| CVM – FRE (reference form) 2025 | `https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/FRE/DADOS/fre_cia_aberta_2025.zip` | Memos only: debt securities outstanding (maturity, balance, remuneration text), controlling shareholders, headcount |
| Central Bank of Brazil – SGS series 4189 (Selic, monthly, annualized, base 252) | `https://api.bcb.gov.br/dados/serie/bcdata.sgs.4189/dados?formato=json` | Annual average Selic for charts, the secondary regression term and projection assumptions |

All files are downloaded by `src/download.py` into `data/raw/` (git-ignored) and the access
date is written to `data/raw/manifest.json`. No synthetic data is planned.

### 2.1 Row selection inside each DFP file

* Keep only `ORDEM_EXERC == "ÚLTIMO"` (the current fiscal year of each filing). Restated
  comparatives (`PENÚLTIMO`) are not used, so every value is "as first filed".
* If a company has more than one filing in a file, keep the latest `DT_REFER`, then the
  highest `VERSAO`.
* Fiscal year = calendar year of `DT_FIM_EXERC`. Companies whose fiscal year does not end in
  December are kept in the panel (flagged) but excluded from the memo selection.
* `ESCALA_MOEDA`: `MIL` values are kept; `UNIDADE` values are divided by 1,000. **All stored
  amounts are in BRL thousands.** Presentation tables convert to BRL millions/billions and say so.
* Statement basis: consolidated (`_con`) when the company files it; otherwise individual
  (`_ind`), which for a company without subsidiaries is the full entity. The column `basis`
  records which one was used. A consolidated-only sample is run as robustness.

## 3. Account mapping (CVM standard chart for non-financial companies)

Descriptions are verified programmatically (accent- and case-insensitive) before use; a row
whose description does not match is treated as missing.

| Item | Code(s) | Expected description |
|---|---|---|
| Total assets | 1 | Ativo Total |
| Current assets | 1.01 | Ativo Circulante |
| Cash and equivalents | 1.01.01 | Caixa e Equivalentes de Caixa |
| Short-term financial investments | 1.01.02 | Aplicações Financeiras |
| Total liabilities + equity | 2 | Passivo Total |
| Current liabilities | 2.01 | Passivo Circulante |
| ST loans & financing / debentures / leases | 2.01.04.01 / .02 / .03 | Empréstimos e Financiamentos / Debêntures / Financiamento por Arrendamento (Financeiro) |
| Non-current liabilities | 2.02 | Passivo Não Circulante |
| LT loans & financing / debentures / leases | 2.02.01.01 / .02 / .03 | same as above |
| Equity (incl. minorities when consolidated) | 2.03 | Patrimônio Líquido (Consolidado) |
| Net revenue | 3.01 | Receita de Venda de Bens e/ou Serviços |
| Gross profit | 3.03 | Resultado Bruto |
| EBIT | 3.05 | Resultado Antes do Resultado Financeiro e dos Tributos |
| Financial result / income / expenses | 3.06 / 3.06.01 / 3.06.02 | Resultado Financeiro / Receitas Financeiras / Despesas Financeiras |
| Pre-tax income | 3.07 | Resultado Antes dos Tributos sobre o Lucro |
| Net income (consolidated) | 3.11 | Lucro/Prejuízo Consolidado do Período |
| Operating cash flow | 6.01 | Caixa Líquido (das) Atividades Operacionais |
| Investing / financing cash flow | 6.02 / 6.03 | Caixa Líquido Atividades de Investimento / Financiamento |
| D&A (primary source) | 7.04.01 (DVA) | Depreciação, Amortização e Exaustão |
| D&A (fallback) | sum of `6.01.01.*` lines in the indirect cash flow whose description contains "deprecia", "amortiza" or "exaust" | – |

If the sub-accounts 2.0x.0x.01/.02 are missing but the parent (2.01.04 / 2.02.01) is present
with the expected description, the parent is used and the row is flagged.

## 4. Definitions

* **Gross debt** = ST + LT loans & financing + debentures (2.01.04.01 + 2.01.04.02 +
  2.02.01.01 + 2.02.01.02). **Lease liabilities are excluded** from the main definition
  because, after IFRS 16 (2019), companies report them inconsistently (some in 2.0x.0x.03,
  others in "other liabilities"). `gross_debt_incl_leases` adds the .03 lines (robustness).
* **Cash** = 1.01.01 + 1.01.02 (cash and short-term financial investments).
  Long-term financial investments are ignored (conservative).
* **Net debt** = gross debt − cash.
* **EBITDA (approximation)** = EBIT (3.05) + D&A (DVA 7.04.01, fallback cash-flow D&A).
  Caveats: EBIT in the CVM layout includes equity-method results and "other operating
  income/expenses" (impairments, one-offs); no adjustment is made. From 2019, D&A includes
  right-of-use depreciation (IFRS 16), so EBITDA is "post-IFRS 16" while gross debt excludes
  leases; leverage of lease-heavy firms (retail, airlines, healthcare) is therefore
  understated after 2019. This is a known structural break, shown in the charts.
* **Net debt / EBITDA**: only defined when EBITDA > 0; firms with EBITDA ≤ 0 are counted
  separately as "EBITDA ≤ 0".
* **Interest coverage** = EBIT / |financial expenses (3.06.02)|. Undefined when financial
  expenses are zero. Caveat: Brazilian "despesas financeiras" are gross and include FX and
  monetary-correction losses, derivative losses and lease interest, not just interest on debt.
* **Stressed** = interest coverage < 1.5x (including negative EBIT).
* **Current ratio** = 1.01 / 2.01. **OCF / gross debt** = 6.01 / gross debt.
  **Short-term share of debt** = (2.01.04.01 + 2.01.04.02) / gross debt.
  **Margins**: gross (3.03/3.01), EBITDA, EBIT, net (3.11/3.01). **Leverage** = gross debt / total assets.
* Summary statistics use **medians** (robust to the extreme ratios that small denominators
  produce); aggregate (sum-based) ratios are shown alongside where useful.

## 5. Sample rules

1. Exclude financial institutions and insurers: (a) registry sector (after stripping the
   "Emp. Adm. Part. - " holding prefix) in {Bancos, Intermediação Financeira, Seguradoras e
   Corretoras, Arrendamento Mercantil, Securitização de Recebíveis, Crédito Imobiliário,
   Bolsas de Valores/Mercadorias e Futuros, Factoring, Previdência}, and (b) layout check:
   account 3.05 must be "Resultado Antes do Resultado Financeiro e dos Tributos" and account
   2.01.04 must be "Empréstimos e Financiamentos".
2. Total assets ≥ BRL 50 million and net revenue > 0.
3. Accounting identity: |total assets − total liabilities and equity| ≤ 1% of total assets.
   Violations are dropped and counted.
4. Panel years: FY2015–FY2025 for the descriptive part; FY2014 is loaded only to provide lags.
5. Sector groups: the CVM `SETOR_ATIV` (holding prefix stripped) is mapped to 14 broad groups
   in `src/config.py` (Utilities – electric power; Utilities – water & gas; Oil, gas &
   petrochemicals; Mining & metals; Pulp & paper; Industrials & machinery; Construction &
   real estate; Retail & wholesale; Consumer goods; Food & agribusiness; Transport &
   logistics; Telecom, media & tech; Health & education; Holdings & other). The registry is a
   current snapshot, so a company's sector is its current one.

## 6. Econometric specification (main, frozen)

* **Question.** Conditional on not being stressed in *t−1*, which characteristics in *t−1* are
  associated with being stressed in *t*?
* **Sample.** Firm-years *t* ∈ FY2015–FY2025 with consecutive data in *t−1* and *t*;
  coverage defined in both years; not stressed in *t−1* (coverage_{t−1} ≥ 1.5);
  gross debt / total assets in *t−1* ≥ 5% (material debt).
* **Model (linear probability model).**
  `stressed_it = β1 leverage_i,t−1 + β2 st_share_i,t−1 + β3 log_assets_i,t−1 + β4 ebitda_margin_i,t−1 + β5 log_coverage_i,t−1 + γ_t + ε_it`
  where γ_t are year fixed effects, standard errors clustered by firm
  (`linearmodels.PanelOLS`, `time_effects=True`, `cov_type="clustered", cluster_entity=True`).
  `log_coverage` = log(coverage) (coverage ≥ 1.5 in this sample, so it is defined) controls for
  the distance to the threshold. Continuous regressors are winsorized at the 1st/99th
  percentiles of the estimation sample; `st_share` is set to 0 when gross debt is 0 (not
  possible in this sample because of the 5% rule).
* **Pre-specified secondary term (H2).** Add `leverage_{t−1} × ΔSelic_t`, where ΔSelic_t is
  the change in the annual-average Selic between *t−1* and *t* (percentage points). The main
  effect of ΔSelic is absorbed by the year effects. Hypothesis: more-levered firms become
  stressed more often in years when rates rise.
* **Interpretation.** Associations only. Leverage, maturity and margins are choices
  correlated with unobserved firm quality, so no coefficient is read as causal.
* **Robustness (labelled as such):** logit with year dummies; firm + year fixed effects;
  continuous outcome Δ coverage (coverage clipped to [−5, 20]); net debt / EBITDA instead of
  leverage (EBITDA > 0); consolidated-only sample; leverage including lease liabilities.

## 7. Credit memos

### 7.1 Selection rule (mechanical, outcome-blind)

Two pre-specified sectors with very different credit profiles: **Utilities – electric power**
(regulated, capital-intensive) and **Retail & wholesale** (cyclical, consumer-exposed).
Within each sector, eligible companies are those with:
consolidated statements for each of FY2021–FY2025; December fiscal year end; registry status
"ATIVO"; gross debt FY2025 ≥ BRL 1 billion; financial expenses > 0 and D&A available in all
five years; EBITDA > 0 in FY2025. The memo company is the eligible company with the **largest
FY2025 net revenue**. Credit ratios play no role in the choice beyond the completeness
filters above.

### 7.2 Projection (FY2026–FY2028), identical structure for both companies

Base year FY2025; only data up to FY2025 is used for company assumptions. Macro input:
the observed 2026 average Selic (known at the writing date) for 2026 and the last observed
monthly Selic held flat for 2027–2028 — an assumption, not a forecast.

| Driver | Base case | Stress case |
|---|---|---|
| Revenue growth | median FY2023–25 annual growth, clipped to [0%, 10%] | −10% in 2026, 0% in 2027–28 |
| EBITDA margin | FY2023–25 average | base − 3 pp |
| D&A / revenue | FY2023–25 average | same |
| Selic | as above | base + 3 pp |
| Cost of gross debt | Selic + spread; spread = FY2023–25 average of (financial expenses / average gross debt − average Selic), clipped to [0, 10 pp] | same spread |
| Interest income | 90% of Selic on opening cash | same |
| Income tax | 34% of positive pre-tax income | same |
| Investing outflow | FY2023–25 average of −(investing cash flow) / revenue, floor 0 | same % of (lower) revenue |
| Dividends | 25% of positive net income (Brazilian minimum mandatory dividend default) | same |
| Working capital | no change | no change |
| Funding | free cash flow repays gross debt (shortfalls are borrowed); interest is charged on opening debt, so the model has no circularity; cash is held at the FY2025 level unless debt is fully repaid | same |

Projected interest coverage = EBIT / interest on gross debt. Because the historical spread is
calibrated on gross financial expenses (which include FX, monetary correction and lease
interest), the implied cost of debt is conservative.

### 7.3 Credit view rule (applied to the stress case, 2026–2028)

* **Comfortable**: peak net debt / EBITDA ≤ 3.0x **and** minimum coverage ≥ 2.0x **and**
  FY2025 cash ≥ FY2025 short-term debt.
* **Weak**: peak net debt / EBITDA > 4.5x **or** minimum coverage < 1.2x.
* **Watch**: everything else.

The memo may add qualitative remarks (e.g. regulated utilities usually carry more leverage),
but the label is the rule's output. Each memo states what would move the view up or down.

Each memo's history and projection is exported to an Excel workbook whose projection cells
are live Excel formulas linked to an assumptions sheet.

## 8. Amendments after the first pipeline run (2026-12-29)

The first full run was checked against well-known companies before any result was
interpreted. Two **account-mapping errors** were found and fixed. Neither changes the
questions, the sample rules, the regression specification or the memo rules above.

1. **Debt reported only in parent accounts.** About 440 company-years (e.g. a large water
   utility and a large retailer in FY2025) fill 2.01.04 / 2.02.01 with the total and report
   the sub-accounts (.01 loans, .02 debentures, .03 leases) as **zero**, not missing. The first
   run therefore recorded their debt as zero. New rule: sub-accounts are used only when
   loans + debentures + leases reconcile with the parent within 1%; otherwise the parent is
   used as gross debt (leases cannot be separated for these filers and stay inside debt;
   flag `debt_from_parent`).
2. **FX gains netted inside financial expenses.** Some filers itemize 3.06.02 and include
   FX/monetary-correction *gains* as positive sub-lines (e.g. the largest oil company in
   FY2025: gross expenses BRL 24.1 bn, reported 3.06.02 of BRL 3.3 bn). New rule: when the
   direct sub-lines of 3.06.02 reconcile with the total and contain negative items, gross
   financial expenses = |sum of negative sub-lines|; otherwise |3.06.02|. When 3.06.02 is zero
   or missing (only a net result is reported), coverage stays undefined, as in section 4.

For transparency, the first run's main regression (with the mapping errors) gave a
coefficient on lagged gross debt / assets of 0.204 (SE 0.080) and on lagged log coverage of
−0.154 (SE 0.018), N = 1,673 firm-years. The corrected results are in `results/tables/`.
