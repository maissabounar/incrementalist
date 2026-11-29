"""Tests for scripts/synthetic_control.py. Kept to small donor pools and short
pre-periods on purpose - each placebo refit costs real wall-clock time, and CI
should stay fast."""
import json

import numpy as np
import pandas as pd
import pytest

import synthetic_control as sc


def test_quality_score_caps_at_low_value_when_placebo_is_degenerate():
    score, reasons = sc.quality_score(rel_pre_rmspe=0.01, pseudo_p=0.01, n_placebo_candidates=1)
    assert score <= 0.2
    assert any("degenerate" in r for r in reasons)


def test_quality_score_rewards_tight_fit_and_strong_placebo():
    score_good, _ = sc.quality_score(rel_pre_rmspe=0.02, pseudo_p=0.02, n_placebo_candidates=8)
    score_bad, _ = sc.quality_score(rel_pre_rmspe=0.3, pseudo_p=0.9, n_placebo_candidates=8)
    assert score_good > score_bad
    assert score_good == 1.0


def _make_markets(n_donors: int, n_weeks: int, true_lift: float, seed: int = 0):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2026-01-05", periods=n_weeks, freq="W-MON")
    treat_date = dates[n_weeks // 2]
    rows = []
    bases = rng.uniform(800, 1200, size=n_donors + 1)
    for i, base in enumerate(bases):
        unit = "TREATED" if i == 0 else f"D{i}"
        for d in dates:
            val = base + rng.normal(0, 15)
            if unit == "TREATED" and d >= treat_date:
                val *= 1 + true_lift
            rows.append((unit, d, val))
    df = pd.DataFrame(rows, columns=["unit", "date", "metric"])
    return df, treat_date


@pytest.fixture
def small_geo_csv(tmp_path):
    df, treat_date = _make_markets(n_donors=4, n_weeks=12, true_lift=0.15, seed=7)
    path = tmp_path / "geo.csv"
    df.to_csv(path, index=False)
    return path, treat_date


def test_donor_weights_sum_to_one(run, small_geo_csv):
    import re
    path, treat_date = small_geo_csv
    result = run("synthetic_control.py", ["--data", str(path), "--treated-unit", "TREATED",
                                           "--treatment-date", str(treat_date.date())], path.parent)
    assert result.returncode == 0
    weights = [float(m.group(1)) for m in re.finditer(r"^\s+D\d+:\s+([\d.]+)$", result.stdout, re.MULTILINE)]
    assert weights, "expected at least one donor weight line in output"
    assert sum(weights) == pytest.approx(1.0, abs=0.05)  # printed weights are rounded, allow slack


def test_single_donor_is_flagged_as_degenerate(run, tmp_path):
    df, treat_date = _make_markets(n_donors=1, n_weeks=10, true_lift=0.1, seed=3)
    path = tmp_path / "geo.csv"
    df.to_csv(path, index=False)
    result = run("synthetic_control.py", ["--data", str(path), "--treated-unit", "TREATED",
                                           "--treatment-date", str(treat_date.date())], tmp_path)
    assert result.returncode == 0
    assert "degenerate" in result.stdout.lower()


def test_duplicate_unit_time_rows_give_clear_error_not_a_raw_traceback(run, tmp_path):
    df, treat_date = _make_markets(n_donors=3, n_weeks=10, true_lift=0.1, seed=4)
    dup_row = df.iloc[[0]]
    df = pd.concat([df, dup_row], ignore_index=True)
    path = tmp_path / "geo.csv"
    df.to_csv(path, index=False)
    result = run("synthetic_control.py", ["--data", str(path), "--treated-unit", "TREATED",
                                           "--treatment-date", str(treat_date.date())], tmp_path)
    assert result.returncode != 0
    assert "Multiple rows found" in result.stderr or "duplicate" in result.stderr.lower()
    # must not be a bare unexplained Python traceback with no pysyncon-level message
    assert "ValueError" in result.stderr


def test_json_out_schema(run, small_geo_csv):
    path, treat_date = small_geo_csv
    out_file = path.parent / "result.json"
    result = run("synthetic_control.py", ["--data", str(path), "--treated-unit", "TREATED",
                                           "--treatment-date", str(treat_date.date()),
                                           "--metric-name", "revenue", "--json-out", str(out_file)], path.parent)
    assert result.returncode == 0
    data = json.loads(out_file.read_text())
    assert data["method"] == "synthetic-control"
    assert data["metric"] == "revenue"
    assert 0.0 <= data["suggested_quality_score"] <= 1.0
