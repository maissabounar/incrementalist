"""Tests for scripts/natural_experiment_miner.py."""
import numpy as np
import pandas as pd
import pytest

import natural_experiment_miner as nem


def test_find_pause_episodes_detects_a_sustained_drop():
    rng = np.random.default_rng(0)
    dates = pd.date_range("2026-01-05", periods=20, freq="W-MON")
    values = rng.normal(1000, 20, size=20)
    values[8:14] *= 0.05  # a 6-week pause starting week 8
    episodes = nem.find_pause_episodes(pd.Series(values), dates, baseline_weeks=6, drop_threshold=0.3, min_weeks=3)
    assert len(episodes) == 1
    start, end = episodes[0]
    assert start >= dates[7]
    assert end <= dates[14]


def test_find_pause_episodes_ignores_a_single_dip_below_min_weeks():
    rng = np.random.default_rng(1)
    dates = pd.date_range("2026-01-05", periods=20, freq="W-MON")
    values = rng.normal(1000, 20, size=20)
    values[10] *= 0.05  # one noisy week, not a real pause
    episodes = nem.find_pause_episodes(pd.Series(values), dates, baseline_weeks=6, drop_threshold=0.3, min_weeks=3)
    assert episodes == []


def _make_panel(n_units=3, n_weeks=20, pause_unit=None, pause_start=None, pause_len=0, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2026-01-05", periods=n_weeks, freq="W-MON")
    rows = []
    for i in range(n_units):
        unit = f"U{i}"
        for j, d in enumerate(dates):
            spend = rng.normal(1000, 30)
            metric = rng.normal(500, 20)
            if unit == pause_unit and pause_start <= j < pause_start + pause_len:
                spend *= 0.03
            rows.append((unit, d, max(spend, 0), metric))
    return pd.DataFrame(rows, columns=["unit", "date", "spend", "metric"])


def test_cli_finds_injected_pause_and_suggests_controls(run, tmp_path):
    df = _make_panel(n_units=3, n_weeks=24, pause_unit="U0", pause_start=10, pause_len=5, seed=2)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    result = run("natural_experiment_miner.py", ["--data", str(path)], tmp_path)
    assert result.returncode == 0
    assert "U0" in result.stdout
    assert "U1" in result.stdout and "U2" in result.stdout  # suggested as controls


def test_cli_reports_nothing_found_when_no_pause_exists(run, tmp_path):
    df = _make_panel(n_units=3, n_weeks=20, pause_unit=None, pause_start=0, pause_len=0, seed=3)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    result = run("natural_experiment_miner.py", ["--data", str(path)], tmp_path)
    assert result.returncode == 0
    assert "No candidate natural experiments found" in result.stdout


def test_duplicate_rows_are_rejected(run, tmp_path):
    df = _make_panel(n_units=2, n_weeks=10, seed=4)
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    result = run("natural_experiment_miner.py", ["--data", str(path)], tmp_path)
    assert result.returncode != 0


def test_single_unit_is_rejected(run, tmp_path):
    df = _make_panel(n_units=1, n_weeks=10, seed=5)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    result = run("natural_experiment_miner.py", ["--data", str(path)], tmp_path)
    assert result.returncode != 0


@pytest.mark.parametrize("flag,value", [("--drop-threshold", "1.5"), ("--min-weeks", "1"), ("--baseline-weeks", "1")])
def test_invalid_thresholds_are_rejected(run, tmp_path, flag, value):
    df = _make_panel(n_units=2, n_weeks=10, seed=6)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    result = run("natural_experiment_miner.py", ["--data", str(path), flag, value], tmp_path)
    assert result.returncode != 0
