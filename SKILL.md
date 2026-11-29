---
name: incrementality-testing
description: Design, size, review, and analyze marketing incrementality tests — geo-lift / geo holdout tests, matched-market tests, PSA / ghost-ad holdout tests, synthetic control, difference-in-differences, and Bayesian structural time series (CausalImpact-style) causal impact analysis — and maintain a persistent Evidence Ledger that synthesizes effect sizes across every test a team has ever run or reviewed, flagging when tests contradict each other. Use this skill whenever the user asks about measuring the true causal lift of a marketing channel or campaign, whether a channel "actually drives incremental sales/conversions," incrementality testing, lift tests, holdout tests, geo experiments, matched markets, synthetic control, diff-in-diff for marketing, MMM vs incrementality, minimum detectable effect (MDE) or statistical power for a marketing test, picking test vs. control markets, auditing/reviewing an incrementality test design or readout someone already built, or asking what the team already knows about a channel's incrementality across past tests. Trigger even if the user doesn't use the word "incrementality" — e.g. "we turned off Meta ads in 10 states, did it matter?", "how many weeks do we need to run this geo test?", "is this lift test actually powered?", "our control markets look off, can you check?", "what do we actually know about YouTube's incrementality at this point?". Do not use for general A/B testing/product experimentation with no marketing-channel causal-lift angle, or for building a media mix model from scratch (MMM) unless the user is comparing it against an incrementality read.
---

# Incrementality Testing for Marketing / Measurement Teams

## Why this skill exists

Marketing measurement teams constantly need to answer one question: **did this channel/campaign actually cause incremental outcomes, or would those conversions have happened anyway?** Platform-reported attribution (ROAS, last-click, MMM alone) systematically overstates this because it credits channels for conversions that were coming regardless. Incrementality testing answers the causal question directly, but it's easy to get wrong in ways that look fine on the surface: underpowered tests, contaminated control groups, seasonality mistaken for lift, or a synthetic control built on too short a pre-period. This skill exists to make the statistics and the experimental design *reliable*, not just plausible-looking, and to give the team a repeatable, defensible process instead of reinventing the methodology (and its pitfalls) every time.

The single-test statistics here lean on mature, maintained libraries (`pysyncon` for synthetic control) rather than reinventing them — see `references/synthetic-control.md` and `references/diff-in-diff.md` for exactly where we did and didn't adopt one, and why. What this skill adds on top, and what no open-source library or commercial platform currently does, is the **Evidence Ledger**: every tool on the market evaluates one test at a time and leaves it to a human to remember how it fits with everything learned before. This skill keeps a running, quality-weighted account instead, so a new test or vendor readout gets reconciled against the team's actual history rather than replacing it in someone's memory.

Treat every interaction as one of three modes, and figure out which one applies before doing anything else:

- **Design mode** — the user wants to plan a new incrementality test (which method, which markets/users, how long, is it even feasible).
- **Review mode** — the user already has a test design or a readout (results) and wants it audited for validity, or wants help interpreting results.
- **Evidence synthesis mode** — the user is asking what the team already knows across *multiple* tests ("what do we know about YouTube incrementality," "should we trust this new readout given everything we've seen before"), not about one test in isolation. See "The Evidence Ledger" below — this is the mode almost no other incrementality tool (GeoLift, CausalPy, Measured, Haus, Recast...) offers, because they all evaluate one test at a time and leave the cross-test synthesis to a human who usually doesn't keep it updated.

Ask directly if it's ambiguous: "Are you planning a new test, reviewing one, or asking what we already know across past tests?"

## Design mode: picking a method

Don't jump to a method before understanding the constraint that actually determines which ones are even available. Walk through these questions with the user, in order — each one rules methods in or out:

