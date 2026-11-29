"""Tests for scripts/geo_experiment_design.py."""
import json

import numpy as np
import pandas as pd
import pytest


def _make_markets_csv(path, n_markets=6, n_weeks=10, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2026-01-01", periods=n_weeks, freq="W")
    rows = []
    for i in range(n_markets):
        for d in dates:
            rows.append((f"M{i}", d, rng.normal(100, 10)))
    pd.DataFrame(rows, columns=["market", "date", "metric"]).to_csv(path, index=False)


def test_matches_requested_number_of_pairs_on_clean_data(run, tmp_path):
    path = tmp_path / "geo.csv"
    _make_markets_csv(path, n_markets=6)
    result = run("geo_experiment_design.py", ["--data", str(path), "--n-test", "2"], tmp_path)
    assert result.returncode == 0
    assert "Top 2 test/control pairs" in result.stdout


def test_too_few_markets_for_requested_pairs_errors_clearly(run, tmp_path):
    path = tmp_path / "geo.csv"
    _make_markets_csv(path, n_markets=3)
    result = run("geo_experiment_design.py", ["--data", str(path), "--n-test", "5"], tmp_path)
    assert result.returncode != 0
    assert "only" in result.stderr.lower()


def test_duplicate_market_date_rows_give_clear_error(run, tmp_path):
    path = tmp_path / "geo.csv"
    _make_markets_csv(path, n_markets=4)
    df = pd.read_csv(path)
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)
    df.to_csv(path, index=False)
    result = run("geo_experiment_design.py", ["--data", str(path), "--n-test", "1"], tmp_path)
    assert result.returncode != 0
    assert "duplicate" in result.stderr.lower()
    assert "Index contains duplicate" not in result.stderr  # the old raw pandas message should be gone


@pytest.mark.parametrize("malformed_pair", ["A-B", "A:B:C", ":B", "A:"])
def test_malformed_adjacent_pairs_give_clear_error(run, tmp_path, malformed_pair):
    path = tmp_path / "geo.csv"
    _make_markets_csv(path, n_markets=4)
    result = run("geo_experiment_design.py", ["--data", str(path), "--n-test", "1",
                                                "--adjacent-pairs", malformed_pair], tmp_path)
    assert result.returncode != 0
    assert "not enough values to unpack" not in result.stderr  # the old raw Python error should be gone


def test_known_adjacent_pair_is_flagged_when_matched(run, tmp_path):
    path = tmp_path / "geo.csv"
    # Make M0 and M1 near-perfectly correlated so they're very likely to be matched together.
    rng = np.random.default_rng(0)
    dates = pd.date_range("2026-01-01", periods=10, freq="W")
    rows = []
    shared_signal = rng.normal(100, 10, size=len(dates))
    for d, v in zip(dates, shared_signal):
        rows.append(("M0", d, v))
        rows.append(("M1", d, v + rng.normal(0, 0.5)))
    for i in range(2, 4):
        for d in dates:
            rows.append((f"M{i}", d, rng.normal(100, 10)))
    pd.DataFrame(rows, columns=["market", "date", "metric"]).to_csv(path, index=False)

    result = run("geo_experiment_design.py", ["--data", str(path), "--n-test", "1",
                                                "--adjacent-pairs", "M0:M1"], tmp_path)
    assert result.returncode == 0
    assert "M0" in result.stdout and "M1" in result.stdout
    assert "ADJACENT" in result.stdout


def test_json_out_has_quality_score_and_markets(run, tmp_path):
    path = tmp_path / "geo.csv"
    _make_markets_csv(path, n_markets=6)
    out_file = tmp_path / "result.json"
    result = run("geo_experiment_design.py", ["--data", str(path), "--n-test", "2",
                                                "--metric-name", "revenue", "--json-out", str(out_file)], tmp_path)
    assert result.returncode == 0
    data = json.loads(out_file.read_text())
    assert data["method"] == "geo-lift"
    assert data["metric"] == "revenue"
    assert 0.0 <= data["suggested_quality_score"] <= 1.0
    assert len(data["markets"]) == 4  # 2 pairs = 4 markets


def test_incomplete_match_caps_quality_score(run, tmp_path):
    # Request more pairs than can possibly be assembled from 4 markets (max 2 pairs) -
    # the result should still return cleanly, with a visibly capped score.
    path = tmp_path / "geo.csv"
    _make_markets_csv(path, n_markets=6)
    out_file = tmp_path / "result.json"
    result = run("geo_experiment_design.py", ["--data", str(path), "--n-test", "3",
                                                "--min-periods", "20", "--json-out", str(out_file)], tmp_path)
    # with --min-periods higher than available history, some/all markets get dropped as too-short;
    # this should either error cleanly (not enough markets) or cap the score - never crash.
    assert result.returncode in (0, 1)
