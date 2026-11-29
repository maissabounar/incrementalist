"""Tests for scripts/diff_in_diff.py."""
import json

import numpy as np
import pandas as pd
import pytest

import diff_in_diff as did


def test_quality_score_rewards_passing_checks_and_enough_units():
    score_best, _ = did.quality_score(pre_trends_pass=True, n_units=10)
    score_worst, _ = did.quality_score(pre_trends_pass=False, n_units=2)
    assert score_best == 1.0
    assert score_worst < score_best
    assert 0.0 <= score_worst <= 1.0


def test_quality_score_treats_unknown_pre_trends_like_a_failure():
    score_failed, _ = did.quality_score(pre_trends_pass=False, n_units=10)
    score_unknown, _ = did.quality_score(pre_trends_pass=None, n_units=10)
    assert score_failed == score_unknown


def _make_panel(n_units_per_group: int, n_weeks: int, true_lift: float, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2026-01-05", periods=n_weeks, freq="W-MON")
    treat_date = dates[n_weeks // 2]
    rows = []
    for g in range(n_units_per_group):
        for group, unit_id in (("test", f"T{g}"), ("control", f"C{g}")):
            base = rng.uniform(800, 1200)
            for i, d in enumerate(dates):
                val = base + rng.normal(0, 20)
                if group == "test" and d >= treat_date:
                    val *= 1 + true_lift
                rows.append((unit_id, d, group, val))
    df = pd.DataFrame(rows, columns=["unit", "date", "group", "metric"])
    return df, treat_date


@pytest.fixture
def panel_csv(tmp_path):
    df, treat_date = _make_panel(n_units_per_group=4, n_weeks=16, true_lift=0.12, seed=42)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    return path, treat_date


def test_recovers_known_injected_effect_within_tolerance(run, panel_csv):
    path, treat_date = panel_csv
    result = run("diff_in_diff.py", ["--data", str(path), "--treatment-date", str(treat_date.date()),
                                      "--unit-fixed-effects"], path.parent)
    assert result.returncode == 0
    assert "PASS" in result.stdout  # parallel trends should pass on this clean synthetic data
    # true lift is 12%; a correctly-wired regression should land within a few points of it
    import re
    m = re.search(r"relative to control pre-period mean\): ([\d.]+)%", result.stdout)
    assert m is not None
    assert 5.0 < float(m.group(1)) < 20.0


def test_few_units_falls_back_to_robust_se_with_warning(run, tmp_path):
    df, treat_date = _make_panel(n_units_per_group=1, n_weeks=10, true_lift=0.1, seed=1)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    result = run("diff_in_diff.py", ["--data", str(path), "--treatment-date", str(treat_date.date())], tmp_path)
    assert result.returncode == 0
    assert "WARNING" in result.stdout
    assert "HC1" in result.stdout or "cluster-robust" in result.stdout.lower()
    # CI must not be degenerate (a single repeated value) - this was the original numpy.bool_ bug's symptom
    import re
    m = re.search(r"95% CI \[([-\d.]+), ([-\d.]+)\]", result.stdout)
    assert m is not None
    assert float(m.group(1)) != float(m.group(2))


def test_duplicate_unit_date_rows_are_rejected_not_silently_double_counted(run, tmp_path):
    df, treat_date = _make_panel(n_units_per_group=3, n_weeks=10, true_lift=0.1, seed=2)
    dup_row = df.iloc[[0]]
    df = pd.concat([df, dup_row], ignore_index=True)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    result = run("diff_in_diff.py", ["--data", str(path), "--treatment-date", str(treat_date.date())], tmp_path)
    assert result.returncode != 0
    assert "duplicate" in result.stderr.lower() or "duplicate" in result.stdout.lower()


def test_unknown_group_value_is_rejected(run, tmp_path):
    df, treat_date = _make_panel(n_units_per_group=3, n_weeks=10, true_lift=0.1, seed=3)
    df.loc[0, "group"] = "Test"  # wrong case - only lowercase "test"/"control" are accepted
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    result = run("diff_in_diff.py", ["--data", str(path), "--treatment-date", str(treat_date.date())], tmp_path)
    assert result.returncode != 0


def test_json_out_schema_and_quality_score(run, tmp_path):
    df, treat_date = _make_panel(n_units_per_group=4, n_weeks=16, true_lift=0.12, seed=42)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    out_file = tmp_path / "result.json"
    result = run("diff_in_diff.py", ["--data", str(path), "--treatment-date", str(treat_date.date()),
                                      "--unit-fixed-effects", "--metric-name", "signups",
                                      "--json-out", str(out_file)], tmp_path)
    assert result.returncode == 0
    data = json.loads(out_file.read_text())
    assert data["method"] == "diff-in-diff"
    assert data["metric"] == "signups"
    assert data["pre_trends_pass"] is True
    assert isinstance(data["suggested_quality_score"], float)
    assert 0.0 <= data["suggested_quality_score"] <= 1.0
    # must be JSON-native bool/int, not a numpy type that would have failed json.dump before the fix
    assert isinstance(data["pre_trends_pass"], bool)
    assert isinstance(data["n_units_per_group"], int)
