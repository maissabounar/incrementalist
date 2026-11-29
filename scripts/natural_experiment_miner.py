#!/usr/bin/env python3
"""Scan historical spend/activity data for natural experiments the team already
lived through, before recommending a brand-new test.

No incrementality tool on the market does this - they all start from "let's design
a test." But if a channel's spend already dropped sharply in some markets (a budget
pause, a platform outage, a deprioritization) while it kept running in others, that's
a free diff-in-differences sitting in your existing data, with zero new test cost.
This script finds those episodes automatically.

Input CSV: one row per (unit, date) with columns unit, date, spend, metric. `spend`
is whatever indicates the channel was active (spend, impressions, active campaign
flag as 0/1) - `metric` is the outcome you'd analyze the episode against.
"""
import argparse
import sys

import numpy as np
import pandas as pd


def find_pause_episodes(series: pd.Series, dates: pd.Series, baseline_weeks: int,
                          drop_threshold: float, min_weeks: int) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Return (start, end) date pairs for runs of `min_weeks` or more consecutive
    weeks where spend fell below `drop_threshold` of the trailing baseline."""
    dates = pd.Series(dates).reset_index(drop=True)  # accept a DatetimeIndex or a Series either way
    baseline = series.rolling(window=baseline_weeks, min_periods=max(3, baseline_weeks // 2)).median().shift(1)
    paused = (series < baseline * drop_threshold) & baseline.notna() & (baseline > 0)

    episodes = []
    start_idx = None
    for i, is_paused in enumerate(paused):
        if is_paused and start_idx is None:
            start_idx = i
        elif not is_paused and start_idx is not None:
            if i - start_idx >= min_weeks:
                episodes.append((dates.iloc[start_idx], dates.iloc[i - 1]))
            start_idx = None
    if start_idx is not None and len(paused) - start_idx >= min_weeks:
        episodes.append((dates.iloc[start_idx], dates.iloc[len(paused) - 1]))
    return episodes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True)
    ap.add_argument("--unit-col", default="unit")
    ap.add_argument("--date-col", default="date")
    ap.add_argument("--spend-col", default="spend", help="Column indicating channel activity (spend, impressions, "
                                                            "or a 0/1 active flag).")
    ap.add_argument("--metric-col", default="metric")
    ap.add_argument("--baseline-weeks", type=int, default=8,
                     help="Trailing window used to establish each unit's normal spend level. Default 8.")
    ap.add_argument("--drop-threshold", type=float, default=0.3,
                     help="Flag weeks where spend falls below this fraction of the trailing baseline. Default 0.3 (70%% drop).")
    ap.add_argument("--min-weeks", type=int, default=3,
                     help="Minimum consecutive weeks below threshold to count as a real episode, not noise. Default 3.")
    args = ap.parse_args()

    if not (0.0 < args.drop_threshold < 1.0):
        ap.error(f"--drop-threshold must be strictly between 0 and 1 (got {args.drop_threshold}).")
    if args.min_weeks < 2:
        ap.error(f"--min-weeks must be at least 2 (got {args.min_weeks}) - a single off week is normal noise, "
                  "not a usable natural experiment.")
    if args.baseline_weeks < 3:
        ap.error(f"--baseline-weeks must be at least 3 (got {args.baseline_weeks}).")

    df = pd.read_csv(args.data)
    df[args.date_col] = pd.to_datetime(df[args.date_col])

    dupe_mask = df.duplicated(subset=[args.unit_col, args.date_col], keep=False)
    if dupe_mask.any():
        print(f"ERROR: {int(dupe_mask.sum())} rows share a (unit, date) pair with another row.", file=sys.stderr)
        return 1

    units = sorted(df[args.unit_col].unique())
    if len(units) < 2:
        print("ERROR: need at least 2 units to find a natural experiment (one paused, others as controls).",
              file=sys.stderr)
        return 1

    any_found = False
    for unit in units:
        sub = df[df[args.unit_col] == unit].sort_values(args.date_col)
        episodes = find_pause_episodes(sub[args.spend_col], sub[args.date_col],
                                         args.baseline_weeks, args.drop_threshold, args.min_weeks)
        for start, end in episodes:
            any_found = True
            n_weeks = int((end - start).days / 7) + 1

            # Candidate controls: other units whose spend did NOT drop over this same window.
            controls = []
            for other in units:
                if other == unit:
                    continue
                other_sub = df[(df[args.unit_col] == other) & (df[args.date_col] >= start) & (df[args.date_col] <= end)]
                if other_sub.empty:
                    continue
                other_median = other_sub[args.spend_col].median()
                overall_median = df[(df[args.unit_col] == other)][args.spend_col].median()
                if overall_median and overall_median > 0 and other_median >= args.drop_threshold * overall_median:
                    controls.append(other)

            print(f"=== Candidate natural experiment: '{unit}' paused for {n_weeks} weeks ===")
            print(f"  Window: {start.date()} to {end.date()}")
            print(f"  Candidate control units (spend did not drop over the same window): "
                  f"{', '.join(controls) if controls else '(none found)'}")
            if not controls:
                print("  WARNING: no control units available for this window - can't analyze this episode alone,")
                print("  it would need a synthetic-control donor pool check against ALL other units' full history.")
            else:
                print(f"  Suggested next step (diff-in-differences, zero new test cost):")
                print(f"    python scripts/diff_in_diff.py --data <this data, reshaped to unit/date/group/metric> \\")
                print(f"      --treatment-date {start.date()} --unit-fixed-effects")
                print(f"    (treat '{unit}' as the 'test' group - it's the one that stopped - and the control")
                print(f"    units above as 'control'; note this reverses the usual framing, since the channel")
                print(f"    being OFF in the test group is what you're measuring the impact of removing)")
            print()

    if not any_found:
        print("No candidate natural experiments found with these thresholds.")
        print("Try a lower --drop-threshold, a shorter --min-weeks, or check whether this channel's spend")
        print("has ever actually paused in any unit - if it hasn't, this approach has nothing to find here,")
        print("and a deliberately designed test (see SKILL.md's Design mode) is the right next step.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
