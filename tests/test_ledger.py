"""Tests for scripts/ledger.py - the Evidence Ledger. This is the most heavily
tested module on purpose: it's meant to be the team's long-lived, shared source
of truth, so a regression here silently corrupts something nobody will notice
until much later."""
import json

import pytest

import ledger as lg


# --- load_entries robustness ------------------------------------------------

def test_load_entries_on_missing_file_returns_empty(tmp_path):
    assert lg.load_entries(tmp_path / "nope.jsonl") == []


def test_load_entries_skips_one_malformed_line_but_keeps_the_rest(tmp_path, capsys):
    path = tmp_path / "ledger.jsonl"
    path.write_text(
        json.dumps({"id": "a", "channel": "Meta"}) + "\n"
        + '{"id": "broken", "channel": "Meta"\n'  # truncated JSON
        + json.dumps({"id": "b", "channel": "Meta"}) + "\n"
    )
    entries = lg.load_entries(path)
    assert [e["id"] for e in entries] == ["a", "b"]
    assert "malformed" in capsys.readouterr().err.lower()


# --- add: CLI-level tests ----------------------------------------------------

def test_add_then_list_roundtrip(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    add_args = ["--ledger-path", str(ledger_path), "add", "--channel", "YouTube", "--method", "geo-lift",
                "--status", "completed", "--metric", "signups", "--point-estimate-pct", "0.12",
                "--quality-score", "0.8", "--verdict", "significant_lift"]
    result = run("ledger.py", add_args, tmp_path)
    assert result.returncode == 0

    list_result = run("ledger.py", ["--ledger-path", str(ledger_path), "list", "--channel", "YouTube"], tmp_path)
    assert list_result.returncode == 0
    assert "YouTube" in list_result.stdout
    assert "12.0%" in list_result.stdout


def test_quality_score_out_of_range_is_rejected(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--ledger-path", str(ledger_path), "add", "--channel", "Meta", "--method", "geo-lift",
            "--status", "completed", "--quality-score", "1.5"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode != 0
    assert not ledger_path.exists() or ledger_path.read_text() == ""


def test_point_estimate_as_percentage_instead_of_fraction_is_rejected(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--ledger-path", str(ledger_path), "add", "--channel", "Pinterest", "--method", "geo-lift",
            "--status", "completed", "--point-estimate-pct", "14", "--quality-score", "0.8"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode != 0
    assert "fraction" in result.stderr.lower()


def test_allow_unusual_magnitude_overrides_the_guard(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--ledger-path", str(ledger_path), "add", "--channel", "Pinterest", "--method", "geo-lift",
            "--status", "completed", "--point-estimate-pct", "14", "--quality-score", "0.8",
            "--allow-unusual-magnitude"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode == 0


def test_missing_method_without_from_json_is_rejected(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--ledger-path", str(ledger_path), "add", "--channel", "Meta", "--status", "completed"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode != 0


def test_from_json_prefills_fields_and_records_auto_source(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    json_file = tmp_path / "result.json"
    json_file.write_text(json.dumps({
        "method": "diff-in-diff",
        "metric": "signups",
        "n_units_per_group": 6,
        "point_estimate_pct": 0.14,
        "suggested_quality_score": 0.9,
    }))
    args = ["--ledger-path", str(ledger_path), "add", "--from-json", str(json_file),
            "--channel", "YouTube", "--status", "completed", "--source", "internal"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode == 0
    assert "auto" in result.stdout

    entries = lg.load_entries(ledger_path)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["method"] == "diff-in-diff"
    assert entry["metric"] == "signups"
    assert entry["point_estimate_pct"] == 0.14
    assert entry["quality_score"] == 0.9
    assert entry["quality_score_source"] == "auto"


def test_explicit_quality_score_overrides_from_json_value(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    json_file = tmp_path / "result.json"
    json_file.write_text(json.dumps({"method": "diff-in-diff", "suggested_quality_score": 0.9}))
    args = ["--ledger-path", str(ledger_path), "add", "--from-json", str(json_file),
            "--channel", "YouTube", "--status", "completed", "--quality-score", "0.3"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode == 0
    entry = lg.load_entries(ledger_path)[0]
    assert entry["quality_score"] == 0.3
    assert entry["quality_score_source"] == "manual"


def test_from_json_missing_file_errors_cleanly(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--ledger-path", str(ledger_path), "add", "--from-json", str(tmp_path / "nope.json"),
            "--channel", "YouTube", "--status", "completed", "--method", "geo-lift"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode != 0


# --- synthesize: the behavior that matters most ------------------------------

def _add(run, ledger_path, cwd, **kwargs):
    args = ["--ledger-path", str(ledger_path), "add"]
    for key, value in kwargs.items():
        args += [f"--{key.replace('_', '-')}", str(value)]
    result = run("ledger.py", args, cwd)
    assert result.returncode == 0, result.stderr
    return result


def test_synthesize_with_no_entries_does_not_crash(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "synthesize", "--channel", "YouTube"], tmp_path)
    assert result.returncode == 0
    assert "No completed entries" in result.stdout


def test_agreeing_tests_give_high_confidence_and_no_flag(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="Meta", method="geo-lift", status="completed",
         metric="signups", point_estimate_pct=0.12, quality_score=0.8, verdict="significant_lift")
    _add(run, ledger_path, tmp_path, channel="Meta", method="diff-in-diff", status="completed",
         metric="signups", point_estimate_pct=0.14, quality_score=0.8, verdict="significant_lift")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "synthesize", "--channel", "Meta"], tmp_path)
    assert result.returncode == 0
    assert "FLAG" not in result.stdout
    assert "High" in result.stdout


def test_contradictory_tests_trigger_flag_and_low_confidence(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="TikTok", method="geo-lift", status="completed",
         metric="signups", point_estimate_pct=0.10, quality_score=0.6, verdict="inconclusive")
    _add(run, ledger_path, tmp_path, channel="TikTok", method="diff-in-diff", status="completed",
         metric="signups", point_estimate_pct=0.42, quality_score=0.15, verdict="invalid",
         source="vendor:acme")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "synthesize", "--channel", "TikTok"], tmp_path)
    assert result.returncode == 0
    assert "FLAG" in result.stdout
    assert "Low" in result.stdout


def test_different_metrics_are_not_pooled_into_one_number(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="Meta", method="geo-lift", status="completed",
         metric="signups", point_estimate_pct=0.14, quality_score=0.8, verdict="significant_lift")
    _add(run, ledger_path, tmp_path, channel="Meta", method="diff-in-diff", status="completed",
         metric="revenue", point_estimate_pct=0.11, quality_score=0.8, verdict="significant_lift")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "synthesize", "--channel", "Meta"], tmp_path)
    assert result.returncode == 0
    assert "different metrics" in result.stdout
    assert "metric: revenue" in result.stdout
    assert "metric: signups" in result.stdout
    # must NOT print one single combined "Quality-weighted mean effect" before the per-metric split
    assert result.stdout.index("different metrics") < result.stdout.index("Quality-weighted mean effect")


def test_same_metric_different_casing_is_merged_not_split(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="Snap", method="geo-lift", status="completed",
         metric="Signups", point_estimate_pct=0.12, quality_score=0.7, verdict="significant_lift")
    _add(run, ledger_path, tmp_path, channel="Snap", method="diff-in-diff", status="completed",
         metric="signups", point_estimate_pct=0.15, quality_score=0.7, verdict="significant_lift")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "synthesize", "--channel", "Snap"], tmp_path)
    assert result.returncode == 0
    assert "different metrics" not in result.stdout
    assert "13.5%" in result.stdout  # quality-weighted mean of 12% and 15% at equal weight


def test_metric_filter_restricts_synthesis_to_one_metric(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="Meta", method="geo-lift", status="completed",
         metric="signups", point_estimate_pct=0.14, quality_score=0.8, verdict="significant_lift")
    _add(run, ledger_path, tmp_path, channel="Meta", method="diff-in-diff", status="completed",
         metric="revenue", point_estimate_pct=0.11, quality_score=0.8, verdict="significant_lift")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "synthesize", "--channel", "Meta",
                               "--metric", "signups"], tmp_path)
    assert result.returncode == 0
    assert "different metrics" not in result.stdout
    assert "14.0%" in result.stdout
    assert "revenue" not in result.stdout.lower()


