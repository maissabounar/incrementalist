#!/usr/bin/env python3
"""Synthetic control for incrementality analysis when there's no clean control
group - only a donor pool of untreated units (markets, often) to build a
weighted comparison from.

This is a thin wrapper around `pysyncon` (https://github.com/sdfordham/pysyncon),
a maintained implementation of Abadie's synthetic control method, rather than a
home-grown optimizer: pysyncon's Nelder-Mead weight search is the standard the
academic literature uses, and its results are directly comparable to Meta's
GeoLift (R) and other SCM tools. This script's job is orchestration (sane CLI,
market data loading) plus the causal-inference judgment calls pysyncon leaves
to the caller: pre-period fit diagnostics, and a FAST donor-pool placebo test
for an effective p-value, since pysyncon's own conformal `confidence_interval`
is accurate but re-optimizes the weights dozens of times and can take several
minutes even on small datasets - too slow for routine use in this skill.

Runs Abadie-style placebo tests (re-fitting with each donor relabeled as
"treated" in turn) to turn the single pre/post gap into an effective p-value -
a synthetic control gap that's unremarkable compared to what you'd see on
units that were NEVER treated is not evidence of anything.

Input CSV: one row per (unit, date) with columns unit, date, metric.
"""
import argparse
import json
import sys

import matplotlib
matplotlib.use("Agg")  # headless: never try to open a GUI window from a CLI script
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pysyncon


def quality_score(rel_pre_rmspe: float, pseudo_p: float | None, n_placebo_candidates: int) -> tuple[float, list[str]]:
    """Deterministic, reproducible quality score (0-1) from this script's own checks.
    Two factors, each 0-1, averaged - then hard-capped at 0.2 if the placebo test was
    degenerate (<3 donors), since no amount of pre-period fit rescues an uninformative p-value:
      - pre-period fit, as RMSPE relative to the treated unit's own pre-period mean
      - the placebo-test effective p-value
    """
    reasons = []
    if rel_pre_rmspe < 0.05:
        fit_factor = 1.0
        reasons.append(f"pre-period fit tight ({rel_pre_rmspe*100:.1f}% relative RMSPE) (+)")
    elif rel_pre_rmspe < 0.15:
        fit_factor = 0.6
        reasons.append(f"pre-period fit moderate ({rel_pre_rmspe*100:.1f}% relative RMSPE) (~)")
    else:
        fit_factor = 0.2
        reasons.append(f"pre-period fit poor ({rel_pre_rmspe*100:.1f}% relative RMSPE) (-)")

    if pseudo_p is None:
        placebo_factor = 0.2
        reasons.append("placebo test could not be computed (-)")
    elif pseudo_p < 0.05:
        placebo_factor = 1.0
        reasons.append(f"placebo p-value strong ({pseudo_p:.3f}) (+)")
    elif pseudo_p < 0.15:
        placebo_factor = 0.6
        reasons.append(f"placebo p-value borderline ({pseudo_p:.3f}) (~)")
    else:
        placebo_factor = 0.2
        reasons.append(f"placebo p-value weak ({pseudo_p:.3f}) (-)")

    score = (fit_factor + placebo_factor) / 2
    if n_placebo_candidates < 3:
        score = min(score, 0.2)
        reasons.append(f"capped: only {n_placebo_candidates} donor(s), placebo test is degenerate (-)")

    return round(score, 2), reasons


