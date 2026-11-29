# Evidence Ledger

## Why this exists

Every incrementality tool on the market - Meta's GeoLift, Google's CausalImpact, CausalPy, pysyncon, and every commercial platform (Measured, Haus, Recast, INCRMNTAL...) - answers one question at a time: "what did THIS test show." None of them keep a running, queryable account of everything a team has ever learned about a channel across many tests, vendors, and quarters. In practice that means "what do we actually know about YouTube incrementality" lives in a slide deck someone wrote eight months ago and never updated, or nowhere at all. The Evidence Ledger is this skill's answer: a structured, append-only log of every test (ours or a vendor's), queryable and synthesizable, so new evidence gets reconciled with old evidence instead of replacing it in someone's memory.

## Where it lives - this matters

**The ledger is the team's own private data. It is NOT part of this skill and must never be committed to this skill's repo.** `scripts/ledger.py` defaults to `./incrementality_ledger.jsonl` in the CURRENT working directory - i.e. wherever the user is running Claude from, which should be their own project/repo, not this skill's installation folder. If a user is working inside a repo of their own, create/append the ledger there (and let them commit it however their team handles private data). If they're not inside any project, ask where they'd like to keep it before creating the file. Never write it into this skill's own directory structure.

## When to log an entry

- **After finishing a test design** (Design mode): log a `--status planned` entry with the channel, method, population size, duration, and the MDE from `power_analysis.py` - this is what lets `geo_experiment_design.py`-style collision checks and future synthesis work know a test is in flight.
- **After finishing an analysis or a review** (Analysis / Review mode): log a `--status completed` entry with the point estimate, verdict, and caveats. This is the one that actually feeds evidence synthesis - don't skip it just because a test came back messy or the vendor's claim didn't hold up; a logged "invalid, here's why" entry is exactly the kind of thing a future synthesis needs to not repeat the same mistake.

## Setting the quality score: prefer `--from-json` over typing a number

Earlier versions of this ledger asked Claude to type a `--quality-score` from memory after reading a script's printed output. That's a real reliability problem: the same test could get scored differently by different sessions, and nothing stopped a transcription slip. `diff_in_diff.py`, `synthetic_control.py`, and `power_analysis.py` now all support `--json-out <path>`, writing a machine-readable result that includes a **deterministic `suggested_quality_score`** computed from that script's own validity checks (see each script's `quality_score()` function for the exact formula - e.g. diff-in-diff weighs the parallel-trends check and cluster count; synthetic control weighs pre-period fit and the placebo p-value, hard-capped if the placebo test was degenerate).

**Always prefer this path for our own analyses:**

```
python scripts/diff_in_diff.py --data test.csv --treatment-date 2026-03-01 --metric-name signups --json-out result.json
python scripts/ledger.py --ledger-path <path> add --from-json result.json --channel YouTube --status completed --source internal
```

`--from-json` pre-fills `metric`, `n_units_per_group`, `point_estimate_pct`, and `quality_score` straight from the script's own output - no retyping, no judgment call needed for the mechanical part. The logged entry records `quality_score_source: "auto"` so it's visible later which entries were computed vs. judged.

**Still use a manual `--quality-score` for**: vendor-reported tests (there's no JSON file from their analysis - read their methodology against `common-pitfalls.md` and judge it yourself), or to *override* the auto score downward when you know something the script couldn't (a concurrent promotion ran during the test, the metric defition changed mid-test, etc.). An explicit `--quality-score` always wins over `--from-json`'s value. Rough calibration when scoring manually:

- **0.8-1.0**: adequately powered, validity checks passed, multiple units per group.
- **0.4-0.7**: validity checks passed but underpowered, or borderline.
- **0.1-0.3**: a real validity-check failure, or a vendor claim that didn't reconcile with the raw data.
- **0**: don't log a point estimate at all if the test is simply invalid - log with no `--point-estimate-pct` and explain why in `--caveats`/`--notes` instead, so it's on record without distorting any future weighted average.

## Querying

```
python scripts/ledger.py --ledger-path <path> list --channel YouTube
python scripts/ledger.py --ledger-path <path> synthesize --channel YouTube
```

`synthesize` computes a quality-weighted mean effect across completed, usable entries, and - the important part - explicitly flags when entries disagree with each other by more than normal test-to-test noise should produce, rather than quietly averaging over a real contradiction. When that flag fires, the right move is to investigate the disagreement (different markets, different season, a methodology difference, a vendor error) before using any single number for a decision.

**Metrics must match to be pooled.** A 20% lift in signups and a 20% lift in revenue are not the same claim - averaging lift percentages across different metrics silently compares apples to oranges, and unlike the disagreement flag above, two mismatched metrics that happen to land on similar-looking percentages give NO warning at all if pooled blindly. `synthesize` checks the `metric` field of every matched entry: if more than one distinct metric is present and `--metric` wasn't passed, it prints a separate weighted summary per metric instead of one combined number. Pass `--metric signups` to query a single metric directly once you know which one you want.

## Checking for collisions between active tests

No incrementality platform checks whether two *different* tests - possibly run by different teams, on different channels - are contaminating each other by sharing markets and time. If you know a test's population and dates, log them:

```
python scripts/ledger.py --ledger-path <path> add --channel YouTube --method geo-lift --status planned \
  --markets "Columbus,Dayton" --start-date 2026-03-01 --end-date 2026-04-15 ...
```

Then, before launching a new test or whenever the user asks about conflicts:

```
python scripts/ledger.py --ledger-path <path> check-collisions
```

This flags every pair of `planned`/`running` entries (across channels) whose markets overlap AND whose date ranges overlap - the exact setup where one test's exposure can bleed into the other's control group, or vice versa. `completed` entries aren't checked (the collision risk is over once a test has ended), and entries with no `--markets` recorded can't be checked at all - log markets and dates going forward specifically so this works.

## Exporting to MMM calibration priors

`scripts/export_mmm_priors.py --ledger-path <path> [--min-quality 0.7] [--out priors.json]` reads `completed` entries at or above the quality threshold, groups by (channel, metric), and exports a quality-weighted mean + uncertainty - using the empirical spread across tests when there are 2+, or an explicitly wide heuristic band when there's only 1 (so a single test's prior can't be mistaken for something as solid as a replicated one). The output is a generic JSON shape; map it into your actual MMM tool's own calibration/prior format (e.g. Robyn's `calibration_input`), since that shape differs by tool.

## Visual snapshot (dashboard-data)

`python scripts/ledger.py --ledger-path <path> dashboard-data --out dashboard.json` exports one JSON bundle: a per-channel/per-metric synthesis (same numbers `synthesize` prints, machine-readable), the full timeline of entries regardless of status, and any collisions found. This script does not draw charts itself - it's meant to be the data behind an Artifact that Claude builds at request time using the dataviz/artifact-design skills. Keep that separation: this command's job is "produce clean, correct data," not "produce a pretty page."

## Schema reference

See `scripts/ledger.py --help` and `add --help` for the full field list. Key fields: `channel`, `method`, `status` (planned/running/completed), `source` (internal or `vendor:<name>`), `point_estimate_pct`, `mde_conservative_pct`, `quality_score` (0-1), `verdict` (significant_lift/no_detectable_lift/inconclusive/invalid), `caveats` (pipe-separated), `markets` (comma-separated, for collision checking), `start_date`/`end_date` (ISO dates, for collision checking).
