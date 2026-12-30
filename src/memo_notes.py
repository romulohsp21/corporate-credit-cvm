"""Analyst-written qualitative text for the memos, keyed by CNPJ.

Numbers are placeholders ({...}) filled from the computed results (memo.metrics_for_notes), so the
text cannot drift from the tables. Statements about the business that do not come from the CVM
files are general public knowledge and are marked as such in the memo.
If the selection rule picks a company without notes, GENERIC is used.
"""

GENERIC = {
    "summary": "Credit view from the mechanical rule: **{view}** (base case: {view_base}). "
               "No company-specific commentary was written for this company.",
    "business": "", "history": "", "debt": "", "projection": "",
    "risks": ["Company-specific risks not written (selection changed after the text was drafted)."],
    "mitigants": ["Not written."], "conclusion": "",
    "triggers": ["Stress-case ND/EBITDA below 3.0x with coverage above 2.0x would move the view up."],
}

NEOENERGIA = {
    "summary": (
        "An electricity group controlled by Iberdrola, with five distribution concessions plus transmission and "
        "renewable generation (see the subsidiaries listed below). Leverage is steady but high "
        "(net debt / EBITDA {nd_first:.1f}x in FY2021, {nd_last:.1f}x in FY2025), and interest coverage has "
        "fallen every year, from {cov_first:.1f}x to {cov_last:.1f}x, as the Selic rose and debt kept growing "
        "to fund investment (gross debt +{debt_growth:.0f}% since FY2021). The rule gives **{view}**: in the "
        "stress case EBIT no longer covers interest ({min_cov_s:.2f}x) and leverage peaks at {peak_nd_s:.1f}x. "
        "Even the base case comes out as **{view_base}**, because coverage stays below 2x."),
    "business": (
        "*Context (general public knowledge, not taken from the CVM files):* Brazilian distribution "
        "concessionaires earn regulated revenue. Tariffs are adjusted every year and reset at periodic reviews "
        "by the regulator (ANEEL). Under concession accounting (ICPC 01 / IFRIC 12), revenue also includes "
        "construction revenue for grid investment, earned at close to zero margin. So reported revenue growth "
        "partly reflects capex, and the EBITDA margin understates the margin of the core network business. "
        "Neoenergia is a holding company: the debt and the cash flows sit mainly in the operating subsidiaries."),
    "history": (
        "Revenue grew at mid-single digits and the EBITDA margin was stable at about 26-28% after FY2021. "
        "Gross financial expenses rose much faster than EBITDA, so coverage fell even though margins held. "
        "Cash conversion is the weak point: operating cash flow averaged only {ocf_conv:.0f}% of EBITDA. A "
        "plausible reason, not checked against the notes, is that Brazilian distributors often report additions "
        "to concession contract assets and regulatory-asset movements inside operating cash flow."),
    "debt": (
        "Maturities are long (short-term share {st_share:.0f}%) and cash covers short-term debt "
        "{cash_st:.2f}x. The issuer-level debentures in the FRE are CDI-floating or IPCA-linked, so the cost of "
        "debt follows the policy rate and inflation with little lag. The implied cost of debt in FY2025 "
        "({implied_last:.1f}%) was below the average Selic ({selic_last:.1f}%), which points to subsidized or "
        "development-bank funding in the mix. The calibrated spread is therefore clipped at 0, i.e. the "
        "projection prices debt at the Selic, which is conservative for this company."),
    "projection": (
        "In both cases investing outflows (~{invest_pct:.0f}% of revenue) exceed what is left after interest, "
        "taxes and dividends, so debt keeps rising. In the base case leverage drifts down only because EBITDA "
        "grows faster than debt. The rates-only sensitivity (C) shows how much coverage depends on the Selic: "
        "+3 pp alone takes minimum coverage to {sensC_cov:.2f}x. The model's FCF is based on EBITDA. Given the low "
        "historical cash conversion, it is probably **optimistic**."),
    "risks": [
        "**Interest rates and inflation.** Floating (CDI) and IPCA-linked debt passes Selic and inflation "
        "straight into financial expenses. Coverage has already fallen to {cov_last:.2f}x.",
        "**Negative free cash flow from a heavy investment programme.** Leverage only falls if EBITDA grows. "
        "Any delay in tariff recognition of new investment hits leverage directly.",
        "**Weak cash conversion** (OCF {ocf_conv:.0f}% of EBITDA). Regulatory assets and working capital absorb "
        "cash, which the model ignores.",
        "**Regulatory risk:** tariff reviews, recognition of the regulatory asset base, and the terms of "
        "distribution-concession renewals are set by the regulator (general context).",
        "**Structural subordination.** Creditors of the holding depend on dividends from subsidiaries, whose own "
        "debt contracts may restrict distributions.",
    ],
    "mitigants": [
        "Essential, regulated service with inflation-indexed tariffs and several concession areas (FRE "
        "subsidiaries in different states). Revenue is far less cyclical than the stress case assumes: a 10% "
        "revenue fall is a severe assumption for a distributor.",
        "Long-dated debt (short-term share {st_share:.0f}%) and cash above short-term debt ({cash_st:.2f}x). "
        "There is no wall of maturities in the next two years among the FRE-listed securities.",
        "A strategic controller (Iberdrola, ~84% of shares per the FRE). Support is plausible but not contractual.",
        "Part of the investment programme (transmission, renewables) is discretionary and could be slowed. The "
        "model keeps investing at a fixed share of revenue, which is conservative in the stress case.",
    ],
    "conclusion": (
        "The label is mechanical. Read qualitatively, the picture is a large regulated utility whose leverage is "
        "normal for its sector (~3.4x) but whose interest cover is thin at current rates and whose investment "
        "is debt-funded. The stress result is driven as much by the revenue and margin shock as by rates "
        "(sensitivity D: {sensD_nd:.1f}x / {sensD_cov:.2f}x without the rate shock). For a regulated "
        "distributor that shock is harsher than a typical downturn. A credit committee would probably debate "
        "between *Watch* and *Weak*. The rule says Weak."),
    "triggers": [
        "**Up:** stress-case coverage back above 1.2x and base-case coverage above 2.0x. That would need lower "
        "rates or slower debt growth, for example capex moderation or more equity funding.",
        "**Up:** free cash flow after dividends turning positive, so leverage falls through debt reduction and "
        "not only through EBITDA growth.",
        "**Down:** base-case ND/EBITDA above 4x, or adverse terms in tariff reviews or concession renewals.",
        "**Down:** cash conversion staying far below EBITDA while dividends are maintained.",
    ],
}