def test_planned_entries_are_excluded_from_synthesis(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="Meta", method="geo-lift", status="planned", metric="signups")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "synthesize", "--channel", "Meta"], tmp_path)
    assert result.returncode == 0
    assert "No completed entries" in result.stdout


# --- markets/dates and check-collisions -------------------------------------

def test_bad_date_format_is_rejected(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--ledger-path", str(ledger_path), "add", "--channel", "Meta", "--method", "geo-lift",
            "--status", "planned", "--start-date", "03/01/2026"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode != 0


def test_start_date_after_end_date_is_rejected(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--ledger-path", str(ledger_path), "add", "--channel", "Meta", "--method", "geo-lift",
            "--status", "planned", "--start-date", "2026-05-01", "--end-date", "2026-04-01"]
    result = run("ledger.py", args, tmp_path)
    assert result.returncode != 0


def test_check_collisions_with_nothing_active_does_not_crash(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "check-collisions"], tmp_path)
    assert result.returncode == 0
    assert "No planned/running" in result.stdout


def test_overlapping_markets_and_dates_across_channels_is_flagged(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="YouTube", method="geo-lift", status="planned",
         markets="Columbus,Dayton", start_date="2026-03-01", end_date="2026-04-15")
    _add(run, ledger_path, tmp_path, channel="Meta", method="holdout-psa", status="running",
         markets="Columbus,Akron", start_date="2026-03-15", end_date="2026-05-01")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "check-collisions"], tmp_path)
    assert result.returncode == 0
    assert "COLLISION" in result.stdout
    assert "Columbus" in result.stdout


