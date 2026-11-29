# Natural Experiment Mining

## Why this exists

Every incrementality tool and platform - GeoLift, CausalPy, Measured, Haus, Recast - starts from the same default: "let's design a test." None of them check whether the team already lived through a usable natural experiment first. If a channel's spend already paused, dropped, or launched unevenly across markets - a budget cut, a platform outage, a staggered rollout, deprioritization during a different campaign - that's a diff-in-differences sitting in existing data, answerable today, at zero new test cost. `scripts/natural_experiment_miner.py` scans for exactly this before a new test gets proposed.

## How it works

For each unit (market, account, etc.) in the data, it computes a trailing baseline of spend/activity and flags runs of `--min-weeks` or more consecutive weeks where spend fell below `--drop-threshold` of that baseline - a real, sustained pause, not noise. For each episode found, it checks which OTHER units did *not* pause over that same window, as a candidate control group, and suggests the `diff_in_diff.py` command to analyze it.

```
python scripts/natural_experiment_miner.py --data <csv: unit, date, spend, metric> \
  [--drop-threshold 0.3] [--min-weeks 3] [--baseline-weeks 8]
```

- `spend` is whatever indicates the channel was active for that unit (spend, impressions, an active/inactive flag).
- `--drop-threshold 0.3` means "flag weeks where spend fell below 30% of the trailing baseline" (a 70%+ drop).
- `--min-weeks 3` filters out single noisy weeks that aren't a real pause.

## What to do with a candidate episode

1. **Check for a usable control group.** If no other unit kept spending through the same window, there's nothing to compare against from this data alone - a synthetic-control donor-pool check against the full dataset (not just units active during the window) might still find one; otherwise this episode isn't usable without a deliberately designed test.
2. **Run `diff_in_diff.py`** with the paused unit as the "test" group (note the inverted framing: you're measuring the effect of the channel being *off*, not on) and the still-active units as "control," treatment date = the pause's start.
3. **Apply the same validity checks as any other diff-in-diff** (`references/diff-in-diff.md`, `references/common-pitfalls.md`) - a pause that coincided with a concurrent promotion, a seasonal dip, or a different simultaneous change is just as vulnerable to confounding as a deliberately designed test would be. "Free" doesn't mean "exempt from the checklist."
4. **Log the result to the Evidence Ledger** (`source: internal`, same as any other completed test) - a natural experiment's result belongs in the same synthesis as deliberately designed tests on that channel.

## When this finds nothing

If the channel's spend has genuinely never paused or launched unevenly, there's nothing here to find - that's expected, not a sign anything is broken. Fall back to Design mode and a deliberately designed test. Lowering `--drop-threshold` or `--min-weeks` can surface smaller or shorter episodes, but weigh that against episodes too short/shallow to produce a readable signal in the first place.
