#!/usr/bin/env python3
"""Evidence Ledger: a persistent, queryable record of every incrementality
test a team has ever run or reviewed, so "what do we actually know about
channel X" has a real answer instead of living in a slide deck nobody
updates.

IMPORTANT: this ledger holds the team's own private test history. It does
NOT belong inside this skill's installation directory, and should never be
committed to this skill's own repo. Default location is a JSONL file in the
CURRENT working directory (wherever the user's own project/repo is) -
override with --ledger-path to put it wherever that team keeps its data.

Each line of the ledger file is one JSON object (one test). Subcommands:
  add         Append one entry (see --help for fields).
  list        Print entries, optionally filtered by --channel/--method/--status.
  synthesize  Quality-weighted summary across all entries for a channel:
              what do we know, how confident should we be, and do entries
              disagree with each other enough to be suspicious.
"""
import argparse
import json
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path


def load_entries(ledger_path: Path) -> list[dict]:
    if not ledger_path.exists():
        return []
    entries = []
    with ledger_path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError as e:
                # One bad line (an interrupted write, a bad manual edit, a merge-conflict marker left
                # in the file) must not make every OTHER entry in the team's history unreadable too.
                print(f"WARNING: skipping malformed line {line_no} in {ledger_path}: {e}", file=sys.stderr)
    return entries


def cmd_add(args) -> int:
    from_json = {}
    if args.from_json:
        try:
            with open(args.from_json, "r", encoding="utf-8") as f:
                from_json = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            print(f"ERROR: could not read --from-json file {args.from_json}: {e}", file=sys.stderr)
            return 1

    method = args.method or from_json.get("method")
    if method not in {"holdout-psa", "geo-lift", "diff-in-diff", "synthetic-control", "other"}:
        print(f"ERROR: --method is required (got '{method}'); pass it explicitly or use --from-json "
              "pointing at a script result that sets it.", file=sys.stderr)
        return 1

    quality_score = args.quality_score if args.quality_score is not None else from_json.get("suggested_quality_score")
    quality_source = "manual" if args.quality_score is not None else ("auto" if "suggested_quality_score" in from_json else None)

    entry = {
        "id": args.id or f"{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:8]}",
        "logged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "channel": args.channel,
        "method": method,
        "status": args.status,
        "source": args.source,
        "n_units_per_group": args.n_units_per_group if args.n_units_per_group is not None else from_json.get("n_units_per_group"),
        "duration_weeks": args.duration_weeks if args.duration_weeks is not None else from_json.get("duration_weeks"),
        "metric": args.metric or from_json.get("metric"),
        "point_estimate_pct": args.point_estimate_pct if args.point_estimate_pct is not None else from_json.get("point_estimate_pct"),
        "mde_conservative_pct": args.mde_conservative_pct if args.mde_conservative_pct is not None else from_json.get("mde_conservative_pct"),
        "markets": [m.strip() for m in args.markets.split(",") if m.strip()] if args.markets else None,
        "start_date": args.start_date,
        "end_date": args.end_date,
        "quality_score": quality_score,
        "quality_score_source": quality_source,
        "verdict": args.verdict,
        "caveats": args.caveats.split("|") if args.caveats else [],
        "notes": args.notes,
    }
    if quality_score is not None and not (0.0 <= quality_score <= 1.0):
        print("ERROR: quality score must be between 0 and 1.", file=sys.stderr)
        return 1

    for field in ("point_estimate_pct", "mde_conservative_pct"):
        value = entry[field]
        if value is not None and abs(value) > 2.0 and not args.allow_unusual_magnitude:
            print(f"ERROR: {field.replace('_', '-')} = {value} looks like a percentage, not a fraction of "
                  f"baseline (e.g. 0.14 for a 14% lift, not 14). Fix the value, or pass "
                  "--allow-unusual-magnitude if this genuinely is a >200% effect.", file=sys.stderr)
            return 1

    for field in ("start_date", "end_date"):
        if entry[field]:
            try:
                date.fromisoformat(entry[field])
            except ValueError:
                print(f"ERROR: --{field.replace('_', '-')} must be an ISO date (YYYY-MM-DD), got {entry[field]!r}.",
                      file=sys.stderr)
                return 1
    if entry["start_date"] and entry["end_date"] and entry["start_date"] > entry["end_date"]:
        print(f"ERROR: --start-date ({entry['start_date']}) is after --end-date ({entry['end_date']}).",
              file=sys.stderr)
        return 1

    ledger_path = Path(args.ledger_path)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

    source_note = f" (quality score: {quality_source})" if quality_source else ""
    print(f"Logged entry '{entry['id']}' to {ledger_path}{source_note}")
    return 0


