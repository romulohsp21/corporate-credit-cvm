# Corporate credit analysis of Brazilian listed companies from CVM open data

**[Página do projeto](https://romulohsp21.github.io/corporate-credit-cvm/)** (painel interativo e métodos, em português)

> **Disclaimer.** This is an educational analysis of public regulatory filings. It is **not** a
> credit rating, a credit recommendation or investment advice. Ratios are computed mechanically
> from standardized filings and carry the approximations described below.

## Question

How did leverage and interest coverage of Brazilian listed **non-financial** companies change
between FY2015 and FY2025, especially after the Selic went from 2% (2020–early 2021) to about 15%
(2025)? Which firm characteristics are associated with a firm *entering* interest-coverage stress?
And what does a standard corporate-credit reading of the filings look like for two companies
chosen by a mechanical rule?

## Why it matters

Brazilian corporate debt is mostly floating-rate (CDI) or inflation-linked (IPCA). A higher policy
rate therefore reaches companies' income statements quickly, unlike markets where long fixed-rate
bonds dominate. Bank credit desks track this pass-through through two ratios: net debt / EBITDA
and EBIT / interest.

## Data

All data are real public data, downloaded by `src/download.py` and cached in `data/raw/`
(git-ignored, about 140 MB). **Access date: 2026-12-29.** No synthetic data are used.

| Source | URL |
|---|---|
| CVM – DFP annual standardized statements, FY2014–FY2025 (one zip per year) | https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/dfp_cia_aberta_YYYY.zip |
| CVM – company registry (sector, status) | https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv |
| CVM – FRE reference form 2025 (debt securities, controllers, subsidiaries; memos only) | https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/FRE/DADOS/fre_cia_aberta_2025.zip |
| Central Bank of Brazil – SGS series 4189, Selic (monthly, annualized) | https://api.bcb.gov.br/dados/serie/bcdata.sgs.4189/dados?formato=json |

## Method

The questions, sample rules, ratio definitions, regression specification and memo-selection rule
were written in [`docs/design.md`](docs/design.md) before the analysis. Section 8 of that file
records two account-mapping corrections made after the first run. They were found by checking
well-known companies, and the first-run regression numbers are kept there for comparison.
Anything added after seeing results is labelled *robustness* or *exploratory*.

* **Rows used.** Only `ORDEM_EXERC = ÚLTIMO` rows (values as first filed), latest version per
  company. `ESCALA_MOEDA` is harmonized, so all amounts are in BRL thousands. Consolidated
  statements are used when filed; otherwise individual statements (flagged).
* **Non-financial filter.** Banks, insurers and other financials are excluded by registry sector
  *and* by a layout check on the account descriptions. Also excluded: total assets < BRL 50 m,
  zero revenue, and filings where assets ≠ liabilities + equity (tolerance 1%).
  Result: **5,520 company-years and 747 companies, FY2015–FY2025.**
* **Account mapping.** Standard CVM codes, each checked against its description (`DS_CONTA`).
  * Gross debt = loans + debentures (2.01.04.01/.02 + 2.02.01.01/.02), leases excluded.
    About 410 company-years report only the parent totals, with sub-accounts filed as zero; for
    those the parent is used.
  * EBITDA = EBIT (3.05) + D&A from the value-added statement (7.04.01). The cash-flow D&A
    lines are a fallback, used for 55 company-years.
  * Interest coverage = EBIT / gross financial expenses (3.06.02). FX gains netted inside 3.06.02
    are removed. Coverage is left undefined when only a net financial result is reported
    (151 company-years).
  * **Stressed** = coverage < 1.5x.
* **Econometrics.** Linear probability model. The outcome is *entering* stress in year *t* for
  firms not stressed in *t−1* that have debt ≥ 5% of assets. Regressors, all lagged one year:
  gross debt / assets, short-term share of debt, log assets, EBITDA margin and log coverage.
  The model has year fixed effects and firm-clustered standard errors (`linearmodels.PanelOLS`).
  A pre-specified secondary model adds lagged leverage × the change in the Selic. Six robustness
  checks follow. The results are **descriptive associations, not causal effects.**
* **Memos.** One company from *Utilities – electric power* and one from *Retail & wholesale*: in
  each, the largest FY2025 revenue among companies with complete consolidated FY2021–25 data,
  a December year-end and gross debt ≥ BRL 1 bn. Each memo has a 3-year projection, base and
  stress. Stress means revenue −10%, EBITDA margin −3 pp and Selic +3 pp, with identical
  mechanics for both memos. A pre-written rule then sets the credit view (Comfortable / Watch /
  Weak).

## Headline results

![Key figure](results/figures/fig1_leverage_coverage_selic.png)

**1. Coverage deteriorated as rates rose, while leverage rose only moderately**
(medians, [table](results/tables/ratios_by_year_median.md)):

| | FY2021 | FY2025 |
|---|---|---|
| Selic, annual average | 4.4% | 14.3% |
| Median EBIT / gross financial expenses | 1.80x | 1.18x |
| Share of firms with coverage < 1.5x | 44% | 60% |
| Median net debt / EBITDA (EBITDA > 0) | 1.57x | 2.11x |
| Median gross debt / assets | 0.30 | 0.37 |
| Aggregate gross debt, nominal | BRL 2.19 tn | BRL 3.67 tn |

The FY2025 share of stressed firms (60%) is the highest since FY2017, though still below the 2015–16 recession (72–73%). Utilities,
transport concessions and pulp & paper carry the most leverage, at about 2.7–3.2x median ND/EBITDA
in FY2025 ([sector table](results/tables/ratios_by_sector_2025_median.md),
[heatmap](results/figures/fig2_sector_nd_ebitda_heatmap.png)). Why the stressed shares are so high:
Brazilian "gross financial expenses" include monetary correction, FX and lease interest, so this
coverage ratio is harsher than EBIT / cash interest.

**2. What is associated with entering stress**
([main table](results/tables/regression_main.md), [robustness](results/tables/regression_robustness.md)).
N = 1,757 firm-years, 458 firms, base rate 24.8%.

* Lagged gross debt / assets: **0.178** (SE 0.078). A firm with 10 pp more debt relative to assets is
  about 1.8 pp more likely to enter stress the next year.
* Lagged log coverage: −0.162 (SE 0.018). Firms closer to the threshold cross it more often.
* Short-term debt share, size and margin are small and not significant.
* Pre-specified interaction, leverage × ΔSelic: **0.038** (SE 0.017). The leverage gradient is
  steeper in years when rates rise. In FY2022 (Selic +8 pp) the implied leverage slope is about 0.44.
* Robustness: the leverage association holds in a logit, with ND/EBITDA instead of leverage, in
  the consolidated-only sample and with leases included. It is **not** significant with firm fixed
  effects (0.20, SE 0.15). The association is mainly *between* firms, not within a firm over time.

**3. Credit memos** ([selection table](results/tables/memo_selection.md)):

| Company | FY2025 ND/EBITDA | FY2025 coverage | Stress case: peak ND/EBITDA, min coverage | Rule view (stress) | Base case view |
|---|---|---|---|---|---|
| [Neoenergia](results/memos/memo1_neoenergia_s_a.md) (electric utility) | 3.39x | 1.59x | 5.08x, 0.81x | **Weak** | Watch |
| [Vibra Energia](results/memos/memo2_vibra_energia_s_a.md) (fuel distribution) | 3.18x | 1.42x | 10.35x, 0.40x | **Weak** | Comfortable |

Both memos are explicit about what drives the label. For Vibra, the uniform −3 pp margin shock
wipes out about two-thirds of a ~4.5% margin. Exploratory sensitivities with milder shocks give
about 2.8–2.9x leverage and 1.5–1.6x coverage, i.e. Watch territory. Each memo has an Excel model
with live formulas ([Neoenergia](results/memos/memo1_neoenergia_s_a.xlsx),
[Vibra](results/memos/memo2_vibra_energia_s_a.xlsx)). Edit the yellow assumption cells to rerun
the cases.

## Limitations

* **Mechanical ratios.**
  * EBIT includes equity-method results and one-off operating items.
  * "Financial expenses" are gross and include non-cash monetary correction and FX.
  * EBITDA is post-IFRS 16 from 2019, while debt excludes leases, so leverage of lease-heavy firms
    is understated after 2019.
  * Leases are not separable for filers that report only debt totals.
* **Overlapping filers.** Parent companies and their listed subsidiaries both file (for example a
  holding company and its distribution subsidiaries), so the panel double-counts some groups. Medians
  are less affected than aggregates. About 30% of company-years use individual statements because these
  filers publish no consolidated statements. About 80% of them are utility or transport-concession
  companies, many of them subsidiaries of other filers.
* **Sector labels** come from the current registry snapshot, not the sector at the time of filing.
* **The regression is descriptive.** Leverage and debt maturity are choices correlated with
  unobserved firm quality. R² is low (≈0.07).
* **The projections are deliberately simple.** There is no working-capital modelling, a
  statutory 34% tax rate and interest on opening debt; the investing cash flow is a capex proxy.
  For Neoenergia, operating cash flow has averaged only ~19% of EBITDA, so its EBITDA-based free
  cash flow is likely optimistic. The FRE debt-securities tables cover only securities in the
  issuer's own FRE, and their indexer column comes from a keyword search of free text.
* **Data are as first filed** and are not adjusted for later restatements.

## Reproduce

```bash
pip install -r requirements.txt      # Python 3.11
python run_all.py && python -m pytest -q
```

`run_all.py` downloads what is missing (about 140 MB, 1–2 minutes), then builds everything in
`results/` in about 1 minute. Delete `data/raw/` to force a fresh download. CVM updates its files
when companies refile, so numbers may move slightly over time.

**Layout.**
* `src/`: `download`, `extract` (account mapping), `ratios`, `panel` (sample rules),
  `descriptives`, `regression`, `projection`, `workbook` (Excel and formula checker), `memo`,
  `memo_notes` (analyst text).
* `results/figures`, `results/tables` (CSV + MD) and `results/memos` (MD + PNG + XLSX).
* `tests/`: accounting identities, ratio definitions, parsing and unit scaling, lag alignment, a
  no-look-ahead check on the projection, and the Excel formulas re-evaluated against the Python
  model.

## How this was built

Code and text were drafted with an AI assistant (Claude) under the author's direction; the author
defined the questions and directed the work.
