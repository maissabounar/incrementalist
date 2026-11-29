# Difference-in-Differences (DiD)

## What it is

Compares the change over time in a treated group against the change over time in a comparable untreated group, over the same calendar window. The treatment effect is "the difference between the two differences": (treated post - treated pre) - (control post - control pre). It isolates the treatment effect from anything that moved both groups equally (seasonality, a market-wide trend), but only if the two groups would have moved in parallel absent treatment.

## The assumption that makes or breaks it: parallel trends

DiD is only valid if, absent treatment, the treated and control groups would have continued on parallel trajectories. This is **not testable directly** (we never observe the counterfactual), but it is *supported* by checking whether the two groups' pre-treatment trends were actually parallel - `scripts/diff_in_diff.py` does this automatically via a pre-period interaction test and will flag it explicitly. If pre-trends diverge, the "effect" the model reports may just be the pre-existing divergence continuing, not anything caused by treatment.

## When to use it

- A historical or natural experiment already happened (a channel was paused in some markets, a policy changed in some regions) and there's a comparable untreated group over the same calendar time.
- A matched-market geo test has run and the matched pairs have decent pre-period parallel trends.

Prefer this over synthetic control when there's a genuinely comparable single control group (or small set) with good parallel pre-trends - it's simpler and the parallel-trends check is more interpretable than a synthetic-control pre-period fit. Prefer synthetic control instead when no single group tracks the treated unit well, but a weighted combination of many might.

## Common failure modes

- **Pre-trends not actually parallel** (see above) - the most important thing to check, and the one teams skip most often because it requires going back and looking at data from before anyone cared about "the test."
- **Treatment timing contamination**: if "post" is defined by calendar date but the actual campaign start/stop was fuzzy (e.g. a soft launch before the official date), the post-period will mix some control-like observations into the treated post bucket and dilute the effect toward zero.
- **Composition changes**: if the set of units in "test" or "control" changes between pre and post periods (markets added/dropped, users churning differentially), the comparison is no longer apples-to-apples.
- **Treating a significant result as proof when pre-trends failed**: always report the pre-trends check alongside the estimate, not just the final number.

## Analysis

`scripts/diff_in_diff.py` runs the pre-trends check first, then estimates the effect via OLS with unit and/or group fixed effects and clustered standard errors (clustered at the unit level, since observations within a unit over time are correlated - using plain OLS standard errors here would overstate confidence). With fewer than 6 units total, clustered SEs are undefined/unstable, so the script falls back to heteroskedasticity-robust (HC1) errors and says so explicitly. Read the pre-trends check before the effect estimate every time.

**Why this stays on `statsmodels` instead of a dedicated causal-inference package**: we evaluated wrapping this around [CausalPy](https://github.com/pymc-labs/causalpy) (PyMC Labs), which has a purpose-built `DifferenceInDifferences` class. Its default model is a full Bayesian PyMC fit via NUTS sampling - correct, but it took over two minutes on a toy dataset with four weekly pre-periods, which makes it unusable for routine, interactive use in this skill. Passing a plain `sklearn.linear_model.LinearRegression()` instead gets the point estimate back in seconds, but CausalPy doesn't expose a standard error/CI for that fast path, and it has no equivalent to the few-clusters fallback above. For plain DiD specifically, our existing `statsmodels` implementation is already standard econometric practice and already covers a failure mode CausalPy doesn't - so we kept it, rather than adopting a heavier dependency that wouldn't actually improve the result. (Synthetic control is the opposite call - see `references/synthetic-control.md` for why that one *was* worth delegating to a library.)
