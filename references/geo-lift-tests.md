# Geo-Lift / Matched-Market Tests

## What it is

The channel/campaign is turned on in a set of "test" geographies (DMAs, states, countries, postal-code clusters) and held off (or kept at a fixed baseline) in a matched set of "control" geographies. The outcome metric is compared between the two groups, typically with diff-in-differences or synthetic control once the test has run. Use this when individual-level randomization isn't available (platform doesn't support holdout/PSA, or the channel is inherently geography-targeted like linear TV, OOH, or radio).

## Designing it

1. **Market universe and exclusions**: exclude markets with existing commitments, upcoming launches, or known one-off events (e.g. a market hosting a major sporting event) that would contaminate the read.
2. **Matching**: use `scripts/geo_experiment_design.py` to find test/control pairs whose historical trajectories correlate well over the pre-period. Good matching reduces the variance of the eventual effect estimate and makes the post-test parallel-trends check far more likely to pass.
3. **Spillover check**: flag and avoid pairing markets that are geographically adjacent, share media markets/DMAs, or have high population overlap (e.g. commuters). Media spend in one can bleed into the other, biasing the effect toward zero. Pass known adjacency pairs to `--adjacent-pairs`.
4. **Sizing**: run `scripts/power_analysis.py` with the number of candidate markets and expected per-market variance *before* finalizing the market list - the single biggest reason geo tests come back inconclusive is simply not having enough markets or enough duration for the baseline noise level.
5. **Duration**: needs a long enough pre-period for matching/synthetic control to work (several months is typical) and a long enough test period to cover the category's purchase cycle.

## Common failure modes

- **Too few markets**: geo tests are often run with 10-20 markets total; at that scale, only large effects (think >15-20%) are reliably detectable. Set expectations with stakeholders accordingly, using the MDE output.
- **Spillover/contamination**: see above.
- **Non-random or convenience-based assignment**: if markets are assigned to test/control based on where it's operationally easy to turn a channel off (rather than random assignment among matched pairs), systematic bias can creep in. Randomize within matched pairs where at all possible.
- **Concurrent confounders**: a competitor promotion, a weather event, or a local economic shock hitting test or control markets unevenly during the test window. Always ask what else was happening in these markets during the test period before trusting the result.
- **Seasonality and novelty effects**: see `references/common-pitfalls.md`.

## Analysis

Use `scripts/diff_in_diff.py` if matched pairs give a clean comparable control group over the same calendar time, or `scripts/synthetic_control.py` if a single weighted combination of many markets tracks the treated market(s) better than any single pair. Always report the pre-period fit/parallel-trends check alongside the effect - a geo-lift result without that check is not verifiable.
