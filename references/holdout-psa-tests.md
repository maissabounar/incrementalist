# Holdout / PSA (Ghost Ads) Tests

## What it is

A random sample of otherwise-eligible users is withheld from exposure to the ad/campaign (a "holdout") while the rest are exposed normally. Where the platform supports it, this is done via **ghost ads / PSA**: the holdout group is served a public-service or placeholder ad in the same auction slot the real ad would have won, so the comparison also controls for any effect of simply winning the auction (not just the ad content itself). This is the closest marketing gets to a textbook randomized controlled trial, because assignment is random at the individual level - no matching, no pre-period modeling, no parallel-trends assumption required.

## When to use it

Whenever the platform/channel supports it: Meta Conversion Lift, Google Ads Conversion Lift / PSA, most major DSPs, lifecycle email/push (random suppression of a send). Prefer this over a geo test whenever it's available, even though it typically requires more setup/platform coordination - the causal read is simply more trustworthy.

## Designing it

- **Holdout size**: driven by the power calculation (`scripts/power_analysis.py`, `--metric-type conversion` for a binary outcome like purchase/no-purchase, `continuous` for revenue per user). A common mistake is holding out too small a fraction (e.g. 2%) to "not lose reach" - this looks cheap but often makes the test unable to detect anything but a huge lift. Compute the MDE at the proposed holdout size *before* agreeing to it.
- **Duration**: must cover at least one full typical purchase/consideration cycle for the category, not just the campaign's own flight dates - many conversions complete after the user stops seeing ads.
- **Metric**: pick the outcome closest to the business objective (revenue, not clicks) but be aware that noisier metrics need larger holdouts to detect the same relative lift - check the MDE for the actual metric you'll report on, not a proxy.

## Common failure modes

- **Leakage**: a "holdout" user still gets reached via a different channel, a different ad account, or an unrelated campaign running in parallel. Check whether other teams/channels are targeting the same audience during the test window.
- **Algorithmic compensation**: some platforms' delivery optimization will reallocate budget/bids in response to the holdout, subtly changing who the *exposed* group is too (not just removing the holdout). Ask the platform/vendor directly whether the holdout is "clean" (truly excluded from optimization) or just excluded from reporting.
- **Too-short measurement window**: cutting off measurement at campaign end instead of allowing for the full conversion lag undercounts the true effect.
- **Underpowered holdout**: see above - always run the MDE check.

## Analysis

Because assignment is random, the analysis is just a standard two-group comparison: difference in means (continuous metric, e.g. revenue/user) or difference in proportions (binary metric, e.g. converted/didn't), with a standard t-test or two-proportion z-test and a confidence interval. No DiD, no synthetic control, no fixed effects needed - randomization already removed the confound a control group usually exists to handle. Report: absolute and relative lift, confidence interval, and whether the lift exceeds the test's own MDE (not just whether p < 0.05).
