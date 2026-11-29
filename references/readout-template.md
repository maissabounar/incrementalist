# Incrementality Test: Design / Results Template

Use the relevant section below. Keep the verdict/recommendation near the top - don't bury it under methodology.

## Design section (use for a new test plan)

**Objective**: what channel/campaign, what decision this test informs.

**Method chosen**: (holdout/PSA, geo-lift, diff-in-diff, synthetic control) and why - what ruled out the alternatives (see `references/methods-overview.md` decision order).

**Population / markets**: who or what is in test vs. control, and how they were matched (`scripts/geo_experiment_design.py` output if applicable).

**Duration**: start/end dates, and why this duration (tie to the MDE calculation - don't state a duration without justifying it against statistical power).

**Primary metric**: the single metric the test will be judged on (secondary metrics can be listed, but pick one primary metric up front to avoid cherry-picking after the fact).

**Minimum detectable effect**: output of `scripts/power_analysis.py` - state explicitly what lift size this test can and cannot reliably detect.

**Pitfalls being watched for**: the specific items from `references/common-pitfalls.md` that apply to this design, and how they're being mitigated (e.g. "excluded markets X, Y due to adjacency with control markets").

## Results section (use for an analysis or review)

**Verdict** (lead with this): did the channel/campaign show incremental lift, at what confidence, and is the team's recommendation to scale, cut, or re-test. One or two sentences a non-statistician stakeholder can act on.

**Point estimate**: absolute and relative lift, with 95% confidence interval.

**MDE comparison**: this test's minimum detectable effect vs. the observed effect size - state explicitly whether the observed effect is comfortably above the MDE floor, right at the edge of it, or the test came back non-significant and non-informative (too underpowered to conclude anything either way).

**Validity checks performed**: parallel-trends check (DiD), pre-period fit + placebo test (synthetic control), or holdout cleanliness confirmation (PSA), with the actual result of each check stated, not just "checks passed."

**Caveats**: which pitfalls from `references/common-pitfalls.md` apply here, and whether/how they were ruled out. Be explicit about what this result does and does not generalize to (time period, markets, creative, season).
