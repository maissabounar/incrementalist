# Incrementality Methods: Overview and Selection

| Method | Needs | Gold-standard? | Typical failure mode |
|---|---|---|---|
| Holdout / PSA (ghost ads) | Platform or channel supports user-level random exposure control | Yes - real randomization | Leakage: "holdout" users still reached via another channel, or the platform's delivery algorithm compensates by serving more to the exposed group |
| Geo-lift / matched-market test | Ability to turn channel on/off by geography, enough markets | Close - randomized at market level if assignment is random | Too few markets to be powered; spillover between adjacent/overlapping markets; non-random market assignment |
| Diff-in-differences | A treated group and an untreated group observed over the same calendar time, with pre-period data for both | No - relies on parallel-trends assumption | Parallel trends violated (groups were already diverging before treatment) |
| Synthetic control | One treated unit, a donor pool of untreated comparable units, a reasonably long pre-period | No - relies on pre-period fit quality | Pre-period fit is poor (donor pool can't replicate treated unit's trajectory), so the post-period gap means nothing |
| Bayesian structural time series (CausalImpact-style) | Single treated series + correlated control series, used when synthetic control's donor pool is thin or you want a probabilistic effect distribution rather than a point estimate | No - same core assumption as synthetic control, but model-based | Overfitting the pre-period with too many covariates; same spillover/pre-trend issues as above |

## Decision order (always check in this sequence)

1. Can you randomize exposure at the individual level? -> Holdout/PSA test.
2. No, but can you randomize/vary exposure by geography? -> Geo-lift test.
3. No new experiment possible, but you have a historical on/off period or natural experiment with a comparable untreated group over the same time? -> Diff-in-differences.
4. No comparable group over the same time, but a donor pool of untreated units to build a comparison from? -> Synthetic control or Bayesian structural time series.

## MMM vs. incrementality testing

Media mix models (MMM) estimate the relationship between spend and outcomes across all channels simultaneously from observational time-series data, usually to inform budget allocation. Incrementality tests estimate the causal effect of *one* channel directly, via an actual or quasi-experimental intervention. They are complementary, not competing: a well-run incrementality test is the best way to *calibrate* an MMM's channel coefficients, because MMM alone struggles to separate correlated channels (e.g. paid search and brand search moving together). If a user asks "should we do MMM or incrementality," the honest answer is usually "incrementality to calibrate/validate, MMM to allocate," not "pick one."

In practice, that calibration means turning the Evidence Ledger's validated results into priors an MMM tool can consume - `scripts/export_mmm_priors.py` does exactly that (quality-weighted mean + uncertainty per channel/metric, from completed entries at or above a quality threshold), rather than leaving "incrementality calibrates MMM" as a sentence nobody acts on.
