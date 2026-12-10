# FX-Driven Debt Erosion in Local-Currency DeFi Lending

**Counterfactual evidence from MakerDAO ETH-A draws**
Niko Rokni Lamouki and Salma Soofiyan

**Full revised manuscript:** [PDF](manuscript/main.pdf) · [LaTeX](manuscript/main.tex)

**Short IEEE conference version (5 pages):** [PDF](manuscript/short-ieee-conference/main.pdf) · [LaTeX source](manuscript/short-ieee-conference/main.tex)

The short conference paper is an abridged IEEE-formatted version. The full manuscript and reproducibility package remain unchanged.

[Annotated-manuscript response](documentation/ANNOTATED_MANUSCRIPT_RESPONSE.md) · [Earlier response for Salma](documentation/RESPONSE_TO_SALMA.pdf) · [Conditional cash-flow note](documentation/BORROWER_CASHFLOW_MODEL.pdf)

[Round-2 reviewer response](documentation/RESPONSE_TO_REVIEWER_ROUND2.md)

This is a **counterfactual accounting exercise**, not observed ARS/TRY borrowing, realised profit, an estimated liquidation probability or a protocol-solvency test. The repository name preserves its historical GitHub URL; the revised paper title correctly names the measured *FX depreciation*.

## Findings and boundaries

| Item | ARS | TRY |
|---|---:|---:|
| Selected clean, repaid spells with FX coverage | 7,105 | 7,105 |
| Median observed spell duration | 6.95 days | 6.95 days |
| Median *hypothetical* net benefit over observed durations, daily reference FX | -2.86% | -4.30% |
| Median *hypothetical* net benefit over observed durations, monthly OECD/FRED FX | -3.00% | -4.14% |
| Positive share over observed durations, daily reference FX | 9.85% | 15.57% |
| Median *hypothetical* net benefit at fixed 12 months | 2.67% | 6.59% |
| Same selected clean-spell starts at an imposed 12 months | 0.56% | -4.70% |
| Median *hypothetical* net benefit at fixed 24 months | 25.58% | 37.19% |
| First-draw-per-urn median at fixed 12 months | 0.86% | -4.54% |
| Largest 1% of draws: share of signed 12-month net benefit | 72.49% | 66.85% |
| Equal-vault median at fixed 12 months | 1.86% | -0.43% |
| Leave-one-quarter-out 12-month event-median range | 1.52% to 4.62% | -0.80% to 26.29% |
| Matched DAI: share for which stipulated LCU route is cheaper | 30.08% | 31.78% |

The raw selection contains **130,742 draw events** in **16,846 urns**, not 130,742 independent borrowers. We use DAI draw sizes and dates as a transparent *structural analog* for hypothetical LCU debts, without claiming that real ARS/TRY borrowers would choose the same sizes or dates. The clean repaid spells are a selected subset: 7,947 candidate spells lose 136 with nonpositive durations and 706 starting before 2020, with no further FX-coverage exclusion. Their median principal is USD 1,500 versus USD 4,792 for all draws, and 74.17% versus 56.07% opened in 2020. Their reconstructed durations are used for *hypothetical* local-currency financing outcomes. **57.21%** of their entry/exit pairs are in the same calendar month: monthly matching forces zero FX movement for those pairs. Archived BCRA ARS/USD and ECB cross-derived TRY/USD daily references are used for observed-duration results; a same-source monthly mean and the original OECD/FRED monthly data are separately compared on the same spells. Fixed 12- and 24-month holding periods use archived monthly OECD/FRED FX and are imposed scenarios. The same-start 12-month comparison shows that the difference from full-sample fixed horizons also reflects selection and origination months; it cannot be attributed to duration alone. Neither daily reference nor monthly average establishes an executable rate, particularly for ARS.

The **20% effective annual borrowing rate is a round illustrative scenario**, not an observed peso/lira lending rate. The selected daily-FX medians are negative for both currencies at 5%, 20% and 40%; [the full rate grid](results/observed_daily_rate_sensitivity.csv) and [the frequency/source comparison](results/observed_fx_frequency_comparison.csv) give exact counts, medians and positive shares. A [strictly earlier published-date check](results/prior_quote_sensitivity.csv) leaves the selected medians negative. No validated parallel ARS price is supplied; the [relative access-rate wedge grid](results/illustrative_ars_premium_sensitivity.csv) is algebraic and **not an observed rate history**. The [gas and conversion grid](results/gas_conversion_sensitivity.csv) similarly changes assumptions rather than measuring real quotes.

