# incrementalist

[![tests](https://github.com/maissabounar/incrementalist/actions/workflows/tests.yml/badge.svg)](https://github.com/maissabounar/incrementalist/actions/workflows/tests.yml)

A [Claude Code / Claude Agent](https://claude.com/claude-code) **Skill** (`incrementality-testing`) for marketing measurement and marketing analytics teams: design, size, and audit marketing **incrementality tests** (geo-lift tests, holdout/PSA tests, matched-market tests, synthetic control, difference-in-differences) directly inside Claude, with real statistics behind every recommendation instead of vibes.

## What it does

Ask Claude things like:

- *"We want to test whether our YouTube spend actually drives incremental sign-ups. How should we design this?"*
- *"We turned off Meta ads in 10 states for 6 weeks, here's the weekly revenue by state - did it have an effect?"*
- *"Is our planned geo test even powered to detect the 8% lift we're hoping for?"*
- *"Here's an incrementality readout a vendor sent us - can you check if it's actually valid?"*
- *"What do we actually know about YouTube's incrementality at this point, across everything we've tested?"*
- *"We're about to launch a Meta holdout test in the same markets as our YouTube geo test - is that a problem?"*
- *"Can you turn that into a chart I can put in a slide, and give me a visual snapshot of everything we know across channels?"*

Claude will walk through picking the right method, sizing the test (power / minimum detectable effect), matching test and control markets, running the causal analysis (diff-in-diff with a parallel-trends check, or synthetic control with placebo tests), and flagging the common ways these tests get misread (underpowered tests, seasonality, spillover, novelty effects, violated assumptions) - see `SKILL.md` for the full workflow and `references/` for the methodology behind each approach.

### What makes this different from GeoLift / CausalPy / Measured / Haus / Recast / etc.

Nothing on the market today, open-source or paid, does anything other than evaluate one test at a time. This skill adds three things none of them do:

- **An Evidence Ledger** (`scripts/ledger.py`): a persistent, quality-weighted log of every test the team has run or been pitched by a vendor, queryable in plain language ("what do we know about channel X") and explicit about when tests *contradict* each other rather than silently averaging over it.
- **A natural-experiment miner** (`scripts/natural_experiment_miner.py`): scans existing spend/outcome history for a channel pause, outage, or uneven rollout that already answers the question for free, before recommending a costly new test.
- **A cross-test collision guard** (`ledger.py check-collisions`): flags two active tests - on different channels - that overlap in both population and time, the single most common way one test's result silently contaminates another's.

The single-test statistics lean on maintained libraries where that's actually the better call (`pysyncon` for synthetic control) rather than reinventing them - see `references/synthetic-control.md` and `references/diff-in-diff.md` for exactly where we did that and where we evaluated and rejected it (CausalPy, for diff-in-diff - too slow by default for interactive use, no net rigor gain over `statsmodels`).

## Install

Clone this repo directly into your Claude Code skills directory:

```powershell
git clone https://github.com/maissabounar/incrementalist.git "$env:USERPROFILE\.claude\skills\incrementality-testing"
```

(On macOS/Linux: `git clone <url> ~/.claude/skills/incrementality-testing`.)

Or, for a team/project-level install, clone into `.claude/skills/incrementality-testing` inside a specific repository so everyone working in that repo picks it up automatically.

Requires Python 3.10+ with `numpy`, `pandas`, `scipy`, `statsmodels`, `pysyncon`, and `matplotlib` available on the PATH Claude Code uses (`pip install -r requirements.txt`).

Once installed, just ask Claude about incrementality testing, geo-lift tests, holdout tests, lift tests, or marketing causal measurement - no slash command needed, the skill triggers automatically from the description in `SKILL.md`.

## What's inside

```
SKILL.md                         - the workflow Claude follows (triage, sizing, analysis, review)
scripts/
  power_analysis.py              - MDE / sample-size calculator (with an optimistic/conservative split
                                    for geo tests, since repeated weekly measurements of the same market
                                    aren't independent samples)
  geo_experiment_design.py       - test/control market matching, with a matching-quality score
  diff_in_diff.py                - DiD estimator with a parallel-trends check (statsmodels-based),
                                    --plot-out for a test-vs-control trend chart
  synthetic_control.py           - synthetic control via pysyncon, with pre-period fit + placebo test,
                                    --plot-out for the standard actual-vs-synthetic trajectory chart
  natural_experiment_miner.py    - finds channel pauses/launches already in historical data, before
                                    recommending a new test
  ledger.py                      - Evidence Ledger: log, synthesize, check collisions, and export
                                    dashboard-data for an on-demand visual snapshot (as a Claude Artifact)
                                    (NOTE: the ledger FILE belongs in your own project, not this repo)
  export_mmm_priors.py           - turns validated Ledger entries into MMM calibration priors
references/
  methods-overview.md            - decision table + MMM vs. incrementality
  holdout-psa-tests.md
  geo-lift-tests.md
  diff-in-diff.md
  synthetic-control.md
  bayesian-causal-impact.md
  common-pitfalls.md             - the checklist used in every design/results review
  readout-template.md            - output template for test plans and results write-ups
  evidence-ledger.md             - ledger schema, when to log, quality scores, collisions, MMM export
  natural-experiments.md         - how the natural-experiment miner works and what to do with a hit
evals/                           - example test scenarios used while developing the skill
tests/                           - pytest suite: math correctness + adversarial-input hardening,
                                    run automatically on every PR (see Testing below)
```

## Why a skill, not a dashboard

A dashboard answers one fixed question well. Incrementality testing is a *judgment call every time* - which method fits the available constraints, whether a specific design is actually powered, whether a specific result survives the standard failure modes. That's exactly the kind of thing worth encoding as an interactive assistant rather than a static tool: it asks the right questions, runs the right calculation for the situation at hand, and never skips the validity check even under deadline pressure.

That doesn't mean text-only. A single test's result can be exported as the standard chart stakeholders expect (`--plot-out` on `diff_in_diff.py`/`synthetic_control.py`), and the whole Evidence Ledger can be turned into a visual snapshot on demand (`ledger.py dashboard-data`, rendered into a Claude Artifact) - generated fresh each time from clean data, not a server you host and maintain.

## Try the scripts standalone

Every script also works as a plain CLI, independent of Claude, if your team wants to run the numbers directly:

```powershell
python scripts/power_analysis.py --metric-type continuous --baseline-mean 1000 --baseline-std 150 --n-units 12 --duration-weeks 6
```

```powershell
# Evidence Ledger lives in YOUR project, not this repo - point --ledger-path there
python scripts/ledger.py --ledger-path ../my-team-data/incrementality_ledger.jsonl synthesize --channel YouTube
```

## Testing

```powershell
pip install -r requirements-dev.txt
pytest -v
```

84 tests covering both correctness (known injected effects recovered within tolerance, math functions checked against the textbook formula) and hardening (duplicate rows, malformed CLI args, zero/negative inputs, a corrupt ledger line - each one a real bug this project hit and fixed, turned into a regression test so it can't come back silently). CI (`.github/workflows/tests.yml`) runs the full suite on every push and PR to `main` on Python 3.11 and 3.12 - a PR that breaks a script's behavior fails CI before it can be merged, instead of waiting to be caught by hand next time someone happens to test that path.

## Contributing

Issues and PRs welcome - especially additional reference methods (e.g. a full Bayesian structural time series script), more eval scenarios, or fixes to the statistical implementations. See `references/common-pitfalls.md` before changing any of the validity checks; they exist because of specific, common ways these tests get misread. Any change to `scripts/*.py` should come with a test in `tests/` that would have failed before the fix - that's what keeps this reliable as it grows, not just at the moment it was last reviewed by hand.

## License

MIT - see `LICENSE`.