def fit_scm(df: pd.DataFrame, treated: str, donor_pool: list[str], pre_times: list, post_times: list):
    """Fit a synthetic control for `treated` against `donor_pool` and return
    (weights, pre-period MSPE, ATT dict with 'att' and 'se' over post_times, the fitted
    Synth object itself - callers that don't need to plot can just ignore the 4th value)."""
    special_predictors = [("metric", [t], "mean") for t in pre_times]
    dataprep = pysyncon.Dataprep(
        foo=df,
        predictors=["metric"],
        predictors_op="mean",
        dependent="metric",
        unit_variable="unit",
        time_variable="t",
        treatment_identifier=treated,
        controls_identifier=donor_pool,
        time_predictors_prior=pre_times,
        time_optimize_ssr=pre_times,
        special_predictors=special_predictors,
    )
    synth = pysyncon.Synth()
    synth.fit(dataprep=dataprep)
    pre_mspe = synth.mspe()
    att = synth.att(time_period=post_times)
    return synth.weights(round=4), pre_mspe, att, synth


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True)
    ap.add_argument("--unit-col", default="unit")
    ap.add_argument("--date-col", default="date")
    ap.add_argument("--metric-col", default="metric")
    ap.add_argument("--treated-unit", required=True)
    ap.add_argument("--treatment-date", required=True)
    ap.add_argument("--donor-units", help="Comma-separated list of donor unit ids. Default: every other unit in the data.")
    ap.add_argument("--max-placebo-units", type=int, default=15,
                     help="Cap on how many donors to run the placebo test on (each placebo refit costs ~1-2s). Default 15.")
    ap.add_argument("--metric-name", help="Human label for the metric (e.g. 'signups', 'revenue') to carry into "
                                           "--json-out for ledger logging. Defaults to --metric-col's value.")
    ap.add_argument("--json-out", help="Also write a machine-readable JSON result to this file path, for "
                                        "'ledger.py add --from-json <path>' to consume without hand-transcribing "
                                        "numbers. The human-readable report above still prints as normal.")
    ap.add_argument("--plot-out", help="Save the standard actual-vs-synthetic trajectory chart (the one every "
                                        "synthetic-control paper uses) as a PNG at this path, for sharing with "
                                        "stakeholders who want a picture, not a wall of numbers.")
    args = ap.parse_args()

    raw = pd.read_csv(args.data)
    raw[args.date_col] = pd.to_datetime(raw[args.date_col])
    all_dates = sorted(raw[args.date_col].unique())
    date_to_t = {d: i for i, d in enumerate(all_dates)}
    df = pd.DataFrame({
        "unit": raw[args.unit_col],
        "t": raw[args.date_col].map(date_to_t),
        "metric": raw[args.metric_col],
    })

    if args.treated_unit not in df["unit"].unique():
        print(f"ERROR: treated unit '{args.treated_unit}' not found in data.", file=sys.stderr)
        return 1

    donor_pool = [u for u in df["unit"].unique() if u != args.treated_unit]
    if args.donor_units:
        requested = [d.strip() for d in args.donor_units.split(",")]
        missing = set(requested) - set(donor_pool)
        if missing:
            print(f"ERROR: requested donor units not found: {missing}", file=sys.stderr)
            return 1
        donor_pool = requested

    treat_date = pd.to_datetime(args.treatment_date)
    pre_times = [date_to_t[d] for d in all_dates if d < treat_date]
    post_times = [date_to_t[d] for d in all_dates if d >= treat_date]

    if len(pre_times) < 5:
        print(f"WARNING: only {len(pre_times)} pre-treatment periods. Synthetic control needs a reasonably long,")
        print("stable pre-period to find donor weights that actually generalize - results below are low-confidence.")
        print()

    weights, pre_mspe, att, synth = fit_scm(df, args.treated_unit, donor_pool, pre_times, post_times)

    print(f"=== Synthetic control for '{args.treated_unit}' (via pysyncon) ===")
    print(f"Donor pool ({len(donor_pool)} units): {', '.join(donor_pool)}")
    print()
    print("Donor weights (only units with weight > 1% shown):")
    for unit, weight in weights.sort_values(ascending=False).items():
        if weight > 0.01:
            print(f"  {unit:>20s}: {weight:.3f}")
    print()
    treated_mean_pre = df[(df["unit"] == args.treated_unit) & (df["t"].isin(pre_times))]["metric"].mean()
    print(f"Pre-period fit (MSPE): {pre_mspe:.4g} (treated unit's own pre-period mean is {treated_mean_pre:.4g},")
    print("  for scale) <- a poor fit here means the donor pool can't replicate this unit, and the")
    print("  post-period gap below is not a reliable effect estimate no matter how large it looks.")
    print()

    gap = att["att"]
    gap_se = att["se"]
    rel_gap = gap / treated_mean_pre if treated_mean_pre else float("nan")
    print(f"Average post-treatment gap (actual - synthetic): {gap:.4g}  (SE across post-period weeks: {gap_se:.4g})")
    print(f"  Relative to treated unit's own pre-period baseline: {rel_gap * 100:.1f}%")
    print("  NOTE: this SE describes week-to-week variability of the gap WITHIN the post-period, not a")
    print("  significance test against chance - synthetic control has no second treated unit to compare")
    print("  against, which is exactly why the placebo test below (not this SE) is the real inferential check.")
    print()

    # --- Placebo test: relabel each donor as "treated" in turn --------------
    placebo_candidates = donor_pool[: args.max_placebo_units]
    if len(donor_pool) > args.max_placebo_units:
        print(f"Running placebo tests on {len(placebo_candidates)} of {len(donor_pool)} donors "
              f"(capped by --max-placebo-units; raise it for a more thorough p-value at the cost of runtime)...")
    else:
        print(f"Running placebo tests on all {len(placebo_candidates)} donors...")

    # Abadie's post/pre fit-ratio: squared post-period gap over pre-period MSPE, used to rank how
    # extreme the treated unit's break is relative to how well its synthetic control fit beforehand.
    treated_ratio = (gap ** 2) / max(pre_mspe, 1e-12)

    placebo_ratios = []
    for placebo_unit in placebo_candidates:
        p_donor_pool = [d for d in donor_pool if d != placebo_unit] + [args.treated_unit]
        try:
            _, p_pre_mspe, p_att, _ = fit_scm(df, placebo_unit, p_donor_pool, pre_times, post_times)
            p_ratio = (p_att["att"] ** 2) / max(p_pre_mspe, 1e-12)
            if np.isfinite(p_ratio):
                placebo_ratios.append(p_ratio)
        except Exception:
            continue

    if len(placebo_candidates) < 3:
        print(f"  NOTE: with only {len(placebo_candidates)} donor(s) available, the placebo test is")
        print("  mathematically degenerate (with a single donor, swapping which unit is 'treated' gives")
        print("  the exact same ratio by symmetry) -- any p-value below is not real evidence either way,")
        print("  just an artifact of too few units. Treat this whole analysis as a single illustrative")
        print("  pair, and get more markets before trusting any synthetic-control result from it.")
        print()

    pseudo_p = None
    if placebo_ratios:
        n_as_extreme = sum(1 for r in placebo_ratios if r >= treated_ratio)
        pseudo_p = (1 + n_as_extreme) / (1 + len(placebo_ratios))
        print(f"  Treated unit's post-gap^2 / pre-MSPE ratio: {treated_ratio:.3g}")
        print(f"  Placebo ratios (n={len(placebo_ratios)}): median={np.median(placebo_ratios):.3g}, "
              f"max={np.max(placebo_ratios):.3g}")
        print(f"  Effective p-value (fraction of placebos at least as extreme): {pseudo_p:.3f}")
        if pseudo_p < 0.10:
            print("  -> The treated unit's post-period divergence is unusual compared to units that were")
            print("     never treated. This supports treating the gap above as a real effect.")
        else:
            print("  -> Units that were NEVER treated show a comparably large post-period divergence by")
            print("     chance. Do not report the gap above as a confirmed effect without a better donor")
            print("     pool, a longer pre-period, or a corroborating method (diff-in-diff, geo test).")
    else:
        print("  Could not compute placebo ratios (donor pool too small). Treat the result as unverified.")

    print()
    print("For a slower but more rigorous confidence interval (conformal inference, can take several minutes),")
    print("use pysyncon directly: Synth.confidence_interval(alpha, time_periods=<post_times>, tol=..., ...).")
    print("This script skips it by default to stay usable in an interactive session.")

    rel_pre_rmspe = (pre_mspe ** 0.5) / treated_mean_pre if treated_mean_pre else float("inf")
    score, reasons = quality_score(rel_pre_rmspe, pseudo_p, len(placebo_candidates))
    print()
    print(f"Suggested quality score (deterministic, from this script's own checks only): {score}")
    for r in reasons:
        print(f"  - {r}")
    print("This does NOT account for external pitfalls (concurrent promotions, novelty effects, etc.) -")
    print("adjust it down with judgment via 'ledger.py add --quality-score' if those apply here.")

    if args.json_out:
        result = {
            "script": "synthetic_control.py",
            "method": "synthetic-control",
            "metric": args.metric_name or args.metric_col,
            "n_units_per_group": len(placebo_candidates),
            "point_estimate_pct": round(float(rel_gap), 6),
            "pre_period_relative_rmspe": round(float(rel_pre_rmspe), 6),
            "placebo_pseudo_p_value": round(float(pseudo_p), 6) if pseudo_p is not None else None,
            "suggested_quality_score": score,
            "quality_reasons": reasons,
        }
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        print()
        print(f"Machine-readable result written to {args.json_out}")

    if args.plot_out:
        # path_plot defaults to only the optimization window (the pre-period) if time_period
        # isn't given explicitly - pass the full range or the post-period (the whole point of
        # the chart) silently never appears.
        fig, ax = synth.path_plot(time_period=pre_times + post_times, treatment_time=post_times[0])
        ax.set_title(f"{args.treated_unit}: actual vs. synthetic control")
        ax.set_ylabel(args.metric_name or args.metric_col)
        fig.savefig(args.plot_out, dpi=150, bbox_inches="tight")
        plt.close(fig)
        print()
        print(f"Plot written to {args.plot_out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