def _matches(entry: dict, args) -> bool:
    channel = getattr(args, "channel", None)
    method = getattr(args, "method", None)
    status = getattr(args, "status", None)
    metric = getattr(args, "metric", None)
    if channel and entry.get("channel", "").lower() != channel.lower():
        return False
    if method and entry.get("method", "").lower() != method.lower():
        return False
    if status and entry.get("status", "").lower() != status.lower():
        return False
    if metric and (entry.get("metric") or "").lower() != metric.lower():
        return False
    return True


def cmd_list(args) -> int:
    entries = load_entries(Path(args.ledger_path))
    matched = [e for e in entries if _matches(e, args)]
    if not matched:
        print(f"No entries found in {args.ledger_path}" + (" matching the given filters." if entries else " (file is empty or doesn't exist yet)."))
        return 0
    for e in sorted(matched, key=lambda e: e.get("logged_at", "")):
        pct = e.get("point_estimate_pct")
        pct_str = f"{pct*100:.1f}%" if isinstance(pct, (int, float)) else "n/a"
        print(f"[{e.get('id')}] {e.get('logged_at','')[:10]}  channel={e.get('channel')}  "
              f"method={e.get('method')}  status={e.get('status')}  effect={pct_str}  "
              f"quality={e.get('quality_score')}  verdict={e.get('verdict')}  source={e.get('source')}")
    return 0


def metric_key(e: dict) -> str:
    # Case/whitespace-insensitive grouping key: "Signups" and "signups" are the same
    # metric, and treating them as different would split a synthesis for no reason.
    return (e.get("metric") or "(unspecified)").strip().lower()


def _compute_summary_stats(usable: list[dict]) -> dict:
    """The actual numbers behind a synthesis for one group of entries assumed to already
    be comparable (same metric). Both the human-readable printout and the machine-readable
    dashboard export call this, so the two can never silently disagree with each other."""
    weights = [e["quality_score"] for e in usable]
    values = [e["point_estimate_pct"] for e in usable]
    weighted_mean = sum(w * v for w, v in zip(weights, values)) / sum(weights)
    spread = max(values) - min(values)
    total_quality = sum(weights)
    n_high_quality = sum(1 for w in weights if w >= 0.7)

    contradiction = spread > 0.5 * abs(weighted_mean) and len(usable) >= 2 and abs(weighted_mean) > 1e-9
    if contradiction:
        confidence = "Low (contradictory evidence)"
    elif n_high_quality >= 2:
        confidence = "High (multiple well-powered, validity-checked tests agree)"
    elif total_quality >= 0.7:
        confidence = "Medium (at least one solid test, limited corroboration)"
    else:
        confidence = "Low (only weak/underpowered tests available)"

    return {
        "weighted_mean_pct": weighted_mean,
        "range_low_pct": min(values),
        "range_high_pct": max(values),
        "contradiction_flag": contradiction,
        "confidence": confidence,
        "n_tests": len(usable),
    }


def _weighted_summary(usable: list[dict]) -> None:
    """Print the weighted-mean / spread / confidence block for one group of entries
    that are assumed to already be comparable (same metric)."""
    stats = _compute_summary_stats(usable)

    print(f"Quality-weighted mean effect: {stats['weighted_mean_pct']*100:.1f}%")
    print(f"Range across tests: {stats['range_low_pct']*100:.1f}% to {stats['range_high_pct']*100:.1f}% "
          f"(spread: {(stats['range_high_pct'] - stats['range_low_pct'])*100:.1f} points)")

    if stats["contradiction_flag"]:
        print()
        print("FLAG: these tests disagree with each other by more than half the weighted-mean effect size.")
        print("That's wider than normal test-to-test noise should produce -- before using the weighted mean")
        print("for a decision, figure out WHY they disagree (different markets, different season, different")
        print("creative, a methodology difference) rather than averaging over a real contradiction.")

    print()
    print(f"Confidence: {stats['confidence']}")