0. **Before designing anything new, check whether the team already paid for this answer without realizing it.** If the channel has ever paused, dropped, or launched in some markets but not others, that's a free diff-in-differences sitting in existing data. Run `scripts/natural_experiment_miner.py` on whatever spend/outcome history is available:
   ```
   python scripts/natural_experiment_miner.py --data <csv: unit, date, spend, metric> [--drop-threshold 0.3] [--min-weeks 3]
   ```
   If it finds a usable episode (a sustained spend drop with other units that kept spending as a control group), that's the cheapest and fastest path to an answer — point the user at it before proposing a brand-new, costly test. If it finds nothing, proceed to question 1.
1. **Can you randomize exposure at the individual/user level?** (e.g. the ad platform supports PSA / "ghost ads" / a holdout split, or you can suppress emails/push to a random user sample.)
   - Yes → **Holdout / PSA test** (see `references/holdout-psa-tests.md`). This is the gold standard: real randomization, cleanest causal read. Prefer it whenever it's available, even if it feels like more setup work than a geo test.
2. **No user-level randomization, but can you turn the channel/campaign on or off by geography (DMA, state, country)?**
   - Yes → **Geo-lift / matched-market test** (see `references/geo-lift-tests.md`). Needs enough markets and enough baseline volume per market to be powered — check this before committing, not after.
3. **No ability to run a new controlled experiment at all — only historical on/off periods or a natural experiment (e.g. a platform outage, a budget cut, a launch in some regions only) already happened?**
   - Yes → **Synthetic control** (see `references/synthetic-control.md`) or **Bayesian structural time series / CausalImpact-style analysis** (see `references/bayesian-causal-impact.md`) if there's no good set of untreated comparison units, or **difference-in-differences** (see `references/diff-in-diff.md`) if there is a clean treated/untreated group over the same calendar time.
4. **Is the real question "is a test even worth running," not which method?**
   - Run the power/MDE check (below) *first* on the cheapest viable method. A huge fraction of "which method" debates dissolve once you show the team they're not powered to detect anything below a 15% lift with the sample they have.