The 6.95-day value is the selected repaid-spell median, not an all-draw survival statistic. A deterministic audit of 44 short spells against complete Vat logs found no changed opening or repayment transaction within their reconstructed intervals. With common follow-up, the 365-day Kaplan–Meier median is 8.98 days and the equal-entry-quarter repaid-only median is 8.41 days. The substantive short-duration finding survives, but the exact 6.95-day value is selection-dependent.

The earlier risk-adjusted liquidation medians are **withdrawn**. Voluntary repayment is the primary estimand. The borrower cash-flow code has mutually exclusive voluntary repayment and collateral-sale branches; liquidation has no estimated probability and is not averaged into the headline results.

## Reproduce

Requires Python with pandas, numpy, matplotlib and xlrd (pinned in requirements.txt). From the repository root:

    python -m pip install -r requirements.txt
    bash run_all.sh

This runs the borrower-accounting, daily-quote, cohort, vault-weighting, break-even and matched-DAI checks; rebuilds the CSV results, generated LaTeX tables and four figures; and builds the PDFs when LaTeX and Pandoc are installed. The frozen on-chain validation output is tracked. Set `RUN_ONCHAIN_VALIDATION=1` to refresh it from a public Ethereum RPC endpoint. To start from the original external MakerDAO trace archive, obtain it using [the documented source pointer and SHA-256](documentation/SOURCES.md), then run:

    bash run_all.sh /path/to/Data_July_2023.zip

The included processed draw and lifecycle files allow reproduction without downloading the large raw archive. Each event retains an urn identifier and a transaction hash. Dates, rates, and amounts are described in the manuscript; only clean repaid spells contribute to the observed-duration check. The cost assumptions are a 20% **effective annual** LCU rate, a 0.5% upfront fee paid outside the loan, 0.3% conversion friction at each voluntary entry/exit, and USD 20 opening plus USD 20 voluntary closing gas. These are scenarios, not observed LCU protocol prices.

## Files

- analysis/borrower_cashflows.py: conditional borrower and issuer sale accounting.
- analysis/reproduce_analysis.py: baseline empirical summaries, tables and charts.
- analysis/extended_robustness.py: selection, same-start comparisons, prior-date quotes, cost and illustrative ARS-wedge scenarios, and additive cash-flow reconciliation.
- analysis/daily_fx.py: archived BCRA/ECB reference parsing, ECB cross-rate and as-of calendar matching.
- analysis/reviewer_robustness.py: common follow-up, equal-vault, quarter/size exclusions, break-even rates and matched DAI.
- analysis/onchain_validation.py: deterministic complete-Vat-log endpoint audit.
- tests/test_daily_fx.py: verifies nonfuture quote matching and distinct within-month reference observations.
- tests/test_borrower_cashflows.py: mutually exclusive route and conservation examples.
- results/main_summary.csv: observed-duration and fixed-horizon outcomes.
- results/urn_robustness.csv and results/urn_draw_counts.csv: dependence checks.
- results/large_event_concentration.csv and results/origination_month_concentration.csv: signed benefit contribution.
- results/position_size_sensitivity.csv and results/observed_duration_bands.csv: robustness.
- results/terminal_collateral_ratio_screen.csv: deterministic screen, not a liquidation estimate.
- results/fx_daily_reference.csv, observed_fx_frequency_comparison.csv and observed_daily_rate_sensitivity.csv: archived daily marks, matched-source comparison and rate grid.
- results/selected_spells_flow.csv, sample_comparison.csv and same_sample_horizon_comparison.csv: selection and comparable cohorts.
- results/cashflow_decomposition.csv, prior_quote_sensitivity.csv, gas_conversion_sensitivity.csv and illustrative_ars_premium_sensitivity.csv: component and assumption checks.
- results/common_followup_duration.csv and onchain_validation_sample.csv: censoring/cohort and complete-log endpoint checks.
- results/equal_vault_robustness.csv, leave_one_quarter_out.csv and largest_position_exclusions.csv: dependence and concentration stress tests.
- results/break_even_thresholds.csv and matched_dai_benchmark.csv: sign thresholds and same-spell comparator.
- documentation/RESULTS_VALIDATION.md: headline-to-output reconciliation.
- documentation/COLLEAGUE_COMMENTS_RESPONSE.md: four new comments and reproducible changes.
- documentation/ANNOTATED_MANUSCRIPT_RESPONSE.md: response to the annotated PDF and the collaborator's three overall comments.
- documentation/RESPONSE_TO_REVIEWER_ROUND2.md: point-by-point response to the eight new comments.
- manuscript/main.tex and manuscript/references.tex: article sources.

No unverified ARS parallel-market observations, deployed local-currency liabilities, reserve amounts or auction prices have been fabricated.