VIBRA = {
    "summary": (
        "A fuel distributor that is very large by revenue and very thin by margin (EBITDA margin "
        "{margin_last:.1f}% in FY2025; range {margin_min:.1f}-{margin_max:.1f}% over FY2021-25). Small margin "
        "changes therefore swing leverage a lot. In FY2025 EBITDA fell and net debt rose by BRL "
        "{nd_change:.1f} bn (lower cash, an investing outflow of BRL {icf_last:.1f} bn and higher debt). Net "
        "debt / EBITDA reached {nd_last:.1f}x and coverage {cov_last:.2f}x. The rule gives **{view}**. The "
        "result is driven by the stress case's 3 pp margin cut, which removes about {stress_margin_cut:.0f}% of "
        "EBITDA and leaves a margin ({stress_margin:.1f}%) below anything filed in FY2021-25. The base case is "
        "**{view_base}** only because the margin reverts to its FY2023-25 average ({margin_avg:.1f}%). With the "
        "FY2025 margin held flat (sensitivity A) the profile is {sensA_nd:.1f}x / {sensA_cov:.2f}x, which falls "
        "in the Watch band."),
    "business": (
        "*Context (general public knowledge, not taken from the CVM files):* Vibra is the former fuel "
        "distribution arm of Petrobras (BR Distribuidora). It was privatized in stages and today has no "
        "declared controlling shareholder, consistent with the FRE. It sells fuels and lubricants through a "
        "network of branded service stations and directly to business customers. The CVM registry classifies "
        "it under *Comércio (Atacado e Varejo)*, which is why the rule placed it in the Retail & wholesale "
        "group. The balance sheet is working-capital heavy (inventories and receivables above 20% of assets). "
        "The FRE also lists port-logistics joint ventures and trading subsidiaries."),
    "history": (
        "Revenue follows fuel prices: in FY2023 revenue fell {rev_growth_2023:.0f}% while EBITDA rose "
        "{ebitda_growth_2023:.0f}%, so revenue and EBITDA are not tightly linked. The FY2023-24 margins were about "
        "double those of FY2021-22. EBIT includes 'other operating income/expenses', so before treating those "
        "years as a new normal, the notes should be checked for non-recurring items such as tax-credit "
        "recognitions. Cash conversion has been good (OCF {ocf_conv:.0f}% of EBITDA on average)."),
    "debt": (
        "Debt is long-dated (short-term share {st_share:.0f}%) and liquidity is ample (cash {cash_st:.1f}x "
        "short-term debt). The FRE lists a series of unsecured (quirografária) debentures; the larger issues "
        "mature in 2029-2036 (two issues due in 2025 still show a balance in the FRE). Where the text identifies "
        "the indexer, they are CDI-floating or IPCA-linked. One of them was issued in March 2026, "
        "after the base year. The implied cost of debt in FY2025 ({implied_last:.1f}%) was above the average "
        "Selic ({selic_last:.1f}%). Lease liabilities are small relative to debt."),
    "projection": (
        "The base case de-levers quickly because the margin reverts to the 3-year average and investing "
        "outflows are low (~{invest_pct:.1f}% of revenue). Both features are favourable assumptions. A 3 pp "
        "margin cut is a uniform rule applied to both memos, but on a {margin_avg:.1f}% margin it is extreme. "
        "Sensitivity B (a proportional 15% margin cut combined with the revenue and rate shocks) gives "
        "{sensB_nd:.1f}x / {sensB_cov:.2f}x. Rates alone (sensitivity C) barely move leverage but cut coverage "
        "to {sensC_cov:.2f}x."),
    "risks": [
        "**Margin volatility:** distribution margins depend on fuel-price dynamics (inventory gains and losses), "
        "import parity and competition. FY2025 shows how quickly EBITDA can fall (by more than a third versus FY2024).",
        "**Rates:** where the FRE text identifies an indexer, the debentures are CDI-floating or IPCA-linked; "
        "coverage was already "
        "{cov_last:.2f}x in FY2025.",
        "**Working capital:** on roughly BRL 190 bn of revenue, price spikes tie up cash in receivables and "
        "inventory. The model assumes no working-capital change.",
        "**Debt-funded investment and diversification:** the FY2025 investing outflow and the jump in net debt "
        "raise execution risk (the specific transactions are not identified from the structured data).",
        "**Tax and sector rules** (fuel taxation regimes, informal competition), as general context.",
    ],
    "mitigants": [
        "Long maturity profile and strong liquidity: cash {cash_st:.1f}x short-term debt and no large maturities "
        "before 2029 among the FRE-listed debentures.",
        "Good historical cash conversion and low capex intensity. In a price downturn, working capital "
        "releases cash (counter-cyclical).",
        "Dividends above the 25% minimum are discretionary and can be cut to protect the balance sheet.",
        "Scale and a nationwide distribution network (general context).",
    ],
    "conclusion": (
        "The rule output is Weak, and it rests heavily on a margin shock that is severe for a thin-margin "
        "distributor. Under milder but still adverse assumptions (sensitivities A and B) leverage peaks near "
        "{sensB_nd:.1f}-{sensA_nd:.1f}x and coverage stays around 1.5x, which reads more like *Watch*. The "
        "honest summary: comfortable maturities and liquidity, but a FY2025 deterioration in both leverage and "
        "coverage that needs to reverse."),
    "triggers": [
        "**Up:** EBITDA margin sustained around the FY2023-25 average, bringing ND/EBITDA back below 2.5x with "
        "coverage above 2.0x.",
        "**Up:** net debt reduction from free cash flow (the base case shows roughly BRL 2 bn a year is feasible if "
        "margins recover).",
        "**Down:** margin stuck at the FY2025 level combined with further debt-funded investment (ND/EBITDA "
        "above 3.5x).",
        "**Down:** coverage below 1.2x on a sustained basis, for example from higher rates without a margin "
        "recovery.",
    ],
}

NOTES: dict[str, dict] = {
    "01.083.200/0001-18": NEOENERGIA,
    "34.274.233/0001-02": VIBRA,
}