Never recommend a method without also surfacing its main failure mode from `references/common-pitfalls.md` — e.g. geo tests die to spillover/contamination between neighboring test and control markets, synthetic control dies to a too-short or non-stationary pre-period, diff-in-diff dies to violated parallel trends, holdout tests die to platform leakage (the "control" group still saw ads via another channel or another platform's algorithm compensated).

### Sizing the test: power and minimum detectable effect

Before locking in markets/duration, always compute whether the test can actually detect a lift worth caring about. Use `scripts/power_analysis.py`:

```
python scripts/power_analysis.py --baseline-mean <value> --baseline-std <value> --n-units <n> --duration-weeks <w> [--alpha 0.05] [--power 0.8] [--metric-type continuous|conversion]
```

It reports the MDE for the given sample, and can also solve for required sample/duration given a target MDE (`--target-mde <pct>` instead of `--n-units`). Walk the user through what the output means in plain terms: "with your current 12 test / 12 control markets over 6 weeks, you can only reliably detect a lift of 23% or more — if you expect the real effect to be more like 8%, this test will almost certainly come back 'no significant lift' even if there IS one." This is the single most common way incrementality tests mislead teams, so don't skip it even if the user only asked about market selection.

For a geo-lift test, `--duration-weeks` > 1 makes the script print **two** MDE numbers, not one: an optimistic one (treats every market-week as an independent sample) and a conservative one (treats duration as adding no independent information, since the same markets are measured repeatedly, not re-randomized each week). Always quote the user the **conservative** number for planning purposes — the optimistic one is a best case that assumes zero week-to-week autocorrelation within a market, which is rarely true. Validate the real achieved precision after the test runs with `synthetic_control.py`'s placebo test rather than trusting either number as final.

### Choosing test/control markets (geo tests)

Use `scripts/geo_experiment_design.py` to pair/match candidate markets on historical baseline (correlation and level similarity over the trailing period), which reduces variance and makes synthetic-control or diff-in-diff analysis afterward much cleaner:

```
python scripts/geo_experiment_design.py --data <csv with columns: market, date, metric> --n-test <k> [--exclude market1,market2]
```

It returns matched test/control pairs ranked by pre-period correlation, flags markets with too little history or too much volatility to be reliable controls, and warns about geographic adjacency that risks spillover (e.g. media markets that overlap DMAs). Add `--metric-name <name> --json-out <file>` to get a deterministic matching-quality score (based on average pair correlation and how many pairs got flagged) for logging the planned test to the Evidence Ledger via `ledger.py add --from-json`.

## Analysis: estimating the causal effect

Once the test has run (or for a natural experiment / historical on-off period), use the method chosen in Design mode:

- **Diff-in-diff** → `scripts/diff_in_diff.py`. Checks and reports the parallel-trends assumption on the pre-period *before* giving you the treatment effect — read that check first; if pre-trends diverge, the DiD estimate is not trustworthy as-is and the script will say so.
- **Synthetic control** → `scripts/synthetic_control.py`, a wrapper around the `pysyncon` library (not a home-grown optimizer — see `references/synthetic-control.md` for why). Reports pre-period fit quality (this is the thing to check before trusting the post-period gap as "effect") and runs a fast placebo test on donor units for an effective p-value; flags explicitly when the donor pool is too small (<3) for that placebo test to mean anything. **Runtime scales with donor pool size**: each placebo refit is its own optimization, so `--max-placebo-units` (default 15) keeps this fast for routine use, but a large real donor pool (30+) can take several minutes even capped — mention this to the user before running one, rather than letting it look hung.

Both `diff_in_diff.py` and `synthetic_control.py` accept `--plot-out <file.png>` for the standard chart stakeholders actually expect (test-vs-control trend lines for DiD; actual-vs-synthetic trajectory for SCM, with the treatment date marked). Generate one whenever the user wants to share a result, not just read it as text.
- **Holdout / PSA test** → straightforward difference in means/conversion rate between exposed and holdout, with a standard two-sample test; use `scripts/power_analysis.py`'s companion significance mode or any standard t-test/proportion test — no special script needed since randomization already did the hard work.

Always report results with the same structure: **point estimate of lift → confidence interval → whether it's statistically AND practically significant (compare to the MDE from the power calc, not just p<0.05) → caveats from the pitfalls check.** A statistically significant lift that's smaller than the test's own MDE floor, or a non-significant result from an underpowered test, both need to be flagged explicitly rather than reported as clean "it worked" / "it didn't work."

## Review mode: auditing an existing test or readout

When the user brings an existing design or result, don't redesign it from scratch — audit what's there against `references/common-pitfalls.md` as a checklist, and run the numbers backward:

1. Compute the MDE the test *actually* achieved given its real sample/duration (`power_analysis.py`), and compare it to the effect size being claimed or expected. If the claimed effect is below the MDE floor, the result (significant or not) isn't trustworthy on its own.
2. If markets/control groups were already chosen, check pre-period correlation retroactively with `geo_experiment_design.py` — poor matching after the fact explains a lot of noisy or implausible results.
3. Walk every item in `references/common-pitfalls.md` and state explicitly which ones apply, which don't, and why (contamination, novelty effect, seasonality/concurrent promotions, platform algorithm compensation, multiple comparisons if several markets/metrics were tested).
4. Give a direct verdict: is this result something the team should act on, and at what confidence — not just a list of concerns with no conclusion.

## The Evidence Ledger: logging and synthesizing across tests

Full details in `references/evidence-ledger.md` — read it before the first time you use `scripts/ledger.py` in a session. The short version:

- **After Design mode**, log a planned entry. If you ran `power_analysis.py` with `--json-out`, feed it straight in: `python scripts/ledger.py --ledger-path <path> add --from-json <power_analysis's json-out file> --status planned --channel <X> --method <Y> ...`
- **After Review/Analysis mode**, log a completed entry. For our own `diff_in_diff.py` / `synthetic_control.py` runs, always re-run with `--json-out <file>` and log via `add --from-json <file> ...` — this pre-fills the metric, point estimate, and a *deterministic* quality score computed from that script's own validity checks, instead of you typing a number from memory (see `references/evidence-ledger.md` for exactly how each score is computed). Only type a manual `--quality-score` for vendor-reported tests with no script output of their own, or to override the auto score downward when you know something the script couldn't (e.g. a concurrent promotion ran during the test). Log it even when the result is messy or invalidates a vendor's claim — that's exactly the kind of entry future synthesis needs.
- **In Evidence synthesis mode**, run `python scripts/ledger.py --ledger-path <path> synthesize --channel <X>` and lead with its confidence label and any contradiction flag, not a raw average — if it flags that tests disagree by more than normal noise would explain, say so and investigate why before giving the user a single number. If the channel has tests on more than one metric (signups vs. revenue, say), `synthesize` splits the result per metric automatically rather than pooling incomparable numbers — report each metric's synthesis separately rather than picking one to lead with arbitrarily.

**Where the ledger file lives matters**: it defaults to `./incrementality_ledger.jsonl` in the CURRENT working directory, which should be the user's own project/repo — never write it inside this skill's own installation folder. If you don't know where the user wants it, ask once, then keep using that path for the rest of the session.

**Collision checking**: if you know which markets/population a planned or running test touches, log them with `--markets "Columbus,Dayton" --start-date 2026-03-01 --end-date 2026-04-15`. Before a new test launches — or any time the user asks "are we running anything that could conflict with this" — run:
```
python scripts/ledger.py --ledger-path <path> check-collisions
```
It flags any pair of planned/running tests, across different channels, that share markets AND overlap in time — exactly the setup where one test's exposure contaminates the other's read. Surface a collision immediately, before the user commits budget to a test that's already compromised.

**MMM calibration export**: once a channel has one or more completed, reasonably trustworthy entries (`quality_score >= 0.7` by default), `scripts/export_mmm_priors.py --ledger-path <path> --out priors.json` exports a quality-weighted mean + uncertainty per channel/metric, ready to map into an MMM tool's calibration input. This is what actually delivers on `references/methods-overview.md`'s claim that incrementality should calibrate MMM, instead of leaving it as a sentence nobody acts on. A channel backed by only one test gets an explicitly wide uncertainty band — say so if the user wants to use it, rather than letting a single test look as solid as a replicated one.

## Visualizing results

Default output is text, but a measurement team sharing a result with stakeholders usually wants a picture, not a wall of numbers. Two separate tools for two separate needs - don't conflate them:

- **One test's result** → the script's own `--plot-out <file.png>` (see above). This is a real file; send it to the user directly, or attach it alongside the text summary.
- **A snapshot of everything the Evidence Ledger knows** (what the user would call "a dashboard") → this is NOT a hosted dashboard app and never becomes one; it's generated fresh, on request, as an Artifact:
  1. Run `python scripts/ledger.py --ledger-path <path> dashboard-data --out dashboard.json` to get the structured bundle (per-channel/metric synthesis, full timeline, any collisions).
  2. Build an HTML page from that JSON using Claude's own artifact-design and dataviz skills, and publish it as an Artifact. Don't write a Python charting script for this step - the whole point is that Claude does the visual design at request time from clean data, the same way it would for any other chart.
  3. This is the thing no existing incrementality tool offers: a visual, shareable view of the team's accumulated evidence, generated on demand, not a report someone has to remember to update by hand.

Never build a persistent server, a hosted dashboard, or a bespoke connector into a BI tool (Looker, Tableau, Mode, etc.) - that changes what this project is and takes on maintenance surface far outside its scope. The ledger and export scripts already emit clean JSON/CSV; a team's own BI tool can point at those files directly if they want a persistent view.

## Writing up the output

For a new design, produce a test plan using `references/readout-template.md`'s "Design" section: method chosen and why, markets/population and how they were matched, duration and why (tie back to the MDE calc), success metric, and the specific pitfalls being watched for.

For an analysis or review, use the "Results" section of the same template: point estimate + CI, MDE comparison, pitfalls checked, and a plain-language verdict a non-statistician stakeholder can act on. Don't bury the verdict under methodology — lead with it, then justify.
