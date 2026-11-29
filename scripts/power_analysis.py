#!/usr/bin/env python3
"""Power / minimum-detectable-effect (MDE) calculator for incrementality tests.

Two modes, chosen by which argument you supply:
  --n-units given       -> solve for the MDE achievable with that sample.
  --target-mde given     -> solve for the sample size needed to detect that MDE.

Works for both continuous metrics (e.g. revenue per market-week) and
conversion-rate metrics (e.g. purchase rate per user), since marketing
incrementality tests use both depending on whether randomization is by
geography (continuous aggregate metric) or by user (binary conversion).
"""
import argparse
import json
import math
import sys

from scipy import stats


def z_scores(alpha: float, power: float) -> tuple[float, float]:
    z_alpha = stats.norm.ppf(1 - alpha / 2)
    z_power = stats.norm.ppf(power)
    return z_alpha, z_power


def mde_continuous(std: float, n_per_group: float, z_alpha: float, z_power: float) -> float:
    se = std * math.sqrt(2 / n_per_group)
    return (z_alpha + z_power) * se


def n_for_mde_continuous(std: float, mde_abs: float, z_alpha: float, z_power: float) -> float:
    return 2 * ((z_alpha + z_power) * std / mde_abs) ** 2


def mde_conversion(base_rate: float, n_per_group: float, z_alpha: float, z_power: float) -> float:
    p = base_rate
    se = math.sqrt(2 * p * (1 - p) / n_per_group)
    return (z_alpha + z_power) * se