def cmd_synthesize(args) -> int:
    entries = load_entries(Path(args.ledger_path))
    matched = [e for e in entries if _matches(e, args) and e.get("status") == "completed"]
    if not matched:
        print(f"No completed entries for this filter in {args.ledger_path}.")
        print("Nothing to synthesize yet -- log results with 'ledger.py add --status completed ...' as tests finish.")
        return 0

    usable = [e for e in matched if isinstance(e.get("point_estimate_pct"), (int, float))
              and isinstance(e.get("quality_score"), (int, float)) and e["quality_score"] > 0]

    label = args.channel or args.method or "(all channels/methods matched)"
    print(f"=== Evidence synthesis: {label} ===")
    print(f"{len(matched)} completed test(s) found, {len(usable)} with both an effect size and a quality score.")
    print()

    for e in sorted(matched, key=lambda e: e.get("logged_at", "")):
        pct = e.get("point_estimate_pct")
        pct_str = f"{pct*100:.1f}%" if isinstance(pct, (int, float)) else "n/a"
        print(f"  - {e.get('logged_at','')[:10]} [{e.get('source')}] method={e.get('method')} "
              f"metric={e.get('metric') or '(unspecified)'}: effect={pct_str}, quality={e.get('quality_score')}, "
              f"verdict={e.get('verdict')}")
        for c in e.get("caveats", []):
            print(f"      caveat: {c}")
    print()

    if not usable:
        print("Can't compute a weighted summary: no entry has both a numeric point_estimate_pct and a")
        print("quality_score > 0. Log those fields as tests complete to build up a real synthesis here.")
        return 0

    distinct_keys = sorted({metric_key(e) for e in usable})

    if len(distinct_keys) > 1:
        labels = {key: next(e.get("metric") or "(unspecified)" for e in usable if metric_key(e) == key)
                  for key in distinct_keys}
        print(f"NOTE: these entries measure {len(distinct_keys)} different metrics ({', '.join(labels.values())}).")
        print("A lift percentage on one metric is not automatically comparable to a lift percentage on another")
        print("(e.g. a 20% signups lift and a 20% revenue lift can come from completely different underlying")
        print("effects) - pooling them into one number would silently compare apples to oranges. Showing a")
        print("separate synthesis per metric instead. Pass --metric to query just one directly.")
        print()
        for key in distinct_keys:
            group = [e for e in usable if metric_key(e) == key]
            print(f"--- metric: {labels[key]} ({len(group)} test(s)) ---")
            _weighted_summary(group)
            print()
    else:
        _weighted_summary(usable)
        if len(usable) < len(matched):
            print(f"Note: {len(matched) - len(usable)} completed test(s) were excluded from the weighted mean "
                  "for missing a point estimate or quality score -- log those fields to include them next time.")

    return 0


def _date_ranges_overlap(a_start, a_end, b_start, b_end) -> bool:
    """True if [a_start, a_end] and [b_start, b_end] overlap. A missing end is treated as
    'still ongoing' (unbounded future); a missing start is treated as 'unbounded past' -
    both make the check more conservative (more likely to flag), which is the safer default
    for a contamination check: better a false alarm than a missed collision."""
    a_start = date.fromisoformat(a_start) if a_start else date.min
    a_end = date.fromisoformat(a_end) if a_end else date.max
    b_start = date.fromisoformat(b_start) if b_start else date.min
    b_end = date.fromisoformat(b_end) if b_end else date.max
    return a_start <= b_end and b_start <= a_end


def find_collisions(active: list[dict]) -> list[dict]:
    """Pure collision-finding logic over planned/running entries, shared between the
    printed 'check-collisions' output and the dashboard-data JSON export."""
    with_markets = [e for e in active if e.get("markets")]
    collisions = []
    for i, a in enumerate(with_markets):
        for b in with_markets[i + 1:]:
            shared_markets = set(a["markets"]) & set(b["markets"])
            if not shared_markets:
                continue
            has_any_dates = a.get("start_date") or a.get("end_date") or b.get("start_date") or b.get("end_date")
            if not has_any_dates:
                overlaps_in_time = True
                dates_confirmed = False
            else:
                overlaps_in_time = _date_ranges_overlap(a.get("start_date"), a.get("end_date"),
                                                          b.get("start_date"), b.get("end_date"))
                dates_confirmed = True
            if overlaps_in_time:
                collisions.append({
                    "a_id": a["id"], "a_channel": a["channel"], "a_method": a["method"],
                    "a_start_date": a.get("start_date"), "a_end_date": a.get("end_date"),
                    "b_id": b["id"], "b_channel": b["channel"], "b_method": b["method"],
                    "b_start_date": b.get("start_date"), "b_end_date": b.get("end_date"),
                    "shared_markets": sorted(shared_markets),
                    "dates_confirmed": dates_confirmed,
                    "cross_channel": a["channel"] != b["channel"],
                })
    return collisions


