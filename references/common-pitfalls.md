# Common Pitfalls in Marketing Incrementality Testing

Walk through this list for every design review and every result review. Not all apply to every test, but state explicitly which ones were checked and the conclusion for each - a review that doesn't mention a pitfall didn't necessarily rule it out.

## Design-time pitfalls

- **Underpowered test**: the most common issue by far. Always run `scripts/power_analysis.py` and compare the resulting MDE to the effect size the team actually expects or cares about. A test that can only detect a 25% lift is not useful if the real effect is more plausibly 5-10%.
- **Non-random or convenience-based assignment**: markets, users, or periods chosen for operational ease rather than random assignment (within matched groups) introduce selection bias that no amount of post-hoc analysis fully removes.
- **No pre-period, or too short a pre-period**: diff-in-differences needs enough pre-period to check parallel trends; synthetic control needs enough pre-period to fit stable weights. "We'll just compare this month to last month" is rarely enough.
- **Spillover / contamination between test and control**: geographically adjacent markets, overlapping media markets, shared audiences, or a "holdout" user reached via another channel. Ask explicitly: could anything cause the control group to be partially exposed?

## Analysis-time pitfalls

- **Seasonality mistaken for lift**: comparing a post-period to a pre-period (or test to control) without controlling for calendar effects - a holiday, a weather pattern, a back-to-school period - that affects the metric regardless of treatment. DiD and synthetic control both help here (they net out common time trends) but only if the pre-period used to estimate them is long enough to capture the relevant seasonal pattern.
- **Novelty effect**: an early spike in response to a new campaign/channel that fades - measuring only the first 1-2 weeks of a longer campaign can overstate the steady-state effect. Check whether the effect is stable or decaying across the post-period, not just the average.
- **Concurrent confounders**: a competitor promotion, a pricing change, a PR event, or another team's campaign hitting test and control unevenly during the window. Always ask "what else was happening" before trusting a result, especially a surprising one.
- **Multiple comparisons**: testing many markets, many metrics, or many sub-segments and reporting only the significant ones. If several cuts were tested, say so and adjust expectations (or correct formally) rather than presenting the best-looking cut as "the result."
- **Reporting statistical significance without checking practical significance**: a p<0.05 result that's smaller than the test's own MDE is not more trustworthy than a non-significant one at the same scale - both are at the edge of what the test can resolve. Always compare the effect size to the MDE explicitly.
- **Trusting a point estimate without the method's own validity check**: diff-in-differences without a parallel-trends check, synthetic control without a pre-period fit check and placebo test, or a holdout test without confirming the holdout was actually clean (no leakage). Every method in this skill has a specific check attached to it for exactly this reason - never skip it to get to "the number" faster.

## Interpretation pitfalls

- **Treating "not statistically significant" as "no effect"**: it means the test couldn't distinguish the observed result from zero at the given sample size - which is a very different claim from "the effect is zero." Report the confidence interval, not just the binary significance call, so stakeholders can see the range of plausible effects.
- **Extrapolating a single test's result indefinitely**: a lift measured in one season, one set of markets, or one creative rotation may not generalize. Say explicitly what the result does and doesn't generalize to.
