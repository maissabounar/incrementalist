# Bayesian Structural Time Series (CausalImpact-style)

## What it is

A model-based cousin of synthetic control: fits a Bayesian structural time-series model to the treated unit's pre-period using one or more correlated control series as covariates, projects a counterfactual forward into the post-period, and reports the gap between actual and counterfactual as a *posterior distribution* rather than a single point estimate. Popularized by Google's `CausalImpact` R package; the same idea applies with any Bayesian or regularized state-space model.

## When to use it over synthetic control

- You want a full posterior distribution over the effect (useful for communicating uncertainty to stakeholders as a range, not just a p-value) rather than a single point estimate.
- The donor pool is thin (few comparable untreated units) - a structural time-series model can lean on the time-series structure itself (trend, seasonality components) rather than needing many donors to form a convex combination.
- There's a single, well-correlated control series (e.g. a similar untreated market, or a leading indicator) rather than a large donor pool - synthetic control's weighting machinery adds little in that case.

## Shares the same core risk as synthetic control

The model's counterfactual is only as good as its pre-period fit and the stability of the relationship between the treated series and its covariates. The same checks apply:
- Does the model actually fit the pre-period well (check residuals, not just R-squared)?
- Is the treated/covariate relationship itself at risk of having shifted at the same time as treatment (e.g. the covariate market was also subtly affected)?
- A single point estimate on one series, without any placebo/robustness check against untreated series, is weak evidence on its own - run the same model on a known-untreated series as a sanity check wherever possible, the same logic as synthetic control's placebo test.

## Practical note for this skill

This skill does not bundle a dedicated BSTS/CausalImpact script, because the core idea - fit on pre-period, project counterfactual, compare to actual - is well covered by `scripts/synthetic_control.py` for most marketing geo/channel use cases, and that script's placebo testing gives an honest significance read without needing a separate Bayesian modeling stack. Reach for a full BSTS implementation (R's `CausalImpact`, or `tfp`/`pymc` structural time series in Python) specifically when the user wants a full posterior over the effect size for stakeholder communication, or when there's genuinely only one usable covariate series and synthetic control's donor-weighting adds no value. Explain this tradeoff to the user rather than defaulting to "just use CausalImpact" reflexively.