def cmd_check_collisions(args) -> int:
    entries = load_entries(Path(args.ledger_path))
    active = [e for e in entries if e.get("status") in ("planned", "running")]
    if not active:
        print("No planned/running entries in the ledger - nothing to check for collisions.")
        return 0

    with_markets_count = sum(1 for e in active if e.get("markets"))
    without_markets = len(active) - with_markets_count
    if without_markets:
        print(f"NOTE: {without_markets} planned/running entr(y/ies) have no --markets recorded, so they can't be "
              "checked for collisions. Log --markets (and --start-date/--end-date) going forward to cover them.")
        print()

    collisions = find_collisions(active)
    for c in collisions:
        date_note = "" if c["dates_confirmed"] else \
            " (no dates recorded on either entry - can't confirm they overlap in TIME, only population)"
        print(f"COLLISION: [{c['a_id']}] {c['a_channel']}/{c['a_method']} and [{c['b_id']}] "
              f"{c['b_channel']}/{c['b_method']} share market(s) {c['shared_markets']}{date_note}")
        print(f"  {c['a_channel']}: {c['a_start_date'] or '?'} to {c['a_end_date'] or 'ongoing'}")
        print(f"  {c['b_channel']}: {c['b_start_date'] or '?'} to {c['b_end_date'] or 'ongoing'}")
        if c["cross_channel"]:
            print("  These are DIFFERENT channels on the same population at the same time - either test's")
            print("  read could be contaminated by the other's effect. Stagger them, exclude the shared")
            print("  markets from one, or treat both results as suspect until re-run separately.")
        print()

    if not collisions:
        print(f"No collisions found among {with_markets_count} planned/running entr(y/ies) with recorded markets.")

    return 0


