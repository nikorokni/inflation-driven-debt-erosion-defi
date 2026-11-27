#!/usr/bin/env python3
"""Reviewer-requested cohort, dependence, break-even, and DAI checks.

The module uses only tracked lifecycle, draw, and FX files.  It deliberately
keeps the voluntary-repayment estimand separate from liquidation accounting.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from daily_fx import load_daily_references
from reproduce_analysis import (CURRENCIES, fixed_frame, fx_lookup, load_fx,
                                observed_fx_comparison, prepare_lifecycles,
                                tex_tabular, with_cashflows)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results"
TABLES = ROOT / "tables"
FOLLOW_UP_DAYS = (90, 180, 365)


def kaplan_meier_median(durations: np.ndarray, events: np.ndarray) -> float:
    """Return the first time the product-limit survival estimate is <= 0.5."""
    order = np.argsort(durations, kind="mergesort")
    t = np.asarray(durations, dtype=float)[order]
    e = np.asarray(events, dtype=bool)[order]
    survival = 1.0
    at_risk = len(t)
    for value in np.unique(t):
        mask = t == value
        deaths = int(e[mask].sum())
        removed = int(mask.sum())
        if deaths:
            survival *= 1.0 - deaths / at_risk
            if survival <= 0.5:
                return float(value)
        at_risk -= removed
    return float("nan")


def weighted_median(values: pd.Series, weights: pd.Series) -> float:
    order = np.argsort(values.to_numpy(), kind="mergesort")
    v = values.to_numpy(dtype=float)[order]
    w = weights.to_numpy(dtype=float)[order]
    return float(v[np.searchsorted(np.cumsum(w), w.sum() / 2, side="left")])


def common_followup(lifecycles: pd.DataFrame) -> pd.DataFrame:
    """Compare entry cohorts under equal administrative follow-up windows.

    Liquidations are excluded because they are a distinct competing outcome,
    not voluntary repayments. Active positions are right-censored.
    """
    frame = lifecycles.copy()
    frame["start_dt"] = pd.to_datetime(frame.start_timestamp, utc=True)
    frame["end_dt"] = pd.to_datetime(frame.end_timestamp, utc=True, errors="coerce")
    cutoff = frame.end_dt.max()
    eligible = (
        frame.positive_draw_count.eq(1)
        & frame.start_dai.ge(1)
        & frame.liquidation_count.eq(0)
        & frame.fork_count.eq(0)
        & ~frame.reconstruction_anomaly.astype(bool)
        & frame.status.isin(["repaid", "active_at_sample_end"])
        & frame.start_dt.ge(pd.Timestamp("2020-01-01", tz="UTC"))
    )
    frame = frame.loc[eligible].copy()
    frame["quarter"] = frame.start_dt.dt.tz_convert(None).dt.to_period("Q")
    rows: list[dict] = []
    for horizon in FOLLOW_UP_DAYS:
        last_start = cutoff - pd.Timedelta(days=horizon)
        # Retain only complete origination quarters, not a partial last quarter.
        last_complete = last_start.tz_convert(None).to_period("Q") - 1
        part = frame[frame.quarter <= last_complete].copy()
        administrative_end = part.start_dt + pd.to_timedelta(horizon, unit="D")
        repaid = part.status.eq("repaid") & part.end_dt.le(administrative_end)
        observed_end = part.end_dt.where(part.end_dt.notna(), cutoff)
        observed_end = pd.concat([observed_end, administrative_end], axis=1).min(axis=1)
        follow = (observed_end - part.start_dt).dt.total_seconds() / 86400
        repaid_days = part.loc[repaid, "duration_days"]
        # Each entry cohort receives equal total weight; censoring is handled by
        # the KM estimate and this second statistic remains explicitly repaid-only.
        q_counts = part.groupby("quarter").size()
        q_weights = part.loc[repaid, "quarter"].map(lambda q: 1 / q_counts[q])
        rows.append({
            "followup_days": horizon,
            "first_quarter": str(part.quarter.min()),
            "last_quarter": str(part.quarter.max()),
            "n_entries": len(part),
            "voluntary_repayments": int(repaid.sum()),
            "km_median_days": kaplan_meier_median(follow.to_numpy(), repaid.to_numpy()),
            "repaid_only_median_days": float(repaid_days.median()),
            "equal_quarter_repaid_median_days": weighted_median(repaid_days, q_weights),
        })
    return pd.DataFrame(rows)


def unit_summary(frame: pd.DataFrame, currency: str, sample: str) -> dict:
    urn = frame.groupby("urn", as_index=False).agg(
        principal_usd=("borrowed_dai", "sum"), net_usd=("net_usd", "sum"))
    urn["net_pct"] = 100 * urn.net_usd / urn.principal_usd
    return {
        "currency": currency,
        "sample": sample,
        "events": len(frame),
        "vaults": len(urn),
        "event_median_net_pct": float(frame.net_pct.median()),
        "equal_vault_median_net_pct": float(urn.net_pct.median()),
        "equal_vault_mean_net_pct": float(urn.net_pct.mean()),
        "principal_weighted_net_pct": float(100 * frame.net_usd.sum() / frame.borrowed_dai.sum()),
    }


def quarter_and_size_checks(frame: pd.DataFrame, currency: str, sample: str
                            ) -> tuple[pd.DataFrame, pd.DataFrame]:
    work = frame.copy()
    dates = pd.to_datetime(work["timestamp"], utc=True)
    work["origination_quarter"] = dates.dt.tz_convert(None).dt.to_period("Q")
    quarter_rows = []
    for quarter in sorted(work.origination_quarter.unique()):
        part = work[work.origination_quarter != quarter]
        quarter_rows.append({**unit_summary(part, currency, sample),
                             "omitted_quarter": str(quarter)})
    ranked = work.sort_values(["borrowed_dai", "timestamp"], ascending=[False, True])
    rules = [("None", 0), ("Largest 1", 1), ("Largest 10", 10),
             ("Largest 1%", int(np.ceil(.01 * len(work))))]
    size_rows = []
    for label, number in rules:
        part = ranked.iloc[number:].copy()
        size_rows.append({**unit_summary(part, currency, sample),
                          "excluded_largest": label,
                          "excluded_events": number})
    return pd.DataFrame(quarter_rows), pd.DataFrame(size_rows)


def break_even(frame: pd.DataFrame, currency: str, sample: str,
               years: np.ndarray | float) -> dict:
    p = frame.borrowed_dai.to_numpy(dtype=float)
    e0 = frame.fx_start.to_numpy(dtype=float)
    et = frame.fx_close.to_numpy(dtype=float)
    t = np.broadcast_to(np.asarray(years, dtype=float), p.shape)
    available = p * (1 - .005 - .003) - 40.0
    base = 1.003 * p * e0 / et
    valid = (available > 0) & (t > 0)
    log_factor = np.log(available[valid] / base[valid]) / t[valid]
    annual_rate = np.expm1(np.clip(log_factor, -700, 700)) * 100
    debt_at_20 = p * e0 / et * np.power(1.20, t)
    spread_be = (p * (1 - .005) - 40 - debt_at_20) / (p + debt_at_20) * 100
    return {
        "currency": currency,
        "sample": sample,
        "n": len(frame),
        "valid_rate_thresholds": int(valid.sum()),
        "median_break_even_annual_rate_pct": float(np.median(annual_rate)),
        "p25_break_even_annual_rate_pct": float(np.percentile(annual_rate, 25)),
        "p75_break_even_annual_rate_pct": float(np.percentile(annual_rate, 75)),
        "share_break_even_rate_at_least_20pct": float(100 * np.sum(annual_rate >= 20) / len(frame)),
        "median_max_conversion_each_way_pct": float(np.median(spread_be)),
        "share_nonnegative_conversion_allowance_pct": float(100 * np.mean(spread_be >= 0)),
    }


def matched_dai(frame: pd.DataFrame, currency: str) -> dict:
    p = frame.borrowed_dai.to_numpy(dtype=float)
    actual = frame.total_repaid_or_liquidated_dai.to_numpy(dtype=float)
    # Shared opening/closing gas is excluded from both sides. Actual DAI
    # repayment embeds the realised stability-fee accrual in the trace.
    lcu_outflow = (.005 * p + .003 * p + frame.debt_usd.to_numpy()
                   + .003 * frame.debt_usd.to_numpy())
    advantage = actual - lcu_outflow
    return {
        "currency": currency,
        "n": len(frame),
        "median_actual_dai_cost_pct": float(np.median(100 * (actual / p - 1))),
        "p95_actual_dai_cost_pct": float(np.percentile(100 * (actual / p - 1), 95)),
        "median_lcu_cost_ex_shared_gas_pct": float(np.median(100 * (lcu_outflow / p - 1))),
        "median_lcu_advantage_vs_matched_dai_pct": float(np.median(100 * advantage / p)),
        "share_lcu_cheaper_than_matched_dai_pct": float(100 * np.mean(advantage > 0)),
    }


def run() -> None:
    OUT.mkdir(exist_ok=True)
    TABLES.mkdir(exist_ok=True)
    draws = pd.read_csv(ROOT / "data/processed/makerdao_eth_a_draw_events_analysis.csv", low_memory=False)
    lifecycles = pd.read_csv(ROOT / "data/processed/makerdao_eth_a_lifecycles.csv", low_memory=False)
    monthly = load_fx({"ARS": ROOT / "data/raw_fx/ars_usd_fred.csv",
                       "TRY": ROOT / "data/raw_fx/try_usd_fred.csv"})
    daily = load_daily_references(ROOT / "data/raw_fx/bcra_com3500.xls",
                                  ROOT / "data/raw_fx/ecb_eurofxref_hist.zip")

    follow = common_followup(lifecycles)
    follow.to_csv(OUT / "common_followup_duration.csv", index=False)
    unit_rows, quarter_parts, size_parts, be_rows, dai_rows = [], [], [], [], []
    for currency in CURRENCIES:
        lookup = fx_lookup(monthly, currency)
        selected_monthly = prepare_lifecycles(lifecycles, lookup)
        observed, _, _, _ = observed_fx_comparison(selected_monthly, daily, currency)
        fixed = with_cashflows(fixed_frame(draws, lookup, 12), 1)
        for sample, frame, years in [
            ("Observed clean spells", observed, observed.duration_days.to_numpy() / 365.25),
            ("All draws; imposed 12m", fixed, 1.0),
        ]:
            unit_rows.append(unit_summary(frame, currency, sample))
            q, s = quarter_and_size_checks(frame, currency, sample)
            quarter_parts.append(q)
            size_parts.append(s)
            be_rows.append(break_even(frame, currency, sample, years))
        dai_rows.append(matched_dai(observed, currency))

    units = pd.DataFrame(unit_rows)
    quarters = pd.concat(quarter_parts, ignore_index=True)
    sizes = pd.concat(size_parts, ignore_index=True)
    breakeven = pd.DataFrame(be_rows)
    dai = pd.DataFrame(dai_rows)
    units.to_csv(OUT / "equal_vault_robustness.csv", index=False)
    quarters.to_csv(OUT / "leave_one_quarter_out.csv", index=False)
    sizes.to_csv(OUT / "largest_position_exclusions.csv", index=False)
    breakeven.to_csv(OUT / "break_even_thresholds.csv", index=False)
    dai.to_csv(OUT / "matched_dai_benchmark.csv", index=False)

    q_summary = quarters.groupby(["currency", "sample"], as_index=False).agg(
        min_event_median=("event_median_net_pct", "min"),
        max_event_median=("event_median_net_pct", "max"),
        min_vault_median=("equal_vault_median_net_pct", "min"),
        max_vault_median=("equal_vault_median_net_pct", "max"))
    q_summary.to_csv(OUT / "leave_one_quarter_summary.csv", index=False)

    tex_tabular(TABLES / "common_followup.tex",
                ["Follow-up", "Cohorts", "$N$", "Repaid", "KM median", "Equal-quarter median"],
                [[f"{r.followup_days:.0f} days", f"{r.first_quarter}--{r.last_quarter}",
                  f"{int(r.n_entries):,}", f"{int(r.voluntary_repayments):,}",
                  f"{r.km_median_days:.2f}", f"{r.equal_quarter_repaid_median_days:.2f}"]
                 for r in follow.itertuples()], "llrrrr")
    tex_tabular(TABLES / "vault_robustness.tex",
                ["FX", "Sample", "Event median", "Vault median", "Vault mean", "Weighted"],
                [[r.currency, r.sample, f"{r.event_median_net_pct:.2f}",
                  f"{r.equal_vault_median_net_pct:.2f}", f"{r.equal_vault_mean_net_pct:.2f}",
                  f"{r.principal_weighted_net_pct:.2f}"] for r in units.itertuples()], "llrrrr")
    tex_tabular(TABLES / "quarter_robustness.tex",
                ["FX", "Sample", "Event range", "Vault range"],
                [[r.currency, r.sample,
                  f"[{r.min_event_median:.2f}, {r.max_event_median:.2f}]",
                  f"[{r.min_vault_median:.2f}, {r.max_vault_median:.2f}]"
                  ] for r in q_summary.itertuples()], "llrr")
    shown_size = sizes[sizes.excluded_largest.isin(["None", "Largest 10", "Largest 1%"])]
    tex_tabular(TABLES / "largest_exclusions.tex",
                ["FX", "Sample", "Exclusion", "Event median", "Vault median", "Weighted"],
                [[r.currency, r.sample, r.excluded_largest, f"{r.event_median_net_pct:.2f}",
                  f"{r.equal_vault_median_net_pct:.2f}", f"{r.principal_weighted_net_pct:.2f}"]
                 for r in shown_size.itertuples()], "lllrrr")
    tex_tabular(TABLES / "break_even.tex",
                ["FX", "Sample", "Rate P25", "Rate median", "Rate P75", r"20\% feasible"],
                [[r.currency, r.sample, f"{r.p25_break_even_annual_rate_pct:.1f}",
                  f"{r.median_break_even_annual_rate_pct:.1f}",
                  f"{r.p75_break_even_annual_rate_pct:.1f}",
                  f"{r.share_break_even_rate_at_least_20pct:.1f}"] for r in breakeven.itertuples()],
                "llrrrr")
    tex_tabular(TABLES / "matched_dai.tex",
                ["FX", "$N$", "DAI cost", "LCU cost", "LCU--DAI", "LCU cheaper"],
                [[r.currency, f"{int(r.n):,}", f"{r.median_actual_dai_cost_pct:.2f}",
                  f"{r.median_lcu_cost_ex_shared_gas_pct:.2f}",
                  f"{r.median_lcu_advantage_vs_matched_dai_pct:.2f}",
                  f"{r.share_lcu_cheaper_than_matched_dai_pct:.2f}"] for r in dai.itertuples()],
                "lrrrrr")
    print("Reviewer-requested robustness tables generated")


if __name__ == "__main__":
    run()
