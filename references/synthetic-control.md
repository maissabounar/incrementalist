# Synthetic Control

## What it is

Builds a "synthetic" version of the treated unit as a weighted combination of untreated donor units (weights non-negative, summing to 1), chosen so the synthetic unit tracks the treated unit's trajectory as closely as possible *before* treatment. After treatment, the gap between the treated unit's actual path and its synthetic counterpart is the estimated effect. This generalizes diff-in-differences to cases where no single untreated unit is a good match, but a weighted blend of several is.

## When to use it

- One treated market (or a small number treated individually) and a donor pool of many untreated markets, where no single one tracks the treated unit well on its own.
- A natural experiment with only one treated unit and no pre-selected control group.

## What makes it trustworthy (or not)

The entire method rests on **pre-period fit quality**: if the weighted donor combination can't closely reproduce the treated unit's actual pre-treatment path, there's no reason to believe it represents what *would have happened* post-treatment either. `scripts/synthetic_control.py` reports this fit (pre-period RMSPE) explicitly - a large pre-period RMSPE relative to the metric's scale means the result should not be trusted regardless of how large the post-period gap looks.

## The placebo test

A single pre/post gap on one unit, by itself, doesn't tell you whether that gap is unusual or just normal noise. The standard check (Abadie et al.) is to re-run the exact same procedure on every unit in the donor pool *as if it had been treated* (it wasn't), producing a distribution of "placebo effects." If the treated unit's post/pre RMSPE ratio isn't noticeably larger than what shows up on never-treated units by chance, the result isn't evidence of anything. `scripts/synthetic_control.py` runs this automatically and reports an effective p-value - always report this alongside the point estimate, not the point estimate alone.

## Common failure modes

- **Too-short or non-stationary pre-period**: not enough pre-treatment history to pin down weights that generalize, or the pre-period itself contains a regime change (e.g. a pricing change, a competitor entry) that makes "matching the trajectory" ambiguous.
- **Donor pool contains units that were also indirectly affected** (e.g. spillover from the treated market, or a company-wide change during the test window) - this contaminates the whole comparison, not just one pair.
- **Interpolation bias**: if the treated unit's pre-period levels are outside the range of the donor pool (e.g. it's much bigger than any single donor), the weighted combination may need to extrapolate, which the convex (non-negative, sum-to-one) weighting is specifically designed to avoid - but it means the fit can be poor if no combination of donors spans the treated unit's scale. Check that donors of comparable scale exist.
- **Reporting the raw gap without the placebo test**: the most common misuse, since the gap alone always looks like "an effect" whether or not it's distinguishable from noise.

## Analysis

`scripts/synthetic_control.py` is a thin wrapper around [`pysyncon`](https://github.com/sdfordham/pysyncon) (a maintained Python implementation of Abadie's method, comparable to Meta's GeoLift in R) rather than a home-grown optimizer - don't reinvent the weight-fitting math when a well-tested library already does it. The script reports the donor weights, pre-period fit (MSPE), the average post-period gap (absolute and relative), and a fast donor-pool placebo test for an effective p-value. pysyncon's own `confidence_interval()` (conformal inference) is more rigorous but can take several minutes even on small datasets by re-optimizing the weights dozens of times - the script skips it by default to stay usable in an interactive session, and says how to call it directly when the extra rigor is worth the wait.

**Degenerate placebo case**: with fewer than 3 donor units, the placebo test is mathematically symmetric (swapping which unit is "treated" gives the identical ratio) and carries zero information - the script flags this explicitly rather than printing a p-value that looks meaningful but isn't. Treat any synthetic-control result built on 1-2 donors as a single illustrative pair, not a verified effect.