def test_same_markets_non_overlapping_dates_is_not_flagged(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="YouTube", method="geo-lift", status="planned",
         markets="Columbus", start_date="2026-01-01", end_date="2026-02-01")
    _add(run, ledger_path, tmp_path, channel="Meta", method="holdout-psa", status="planned",
         markets="Columbus", start_date="2026-06-01", end_date="2026-07-01")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "check-collisions"], tmp_path)
    assert result.returncode == 0
    assert "COLLISION" not in result.stdout


def test_non_overlapping_markets_is_not_flagged(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="YouTube", method="geo-lift", status="planned",
         markets="Columbus", start_date="2026-03-01", end_date="2026-04-01")
    _add(run, ledger_path, tmp_path, channel="Meta", method="holdout-psa", status="planned",
         markets="Dayton", start_date="2026-03-01", end_date="2026-04-01")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "check-collisions"], tmp_path)
    assert result.returncode == 0
    assert "COLLISION" not in result.stdout


def test_completed_entries_are_not_checked_for_collisions(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="YouTube", method="geo-lift", status="completed",
         markets="Columbus", start_date="2026-03-01", end_date="2026-04-01")
    _add(run, ledger_path, tmp_path, channel="Meta", method="holdout-psa", status="completed",
         markets="Columbus", start_date="2026-03-01", end_date="2026-04-01")
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "check-collisions"], tmp_path)
    assert result.returncode == 0
    assert "No planned/running" in result.stdout


# --- dashboard-data ----------------------------------------------------------

def test_dashboard_data_on_empty_ledger_does_not_crash(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    out_file = tmp_path / "dash.json"
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "dashboard-data", "--out", str(out_file)], tmp_path)
    assert result.returncode == 0
    bundle = json.loads(out_file.read_text())
    assert bundle["channels"] == []
    assert bundle["timeline"] == []
    assert bundle["collisions"] == []


def test_dashboard_data_groups_by_channel_and_metric(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="TikTok", method="geo-lift", status="completed",
         metric="signups", point_estimate_pct=0.10, quality_score=0.6, verdict="inconclusive")
    _add(run, ledger_path, tmp_path, channel="TikTok", method="diff-in-diff", status="completed",
         metric="signups", point_estimate_pct=0.14, quality_score=0.75, verdict="significant_lift")
    out_file = tmp_path / "dash.json"
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "dashboard-data", "--out", str(out_file)], tmp_path)
    assert result.returncode == 0
    bundle = json.loads(out_file.read_text())
    assert len(bundle["channels"]) == 1
    assert bundle["channels"][0]["channel"] == "TikTok"
    assert len(bundle["channels"][0]["metrics"]) == 1
    assert bundle["channels"][0]["metrics"][0]["n_tests"] == 2
    assert len(bundle["timeline"]) == 2


def test_dashboard_data_includes_collisions(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="YouTube", method="geo-lift", status="planned",
         markets="Columbus,Dayton", start_date="2026-03-01", end_date="2026-04-15")
    _add(run, ledger_path, tmp_path, channel="Meta", method="holdout-psa", status="running",
         markets="Columbus,Akron", start_date="2026-03-15", end_date="2026-05-01")
    out_file = tmp_path / "dash.json"
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "dashboard-data", "--out", str(out_file)], tmp_path)
    assert result.returncode == 0
    bundle = json.loads(out_file.read_text())
    assert len(bundle["collisions"]) == 1
    assert bundle["collisions"][0]["shared_markets"] == ["Columbus"]
    assert bundle["collisions"][0]["cross_channel"] is True


def test_dashboard_data_without_out_prints_json(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    result = run("ledger.py", ["--ledger-path", str(ledger_path), "dashboard-data"], tmp_path)
    assert result.returncode == 0
    bundle = json.loads(result.stdout)
    assert "channels" in bundle
