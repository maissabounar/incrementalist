"""Tests for scripts/export_mmm_priors.py."""
import json


def _add(run, ledger_path, cwd, **kwargs):
    args = ["--ledger-path", str(ledger_path), "add"]
    for key, value in kwargs.items():
        args += [f"--{key.replace('_', '-')}", str(value)]
    result = run("ledger.py", args, cwd)
    assert result.returncode == 0, result.stderr


def test_single_test_channel_gets_wide_heuristic_uncertainty(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="Meta", method="holdout-psa", status="completed",
         metric="signups", point_estimate_pct=0.08, quality_score=0.9, verdict="significant_lift")
    out_file = tmp_path / "priors.json"
    result = run("export_mmm_priors.py", ["--ledger-path", str(ledger_path), "--out", str(out_file)], tmp_path)
    assert result.returncode == 0
    priors = json.loads(out_file.read_text())
    assert len(priors) == 1
    assert priors[0]["n_tests"] == 1
    assert priors[0]["prior_sd_pct"] > 0.03  # heuristically wide, not falsely precise


def test_multi_test_channel_uses_empirical_spread(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    _add(run, ledger_path, tmp_path, channel="YouTube", method="geo-lift", status="completed",
         metric="signups", point_estimate_pct=0.12, quality_score=0.8, verdict="significant_lift")
    _add(run, ledger_path, tmp_path, channel="YouTube", method="diff-in-diff", status="completed",
         metric="signups", point_estimate_pct=0.15, quality_score=0.75, verdict="significant_lift")
    out_file = tmp_path / "priors.json"
    result = run("export_mmm_priors.py", ["--ledger-path", str(ledger_path), "--out", str(out_file)], tmp_path)
    assert result.returncode == 0
    priors = json.loads(out_file.read_text())
    assert len(priors) == 1
    assert priors[0]["n_tests"] == 2
    assert priors[0]["prior_mean_pct"] == 0.135


def test_low_quality_entries_are_excluded_by_default(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    args = ["--ledger-path", str(ledger_path), "add", "--channel", "TikTok", "--method", "geo-lift",
            "--status", "completed", "--metric", "signups", "--point-estimate-pct", "0.5",
            "--quality-score", "0.3", "--verdict", "inconclusive", "--allow-unusual-magnitude"]
    add_result = run("ledger.py", args, tmp_path)
    assert add_result.returncode == 0, add_result.stderr
    out_file = tmp_path / "priors.json"
    result = run("export_mmm_priors.py", ["--ledger-path", str(ledger_path), "--out", str(out_file)], tmp_path)
    assert result.returncode == 0
    assert json.loads(out_file.read_text()) == []
    assert "No completed entries" in result.stdout


def test_empty_ledger_does_not_crash(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    result = run("export_mmm_priors.py", ["--ledger-path", str(ledger_path)], tmp_path)
    assert result.returncode == 0
    assert "Nothing to export" in result.stdout


def test_invalid_min_quality_is_rejected(run, tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    result = run("export_mmm_priors.py", ["--ledger-path", str(ledger_path), "--min-quality", "1.5"], tmp_path)
    assert result.returncode != 0