def cmd_dashboard_data(args) -> int:
    """Aggregate the ledger into one JSON bundle meant to be visualized, not read as text -
    Claude builds an HTML artifact from this on request (see SKILL.md), rather than this
    script trying to be its own charting library."""
    entries = load_entries(Path(args.ledger_path))
    completed = [e for e in entries if e.get("status") == "completed"
                 and isinstance(e.get("point_estimate_pct"), (int, float))
                 and isinstance(e.get("quality_score"), (int, float)) and e["quality_score"] > 0]
    active = [e for e in entries if e.get("status") in ("planned", "running")]

    channels: dict[str, dict] = {}
    for e in completed:
        channels.setdefault(e["channel"], {}).setdefault(metric_key(e), []).append(e)

    channel_summaries = []
    for channel, by_metric in sorted(channels.items()):
        metric_summaries = []
        for key, group in sorted(by_metric.items()):
            label = next(g.get("metric") or "(unspecified)" for g in group)
            stats = _compute_summary_stats(group)
            metric_summaries.append({
                "metric": label,
                **stats,
                "tests": [{"id": g["id"], "logged_at": g.get("logged_at"), "source": g.get("source"),
                           "method": g.get("method"), "point_estimate_pct": g.get("point_estimate_pct"),
                           "quality_score": g.get("quality_score"), "verdict": g.get("verdict"),
                           "caveats": g.get("caveats", [])} for g in group],
            })
        channel_summaries.append({"channel": channel, "metrics": metric_summaries})

    bundle = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ledger_path": str(args.ledger_path),
        "total_entries": len(entries),
        "channels": channel_summaries,
        "timeline": [{"id": e["id"], "logged_at": e.get("logged_at"), "channel": e.get("channel"),
                      "method": e.get("method"), "status": e.get("status"), "source": e.get("source"),
                      "point_estimate_pct": e.get("point_estimate_pct"), "verdict": e.get("verdict")}
                     for e in sorted(entries, key=lambda e: e.get("logged_at", ""))],
        "collisions": find_collisions(active),
    }

    if args.out:
        Path(args.out).write_text(json.dumps(bundle, indent=2))
        print(f"Wrote dashboard data ({len(channel_summaries)} channel(s), {len(bundle['collisions'])} "
              f"collision(s)) to {args.out}")
    else:
        print(json.dumps(bundle, indent=2))

    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger-path", default="./incrementality_ledger.jsonl",
                     help="Path to the ledger JSONL file. Defaults to the CURRENT working directory -- "
                          "put this wherever the team's own project/repo lives, never inside the skill's own folder.")
    sub = ap.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Append one test entry to the ledger.")
    p_add.add_argument("--id", help="Optional custom id. Auto-generated if omitted.")
    p_add.add_argument("--from-json", help="Path to a --json-out file from power_analysis.py / diff_in_diff.py / "
                                             "synthetic_control.py. Pre-fills metric, n-units, duration, point "
                                             "estimate, MDE, and quality score -- any flag you also pass explicitly "
                                             "overrides the corresponding value from this file.")
    p_add.add_argument("--channel", required=True, help="e.g. YouTube, Meta, TikTok, Email.")
    p_add.add_argument("--method", choices=["holdout-psa", "geo-lift", "diff-in-diff", "synthetic-control", "other"],
                        help="Required unless --from-json supplies it.")
    p_add.add_argument("--status", required=True, choices=["planned", "running", "completed"])
    p_add.add_argument("--source", default="internal", help="'internal' or e.g. 'vendor:acme' for a vendor-reported test.")
    p_add.add_argument("--n-units-per-group", type=int)
    p_add.add_argument("--duration-weeks", type=float)
    p_add.add_argument("--metric", help="e.g. signups, revenue, orders.")
    p_add.add_argument("--point-estimate-pct", type=float, help="Measured lift as a fraction of baseline, e.g. 0.08 for 8%%.")
    p_add.add_argument("--mde-conservative-pct", type=float, help="This test's conservative MDE as a fraction of baseline.")
    p_add.add_argument("--allow-unusual-magnitude", action="store_true",
                        help="Allow a point-estimate-pct or mde-conservative-pct beyond +/-200%% - off by default "
                             "because that magnitude is almost always a percentage typed where a fraction was "
                             "expected (14 instead of 0.14).")
    p_add.add_argument("--quality-score", type=float,
                        help="0-1 judgment call: did validity checks pass, was it adequately powered, how many "
                             "units/markets. Assign this yourself based on the checks in common-pitfalls.md -- "
                             "there's no formula that substitutes for reading the actual test.")
    p_add.add_argument("--verdict", choices=["significant_lift", "no_detectable_lift", "inconclusive", "invalid"])
    p_add.add_argument("--caveats", help="Pipe-separated list of caveats, e.g. 'single control market|short pre-period'.")
    p_add.add_argument("--notes", help="Free text.")
    p_add.add_argument("--markets", help="Comma-separated market/population identifiers this test touches, e.g. "
                                           "'Columbus,Louisville'. Needed for 'check-collisions' to catch two tests "
                                           "overlapping on the same population.")
    p_add.add_argument("--start-date", help="ISO date (YYYY-MM-DD) this test starts/started.")
    p_add.add_argument("--end-date", help="ISO date (YYYY-MM-DD) this test ends/ended.")
    p_add.set_defaults(func=cmd_add)

    p_list = sub.add_parser("list", help="List entries, optionally filtered.")
    p_list.add_argument("--channel")
    p_list.add_argument("--method")
    p_list.add_argument("--status")
    p_list.add_argument("--metric")
    p_list.set_defaults(func=cmd_list)

    p_syn = sub.add_parser("synthesize", help="Quality-weighted summary across completed tests.")
    p_syn.add_argument("--channel")
    p_syn.add_argument("--method")
    p_syn.add_argument("--metric", help="Restrict to one metric (e.g. 'signups'). Omit to see every metric found, "
                                          "split into separate syntheses since lift %% isn't comparable across metrics.")
    p_syn.set_defaults(func=cmd_synthesize)

    p_col = sub.add_parser("check-collisions", help="Flag planned/running tests that overlap in both population "
                                                       "and time, across channels.")
    p_col.set_defaults(func=cmd_check_collisions)

    p_dash = sub.add_parser("dashboard-data", help="Export a JSON bundle (per-channel synthesis, timeline, "
                                                      "collisions) meant to be turned into a visual artifact, "
                                                      "not read as text.")
    p_dash.add_argument("--out", help="Write JSON to this file instead of printing it.")
    p_dash.set_defaults(func=cmd_dashboard_data)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