def n_for_mde_conversion(base_rate: float, mde_abs: float, z_alpha: float, z_power: float) -> float:
    p = base_rate
    return 2 * p * (1 - p) * ((z_alpha + z_power) / mde_abs) ** 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--metric-type", choices=["continuous", "conversion"], default="continuous",
                     help="continuous: e.g. revenue/orders per market-week. conversion: binary per-user rate.")
    ap.add_argument("--baseline-mean", type=float, required=True,
                     help="Baseline average of the metric per unit (per market-week, or conversion rate as 0-1 for conversion type).")
    ap.add_argument("--baseline-std", type=float,
                     help="Standard deviation of the metric per unit. Required for continuous; ignored for conversion (derived from the rate).")
    ap.add_argument("--n-units", type=float,
                     help="Number of independent units PER GROUP available (markets, or users). Solves for achievable MDE.")
    ap.add_argument("--target-mde", type=float,
                     help="Target minimum detectable effect, as a fraction of baseline (e.g. 0.1 for 10%%). Solves for required n per group.")
    ap.add_argument("--duration-weeks", type=float, default=1.0,
                     help="Number of weeks the test runs. Only multiplies the effective sample when --n-units "
                          "counts markets/users that are INDEPENDENTLY RANDOMIZED EACH WEEK (e.g. a fresh holdout "
                          "sample drawn weekly). If --n-units instead counts a FIXED set of markets measured "
                          "repeatedly over those weeks (the normal geo-lift case), their weekly values are "
                          "serially correlated, not independent -- see the printed caveat below when this is >1.")
    ap.add_argument("--alpha", type=float, default=0.05, help="Two-sided significance level. Default 0.05.")
    ap.add_argument("--power", type=float, default=0.8, help="Target statistical power. Default 0.80.")
    ap.add_argument("--metric-name", help="Human label for the metric, to carry into --json-out for ledger logging.")
    ap.add_argument("--json-out", help="In --n-units mode, also write the MDE result to this file path, for "
                                        "'ledger.py add --from-json <path> --status planned' to consume.")
    args = ap.parse_args()

    if args.n_units is None and args.target_mde is None:
        ap.error("Provide either --n-units (to find achievable MDE) or --target-mde (to find required sample size).")
    if args.n_units is not None and args.target_mde is not None:
        ap.error("Provide only one of --n-units or --target-mde, not both.")
    if args.metric_type == "continuous" and args.baseline_std is None:
        ap.error("--baseline-std is required for --metric-type continuous.")

    # --- Input validation: every one of these silently produced a garbage or crashing
    # result (inf%, nan%, "0.0% MDE" implying perfect power, or a raw traceback) before
    # this check existed - better to refuse clearly than report a number that looks real.
    if not (0.0 < args.alpha < 1.0):
        ap.error(f"--alpha must be strictly between 0 and 1 (got {args.alpha}).")
    if not (0.0 < args.power < 1.0):
        ap.error(f"--power must be strictly between 0 and 1 (got {args.power}) - 1.0 would require infinite sample size.")
    if args.metric_type == "continuous":
        if args.baseline_mean <= 0:
            ap.error(f"--baseline-mean must be positive for --metric-type continuous (got {args.baseline_mean}) - "
                      "a zero or negative baseline makes a relative MDE meaningless.")
        if args.baseline_std <= 0:
            ap.error(f"--baseline-std must be positive (got {args.baseline_std}) - zero variance isn't a real "
                      "metric and would misleadingly report a 0% MDE (perfect detection of anything).")
    else:
        if not (0.0 < args.baseline_mean < 1.0):
            ap.error(f"--baseline-mean must be strictly between 0 and 1 for --metric-type conversion "
                      f"(got {args.baseline_mean}) - it's a rate, e.g. 0.05 for a 5% conversion rate.")
    if args.n_units is not None and args.n_units <= 0:
        ap.error(f"--n-units must be positive (got {args.n_units}).")
    if args.target_mde is not None and args.target_mde <= 0:
        ap.error(f"--target-mde must be positive (got {args.target_mde}) - it's a fraction of baseline, e.g. 0.1 for 10%.")
    if args.duration_weeks is not None and args.duration_weeks <= 0:
        ap.error(f"--duration-weeks must be positive (got {args.duration_weeks}).")

    z_alpha, z_power = z_scores(args.alpha, args.power)

    print(f"alpha={args.alpha} (two-sided), power={args.power}, metric_type={args.metric_type}")
    print(f"baseline_mean={args.baseline_mean}" + (f", baseline_std={args.baseline_std}" if args.baseline_std else ""))
    print("-" * 60)

    pooling_weeks = args.duration_weeks and args.duration_weeks != 1.0

    def mde_for(n_per_group):
        if args.metric_type == "continuous":
            return mde_continuous(args.baseline_std, n_per_group, z_alpha, z_power)
        return mde_conversion(args.baseline_mean, n_per_group, z_alpha, z_power)

    if args.n_units is not None:
        n_optimistic = args.n_units * args.duration_weeks
        mde_opt_rel = mde_for(n_optimistic) / args.baseline_mean
        mde_cons_rel = mde_for(args.n_units) / args.baseline_mean if pooling_weeks else mde_opt_rel

        if not pooling_weeks:
            print(f"Effective n per group: {n_optimistic:.1f}")
            print(f"Minimum detectable effect (relative to baseline): {mde_opt_rel * 100:.1f}%")
        else:
            print(f"If {args.n_units:.0f} markets' weekly values over {args.duration_weeks:.0f} weeks count as fully "
                  f"independent samples (n={n_optimistic:.0f}/group):")
            print(f"  MDE (optimistic, likely too good): {mde_opt_rel * 100:.1f}%")
            print(f"If instead the {args.duration_weeks:.0f} weeks of the SAME markets add no independent information "
                  f"(n={args.n_units:.0f}/group):")
            print(f"  MDE (conservative, treat as a floor): {mde_cons_rel * 100:.1f}%")
            print()
            print("CAVEAT: for a geo-lift test, --n-units markets are fixed and measured repeatedly, not re-randomized")
            print("each week, so their weekly values are serially correlated (a market that's running hot this week")
            print("tends to run hot next week too). The true achievable MDE sits somewhere between the two numbers")
            print("above, closer to the optimistic one the LESS autocorrelated your metric is week to week, and")
            print("closer to the conservative one the more it is. Don't quote the optimistic number as THE MDE to")
            print("stakeholders -- use the conservative one for commitments, and validate the real achieved precision")
            print("after the fact with synthetic_control.py's placebo test, which measures actual variance across")
            print("markets rather than assuming independence.")
        print()
        print("What this means: a TRUE effect smaller than the relative MDE will usually NOT come back statistically")
        print("significant, even though it's real. If your expected or hoped-for lift is smaller than this number,")
        print("either accept the risk of a false negative, or increase sample/duration before running.")

        if args.json_out:
            result = {
                "script": "power_analysis.py",
                "metric": args.metric_name,
                "n_units_per_group": args.n_units,
                "duration_weeks": args.duration_weeks,
                "mde_optimistic_pct": round(float(mde_opt_rel), 6),
                "mde_conservative_pct": round(float(mde_cons_rel), 6),
            }
            with open(args.json_out, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
            print()
            print(f"Machine-readable result written to {args.json_out}")
    else:
        mde_abs = args.target_mde * args.baseline_mean
        if args.metric_type == "continuous":
            n_per_group = n_for_mde_continuous(args.baseline_std, mde_abs, z_alpha, z_power)
        else:
            n_per_group = n_for_mde_conversion(args.baseline_mean, mde_abs, z_alpha, z_power)
        print(f"Target MDE: {args.target_mde * 100:.1f}% of baseline ({mde_abs:.4g} absolute)")
        print(f"Required n per group (as independent samples): {math.ceil(n_per_group)}")
        if pooling_weeks:
            print(f"  -> OPTIMISTIC reading: if {args.duration_weeks:.0f} weeks of the same markets count as independent, "
                  f"that's ~{math.ceil(n_per_group / args.duration_weeks)} markets per group.")
            print(f"  -> CONSERVATIVE reading: if those weeks add no independent information, you still need "
                  f"~{math.ceil(n_per_group)} markets per group regardless of duration.")
            print("     Use the conservative reading when deciding how many markets to commit to; see the")
            print("     autocorrelation caveat printed in --n-units mode for why.")
        print()
        print("What this means: to reliably detect a lift this small, you need at least this")
        print("many independent units per group (test and control each). If that's more markets")
        print("or users than you actually have, either run longer, accept a larger target MDE,")
        print("pool metrics across a coarser geography, or switch to a lower-variance metric.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
