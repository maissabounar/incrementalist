#!/usr/bin/env python3
"""Export validated incrementality results from the Evidence Ledger as calibration
priors for a media mix model (MMM).

`references/methods-overview.md` has said from the start that incrementality tests
should calibrate an MMM's channel coefficients rather than being a separate, disconnected
exercise - this script is what actually does that, instead of leaving it as a sentence
nobody acts on. Only entries at or above --min-quality are used, and a channel backed by
a single test gets an explicitly wide uncertainty band rather than a falsely precise one.

Output is a generic JSON shape (channel, prior_mean_pct, prior_sd_pct, n_tests,
source_test_ids) deliberately not tied to one MMM tool's exact schema - map it to
your tool's calibration/prior format (e.g. Robyn's `calibration_input`, or a
LightweightMMM custom prior) since that shape varies by tool and by what the MMM
expects the prior to mean.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ledger import load_entries  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger-path", default="./incrementality_ledger.jsonl")
    ap.add_argument("--min-quality", type=float, default=0.7,
                     help="Only use completed entries with quality_score >= this. Default 0.7 - below that, an "
                          "MMM calibration constraint would be leaning on a result this project's own standards "
                          "already consider shaky.")
    ap.add_argument("--out", help="Write JSON to this file instead of just printing it.")
    args = ap.parse_args()

    if not (0.0 <= args.min_quality <= 1.0):
        ap.error(f"--min-quality must be between 0 and 1 (got {args.min_quality}).")

    entries = load_entries(Path(args.ledger_path))
    usable = [e for e in entries if e.get("status") == "completed"
              and isinstance(e.get("quality_score"), (int, float)) and e["quality_score"] >= args.min_quality
              and isinstance(e.get("point_estimate_pct"), (int, float))]

    if not usable:
        print(f"No completed entries with quality_score >= {args.min_quality} and a point estimate found in "
              f"{args.ledger_path}. Nothing to export - lower --min-quality, or log more validated results first.")
        if args.out:
            # Still write the file (as an empty list) so a downstream consumer always finds a
            # file at this path rather than having to special-case "the script found nothing".
            Path(args.out).write_text(json.dumps([], indent=2))
            print(f"Wrote 0 priors to {args.out}")
        return 0

    groups: dict[tuple[str, str], list[dict]] = {}
    for e in usable:
        key = (e["channel"], (e.get("metric") or "(unspecified)").strip().lower())
        groups.setdefault(key, []).append(e)

    priors = []
    print(f"=== MMM calibration priors (from entries with quality_score >= {args.min_quality}) ===")
    for (channel, metric_key), group in sorted(groups.items()):
        values = [e["point_estimate_pct"] for e in group]
        metric_label = next(e.get("metric") or "(unspecified)" for e in group)
        mean = statistics.mean(values)
        if len(values) == 1:
            # A single test has no empirical spread to estimate uncertainty from. Rather than
            # claim false precision, use a wide heuristic band (half the point estimate, floor
            # 5 points) so this prior can't be mistaken for something as solid as a replicated one.
            sd = max(abs(mean) * 0.5, 0.05)
            confidence_note = "single test - wide heuristic uncertainty, not empirical"
        else:
            sd = statistics.stdev(values)
            confidence_note = f"{len(values)} tests - empirical spread"

        prior = {
            "channel": channel,
            "metric": metric_label,
            "prior_mean_pct": round(mean, 6),
            "prior_sd_pct": round(sd, 6),
            "n_tests": len(values),
            "source_test_ids": [e["id"] for e in group],
        }
        priors.append(prior)
        print(f"  {channel} ({metric_label}): mean={mean*100:.1f}%, sd={sd*100:.1f}pp [{confidence_note}]")
        print(f"    source tests: {', '.join(prior['source_test_ids'])}")

    excluded = len(entries) - len(usable)
    if excluded:
        print()
        print(f"Excluded {excluded} ledger entr(y/ies): not completed, below --min-quality, or missing a point "
              "estimate. These aren't validated enough to inform an MMM prior as-is.")

    if args.out:
        Path(args.out).write_text(json.dumps(priors, indent=2))
        print()
        print(f"Wrote {len(priors)} prior(s) to {args.out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
