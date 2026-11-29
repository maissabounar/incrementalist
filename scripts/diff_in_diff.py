#!/usr/bin/env python3
"""Difference-in-differences estimator for marketing incrementality analysis.

ALWAYS checks the pre-period parallel-trends assumption before reporting
the treatment effect, because a DiD estimate is not trustworthy when the
test and control groups were already trending apart before treatment  - 
that's the single most common way DiD gets misused in marketing measurement.

Input CSV must have one row per (unit, date) with columns for:
  unit   - market / user / panel id
  date   - any pandas-parseable date
  group  - "test" or "control"
  metric - the outcome (e.g. revenue, conversions, orders)
"""
import argparse
import json
import sys

import matplotlib
matplotlib.use("Agg")  # headless: never try to open a GUI window from a CLI script
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf


def quality_score(pre_trends_pass: bool | None, n_units: int) -> tuple[float, list[str]]:
    """Deterministic, reproducible quality score (0-1) from this script's own checks -
    not a number someone types from memory. Two factors, each 0-1, averaged:
      - did the parallel-trends check pass (0.2 if it failed or couldn't be checked, 1.0 if it passed)
      - were there enough units for clustered SEs to mean anything (0.3 if <6 units, 1.0 otherwise)
    This does NOT know about effect-vs-MDE or external pitfalls (concurrent promos, etc.) - it's a
    floor based on what this script itself verified, meant to be combined with judgment, not replace it.
    """
    reasons = []
    if pre_trends_pass is True:
        trends_factor = 1.0
        reasons.append("parallel-trends check passed (+)")
    elif pre_trends_pass is False:
        trends_factor = 0.2
        reasons.append("parallel-trends check FAILED (-)")
    else:
        trends_factor = 0.2
        reasons.append("parallel-trends check could not be run, too little pre-period data (-)")

    if n_units < 6:
        units_factor = 0.3
        reasons.append(f"only {n_units} units, cluster-robust SEs unreliable (-)")
    else:
        units_factor = 1.0
        reasons.append(f"{n_units} units, enough for cluster-robust SEs (+)")

    return round((trends_factor + units_factor) / 2, 2), reasons


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="Path to CSV.")
    ap.add_argument("--unit-col", default="unit")
    ap.add_argument("--date-col", default="date")
    ap.add_argument("--group-col", default="group", help="Column with values 'test'/'control'.")
    ap.add_argument("--metric-col", default="metric")
    ap.add_argument("--metric-name", help="Human label for the metric (e.g. 'signups', 'revenue') to carry into --json "
                                           "output for ledger logging. Defaults to --metric-col's value.")
    ap.add_argument("--treatment-date", required=True, help="Date treatment started (e.g. 2026-03-01). Rows on/after this date are 'post'.")
    ap.add_argument("--unit-fixed-effects", action="store_true",
                     help="Include unit fixed effects (dummy per unit). Recommended when units have persistent level differences.")
    ap.add_argument("--json-out", help="Also write a machine-readable JSON result to this file path, for "
                                        "'ledger.py add --from-json <path>' to consume without hand-transcribing "
                                        "numbers. The human-readable report above still prints as normal.")
    ap.add_argument("--plot-out", help="Save a test-vs-control trend chart (with the treatment date marked) as a "
                                        "PNG at this path - the standard way to show whether pre-trends actually "
                                        "looked parallel, not just report a p-value for it.")
    args = ap.parse_args()

    df = pd.read_csv(args.data)
    df[args.date_col] = pd.to_datetime(df[args.date_col])
    treat_date = pd.to_datetime(args.treatment_date)

    dupe_mask = df.duplicated(subset=[args.unit_col, args.date_col], keep=False)
    if dupe_mask.any():
        n_dupes = int(dupe_mask.sum())
        examples = df.loc[dupe_mask, [args.unit_col, args.date_col]].drop_duplicates().head(5)
        print(f"ERROR: {n_dupes} rows share a (unit, date) pair with another row - a duplicate row would silently", file=sys.stderr)
        print("double-count that observation in the regression without any error or warning otherwise.", file=sys.stderr)
        print("Examples:", file=sys.stderr)
        for _, row in examples.iterrows():
            print(f"  {row[args.unit_col]!r} on {row[args.date_col].date()}", file=sys.stderr)
        return 1

    unknown_groups = set(df[args.group_col].unique()) - {"test", "control"}
    if unknown_groups:
        print(f"ERROR: --group-col must only contain 'test'/'control', found: {unknown_groups}", file=sys.stderr)
        return 1

    df["post"] = (df[args.date_col] >= treat_date).astype(int)
    df["is_test"] = (df[args.group_col] == "test").astype(int)
    df = df.rename(columns={args.metric_col: "y"})

    # --- Step 1: pre-period parallel-trends check ---------------------------
    pre = df[df["post"] == 0].copy()
    if pre[args.date_col].nunique() < 3:
        print("WARNING: fewer than 3 distinct pre-period dates  -  parallel-trends check is unreliable with this little pre-data.")
        trends_ok = None
    else:
        pre["t"] = (pre[args.date_col] - pre[args.date_col].min()).dt.days
        trend_model = smf.ols("y ~ t + is_test + t:is_test", data=pre).fit()
        interaction_p = trend_model.pvalues.get("t:is_test", np.nan)
        trends_ok = bool(interaction_p >= 0.10)  # cast off numpy.bool_: `is True`/`is False` below would
        # silently misclassify it otherwise, and json.dump() can't serialize it either
        print("=== Pre-period parallel-trends check ===")
        print(f"  interaction (t x is_test) p-value: {interaction_p:.4f}")
        if trends_ok:
            print("  PASS: no significant pre-trend divergence detected (p >= 0.10). DiD is on reasonably solid ground.")
        else:
            print("  *** FLAG ***: test and control were already trending apart BEFORE treatment (p < 0.10).")
            print("  The DiD estimate below may reflect pre-existing divergence, not the treatment effect.")
            print("  Consider: longer pre-period, better-matched control group, or synthetic control instead.")
        print()

    # --- Step 2: DiD estimate -----------------------------------------------
    formula = "y ~ post + is_test + post:is_test"
    if args.unit_fixed_effects:
        formula += f" + C({args.unit_col})"

    n_units = df[args.unit_col].nunique()
    few_clusters = n_units < 6
    if few_clusters:
        print(f"WARNING: only {n_units} distinct units in the data (e.g. a single test market vs. a single")
        print("  control market). Cluster-robust standard errors need enough clusters to estimate the")
        print("  between-unit variance at all -- with this few, they are undefined or wildly unstable, not")
        print("  just 'a bit noisy'. Falling back to heteroskedasticity-robust (HC1) standard errors below,")
        print("  but treat this whole result as a single illustrative pair, not a generalizable estimate:")
        print("  with 1 market per group there is no way to separate 'this control tracks the treated unit'")
        print("  from 'the treated unit is just different,' no matter what the p-value says.")
        print()
        model = smf.ols(formula, data=df).fit(cov_type="HC1")
    else:
        model = smf.ols(formula, data=df).fit(cov_type="cluster", cov_kwds={"groups": df[args.unit_col]})

    effect = model.params["post:is_test"]
    ci_low, ci_high = model.conf_int().loc["post:is_test"]
    pval = model.pvalues["post:is_test"]

    control_pre_mean = df[(df["post"] == 0) & (df["is_test"] == 0)]["y"].mean()
    effect_rel = effect / control_pre_mean if control_pre_mean else float("nan")

    print("=== Difference-in-differences estimate ===")
    print(f"  Treatment effect (absolute): {effect:.4g}   95% CI [{ci_low:.4g}, {ci_high:.4g}]")
    print(f"  Treatment effect (relative to control pre-period mean): {effect_rel * 100:.1f}%")
    print(f"  p-value: {pval:.4f}")
    print()
    if trends_ok is False:
        print("  NOTE: parallel-trends check above FAILED  -  treat this estimate as suggestive, not conclusive,")
        print("  until re-run with a better control group or cross-checked against synthetic control.")
    print("Remember: statistical significance alone isn't enough. Compare this effect size against")
    print("the test's minimum detectable effect (scripts/power_analysis.py) before calling it 'real'.")

    score, reasons = quality_score(trends_ok, n_units)
    print()
    print(f"Suggested quality score (deterministic, from this script's own checks only): {score}")
    for r in reasons:
        print(f"  - {r}")
    print("This does NOT account for external pitfalls (concurrent promotions, novelty effects, etc.) -")
    print("adjust it down with judgment via 'ledger.py add --quality-score' if those apply here.")

    if args.json_out:
        result = {
            "script": "diff_in_diff.py",
            "method": "diff-in-diff",
            "metric": args.metric_name or args.metric_col,
            "n_units_per_group": int(n_units),
            "point_estimate_pct": round(float(effect_rel), 6),
            "ci_low_pct": round(float(ci_low / control_pre_mean), 6) if control_pre_mean else None,
            "ci_high_pct": round(float(ci_high / control_pre_mean), 6) if control_pre_mean else None,
            "p_value": round(float(pval), 6),
            "pre_trends_pass": trends_ok,
            "few_clusters_fallback_used": few_clusters,
            "suggested_quality_score": score,
            "quality_reasons": reasons,
        }
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        print()
        print(f"Machine-readable result written to {args.json_out}")

    if args.plot_out:
        trend = df.groupby([args.date_col, "is_test"])["y"].mean().unstack("is_test")
        fig, ax = plt.subplots(figsize=(8, 5))
        if 0 in trend.columns:
            ax.plot(trend.index, trend[0], label="control", color="black", linestyle="dashed")
        if 1 in trend.columns:
            ax.plot(trend.index, trend[1], label="test", color="black")
        ax.axvline(treat_date, color="tab:blue", linestyle="dashed", linewidth=2)
        ax.set_ylabel(args.metric_name or args.metric_col)
        ax.set_title("Test vs. control: pre-period trends should track before the treatment line")
        ax.legend()
        ax.grid(True)
        fig.autofmt_xdate()
        fig.savefig(args.plot_out, dpi=150, bbox_inches="tight")
        plt.close(fig)
        print()
        print(f"Plot written to {args.plot_out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
