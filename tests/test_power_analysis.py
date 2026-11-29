"""Tests for scripts/power_analysis.py - both the pure math (imported directly) and
the CLI's input validation (run as a subprocess, since that's what actually catches
the garbage-output bugs: inf%, nan%, a misleading 0.0% MDE, or a raw traceback)."""
import math

import pytest

import power_analysis as pa


def test_mde_continuous_matches_known_formula():
    # Textbook two-sample MDE at alpha=0.05, power=0.8: MDE = (z_alpha + z_power) * SE
    z_alpha, z_power = pa.z_scores(0.05, 0.8)
    mde = pa.mde_continuous(std=100, n_per_group=50, z_alpha=z_alpha, z_power=z_power)
    se = 100 * math.sqrt(2 / 50)
    assert mde == pytest.approx(se * (z_alpha + z_power))


def test_n_for_mde_continuous_is_inverse_of_mde_continuous():
    z_alpha, z_power = pa.z_scores(0.05, 0.8)
    std = 80.0
    target_mde_abs = 25.0
    n = pa.n_for_mde_continuous(std, target_mde_abs, z_alpha, z_power)
    mde_back = pa.mde_continuous(std, n, z_alpha, z_power)
    assert mde_back == pytest.approx(target_mde_abs, rel=1e-6)


def test_more_units_means_smaller_mde():
    z_alpha, z_power = pa.z_scores(0.05, 0.8)
    mde_small_n = pa.mde_continuous(100, 10, z_alpha, z_power)
    mde_large_n = pa.mde_continuous(100, 1000, z_alpha, z_power)
    assert mde_large_n < mde_small_n


def test_conversion_mde_requires_rate_between_0_and_1():
    z_alpha, z_power = pa.z_scores(0.05, 0.8)
    mde = pa.mde_conversion(base_rate=0.05, n_per_group=1000, z_alpha=z_alpha, z_power=z_power)
    assert mde > 0


# --- CLI-level tests: these are what actually catch the "silently garbage" bugs ----

VALID_ARGS = ["--metric-type", "continuous", "--baseline-mean", "400", "--baseline-std", "80", "--n-units", "7"]


def test_valid_input_runs_cleanly(run, tmp_path):
    result = run("power_analysis.py", VALID_ARGS, tmp_path)
    assert result.returncode == 0
    assert "%" in result.stdout
    assert "inf" not in result.stdout.lower()
    assert "nan" not in result.stdout.lower()


def test_zero_baseline_mean_is_rejected(run, tmp_path):
    args = ["--metric-type", "continuous", "--baseline-mean", "0", "--baseline-std", "80", "--n-units", "7"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0
    assert "baseline-mean" in result.stderr


def test_negative_baseline_mean_is_rejected(run, tmp_path):
    args = ["--metric-type", "continuous", "--baseline-mean", "-100", "--baseline-std", "80", "--n-units", "7"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0


def test_zero_n_units_is_rejected(run, tmp_path):
    args = ["--metric-type", "continuous", "--baseline-mean", "400", "--baseline-std", "80", "--n-units", "0"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0
    assert "n-units" in result.stderr


def test_negative_n_units_is_rejected(run, tmp_path):
    args = ["--metric-type", "continuous", "--baseline-mean", "400", "--baseline-std", "80", "--n-units", "-5"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0


def test_zero_baseline_std_is_rejected(run, tmp_path):
    args = ["--metric-type", "continuous", "--baseline-mean", "400", "--baseline-std", "0", "--n-units", "7"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0
    assert "baseline-std" in result.stderr


def test_power_of_one_is_rejected(run, tmp_path):
    args = VALID_ARGS + ["--power", "1.0"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0
    assert "power" in result.stderr


def test_alpha_of_zero_is_rejected(run, tmp_path):
    args = VALID_ARGS + ["--alpha", "0"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0
    assert "alpha" in result.stderr


def test_conversion_rate_must_be_between_0_and_1(run, tmp_path):
    args = ["--metric-type", "conversion", "--baseline-mean", "0", "--n-units", "100"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0
    assert "baseline-mean" in result.stderr


def test_both_n_units_and_target_mde_is_rejected(run, tmp_path):
    args = ["--metric-type", "continuous", "--baseline-mean", "400", "--baseline-std", "80",
            "--n-units", "7", "--target-mde", "0.1"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode != 0


def test_duration_weeks_pooling_gives_optimistic_and_conservative_mde(run, tmp_path):
    args = ["--metric-type", "continuous", "--baseline-mean", "400", "--baseline-std", "80",
            "--n-units", "7", "--duration-weeks", "10"]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode == 0
    assert "optimistic" in result.stdout.lower()
    assert "conservative" in result.stdout.lower()


def test_json_out_writes_valid_json_with_both_mde_values(run, tmp_path):
    out_file = tmp_path / "result.json"
    args = VALID_ARGS + ["--duration-weeks", "10", "--metric-name", "signups", "--json-out", str(out_file)]
    result = run("power_analysis.py", args, tmp_path)
    assert result.returncode == 0
    assert out_file.exists()

    import json
    data = json.loads(out_file.read_text())
    assert data["metric"] == "signups"
    assert 0 < data["mde_optimistic_pct"] < data["mde_conservative_pct"]
