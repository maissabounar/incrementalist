#!/usr/bin/env python3
"""Match candidate markets into test/control pairs for a geo-lift test.

Ranks markets by how well their historical trajectories track each other
(correlation over the overlapping pre-period) and by baseline volatility,
then greedily assembles the requested number of non-overlapping test/control
pairs from the best-matched candidates. Good pre-period matching is what
makes the post-test diff-in-diff or synthetic-control analysis trustworthy  - 
pairing markets that never moved together just adds noise you'll blame on
"the test" later.

Input CSV: one row per (market, date) with columns market, date, metric.
"""
import argparse
import json
import sys

import numpy as np
import pandas as pd


def quality_score(avg_r: float, frac_flagged: float, completeness_ratio: float) -> tuple[float, list[str]]:
    """Deterministic, reproducible quality score (0-1) for the market matching itself -
    not the eventual test's statistical result, which depends on power_analysis.py too.
    Two factors, each 0-1, averaged - then capped if fewer pairs were assembled than requested."""
    reasons = []
    if avg_r >= 0.7:
        r_factor = 1.0
        reasons.append(f"strong average pre-period correlation (r={avg_r:.2f}) (+)")
    elif avg_r >= 0.4:
        r_factor = 0.6
        reasons.append(f"moderate average pre-period correlation (r={avg_r:.2f}) (~)")
    else:
        r_factor = 0.2
        reasons.append(f"weak average pre-period correlation (r={avg_r:.2f}) (-)")

    if frac_flagged <= 0.0:
        flag_factor = 1.0
        reasons.append("no chosen pair flagged for volatility or adjacency (+)")
    elif frac_flagged <= 0.5:
        flag_factor = 0.6
        reasons.append(f"{frac_flagged*100:.0f}% of chosen pairs flagged for volatility/adjacency (~)")
    else:
        flag_factor = 0.2
        reasons.append(f"{frac_flagged*100:.0f}% of chosen pairs flagged for volatility/adjacency (-)")

    score = (r_factor + flag_factor) / 2
    if completeness_ratio < 1.0:
        score = min(score, 0.5)
        reasons.append(f"capped: only {completeness_ratio*100:.0f}% of requested pairs could be assembled (-)")

    return round(score, 2), reasons


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True)
    ap.add_argument("--market-col", default="market")
    ap.add_argument("--date-col", default="date")
    ap.add_argument("--metric-col", default="metric")
    ap.add_argument("--n-test", type=int, required=True, help="Number of test/control pairs to assemble.")
    ap.add_argument("--exclude", default="", help="Comma-separated market ids to exclude up front (e.g. already committed elsewhere).")
    ap.add_argument("--min-periods", type=int, default=8, help="Minimum overlapping history points required to trust a correlation. Default 8.")
    ap.add_argument("--adjacent-pairs", default="",
                     help="Comma-separated known-adjacent/overlapping-media market pairs as A:B,C:D  -  flags spillover risk if such a pair gets matched together.")
    ap.add_argument("--metric-name", help="Human label for the metric, to carry into --json-out for ledger logging.")
    ap.add_argument("--json-out", help="Also write a machine-readable JSON result to this file path, for "
                                        "'ledger.py add --from-json <path> --status planned' to consume.")
    args = ap.parse_args()

    df = pd.read_csv(args.data)
    df[args.date_col] = pd.to_datetime(df[args.date_col])

    dupe_mask = df.duplicated(subset=[args.market_col, args.date_col], keep=False)
    if dupe_mask.any():
        n_dupes = int(dupe_mask.sum())
        examples = df.loc[dupe_mask, [args.market_col, args.date_col]].drop_duplicates().head(5)
        print(f"ERROR: {n_dupes} rows share a (market, date) pair with another row - can't pivot ambiguous data.",
              file=sys.stderr)
        print("Examples:", file=sys.stderr)
        for _, row in examples.iterrows():
            print(f"  {row[args.market_col]!r} on {row[args.date_col].date()}", file=sys.stderr)
        print("Deduplicate the input (e.g. a double-exported row, or two sources for the same market/date) "
              "before matching markets.", file=sys.stderr)
        return 1

    wide = df.pivot(index=args.date_col, columns=args.market_col, values=args.metric_col).sort_index()

    excluded = {m.strip() for m in args.exclude.split(",") if m.strip()}
    markets = [m for m in wide.columns if m not in excluded]
    if excluded:
        print(f"Excluded up front: {', '.join(sorted(excluded))}")

    adjacency = set()
    for pair in args.adjacent_pairs.split(","):
        pair = pair.strip()
        if not pair:
            continue
        if pair.count(":") != 1:
            print(f"ERROR: --adjacent-pairs entry {pair!r} is not in the form A:B.", file=sys.stderr)
            return 1
        a, b = pair.split(":")
        if not a.strip() or not b.strip():
            print(f"ERROR: --adjacent-pairs entry {pair!r} has an empty market id.", file=sys.stderr)
            return 1
        adjacency.add(frozenset((a.strip(), b.strip())))

    # --- Data-quality screen -------------------------------------------------
    counts = wide[markets].notna().sum()
    too_short = [m for m in markets if counts[m] < args.min_periods]
    if too_short:
        print(f"Dropping (fewer than {args.min_periods} history points): {', '.join(too_short)}")
    markets = [m for m in markets if m not in too_short]

    if len(markets) < 2 * args.n_test:
        print(f"ERROR: only {len(markets)} usable markets but {args.n_test} pairs requested "
              f"(need {2 * args.n_test}).", file=sys.stderr)
        return 1

    cv = wide[markets].std() / wide[markets].mean().replace(0, np.nan)
    volatile_cutoff = cv.quantile(0.75)
    volatile_markets = set(cv[cv > volatile_cutoff].index)

    # --- Pairwise correlation over overlapping history -----------------------
    corr = wide[markets].corr(min_periods=args.min_periods)

    candidate_pairs = []
    for i, a in enumerate(markets):
        for b in markets[i + 1:]:
            r = corr.loc[a, b]
            if pd.notna(r):
                candidate_pairs.append((a, b, r))
    candidate_pairs.sort(key=lambda t: -t[2])

    chosen = []
    used = set()
    for a, b, r in candidate_pairs:
        if len(chosen) >= args.n_test:
            break
        if a in used or b in used:
            continue
        chosen.append((a, b, r))
        used.add(a)
        used.add(b)

    print()
    print(f"=== Top {len(chosen)} test/control pairs (by pre-period correlation) ===")
    for a, b, r in chosen:
        flags = []
        if a in volatile_markets or b in volatile_markets:
            flags.append("HIGH VOLATILITY (noisier read  -  consider longer duration)")
        if frozenset((a, b)) in adjacency:
            flags.append("KNOWN ADJACENT / overlapping media market  -  spillover risk, consider a buffer market instead")
        flag_str = f"  [{'; '.join(flags)}]" if flags else ""
        print(f"  {a:>15s}  <->  {b:<15s}  r={r:.3f}{flag_str}")

    if len(chosen) < args.n_test:
        print()
        print(f"WARNING: could only assemble {len(chosen)} pairs with reliable overlapping history "
              f"out of {args.n_test} requested. Lower --n-test, gather more history, or loosen --min-periods"
              " (at the cost of less reliable matches).")

    unused = [m for m in markets if m not in used]
    if unused:
        print()
        print(f"Unmatched markets left over (candidates for a larger test, or as extra donor pool for synthetic control): {', '.join(unused)}")

    print()
    print("Within each pair, randomize (or use business judgment on practicality) to decide which side")
    print("gets the treatment  -  don't default to always assigning the same side to avoid confounding")
    print("test assignment with any systematic difference between 'first-listed' and 'second-listed'.")

    if chosen:
        avg_r = float(np.mean([r for _, _, r in chosen]))
        n_flagged = sum(1 for a, b, _ in chosen if a in volatile_markets or b in volatile_markets
                         or frozenset((a, b)) in adjacency)
        frac_flagged = n_flagged / len(chosen)
        completeness_ratio = len(chosen) / args.n_test
        score, reasons = quality_score(avg_r, frac_flagged, completeness_ratio)
        print()
        print(f"Suggested matching quality score (deterministic, market-matching only - the eventual test's")
        print(f"statistical power is a separate question, see power_analysis.py): {score}")
        for r in reasons:
            print(f"  - {r}")

        if args.json_out:
            result = {
                "script": "geo_experiment_design.py",
                "method": "geo-lift",
                "metric": args.metric_name or args.metric_col,
                "n_units_per_group": len(chosen),
                "markets": sorted({m for pair in chosen for m in pair[:2]}),
                "avg_pair_correlation": round(avg_r, 6),
                "suggested_quality_score": score,
                "quality_reasons": reasons,
            }
            with open(args.json_out, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
            print()
            print(f"Machine-readable result written to {args.json_out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
