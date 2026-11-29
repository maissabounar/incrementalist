"""Tests for the --plot-out flag on diff_in_diff.py and synthetic_control.py."""
import numpy as np
import pandas as pd
import pytest


def _make_panel(n_units_per_group=4, n_weeks=16, true_lift=0.12, seed=42):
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
    return pd.DataFrame(rows, columns=["unit", "date", "group", "metric"]), treat_date


def _make_markets(n_donors=4, n_weeks=12, true_lift=0.15, seed=7):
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
    return pd.DataFrame(rows, columns=["unit", "date", "metric"]), treat_date


def test_diff_in_diff_plot_out_writes_a_real_png(run, tmp_path):
    df, treat_date = _make_panel()
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    plot_path = tmp_path / "plot.png"
    result = run("diff_in_diff.py", ["--data", str(path), "--treatment-date", str(treat_date.date()),
                                      "--plot-out", str(plot_path)], tmp_path)
    assert result.returncode == 0
    assert plot_path.exists()
    assert plot_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"  # real PNG magic bytes, not an empty/corrupt file


def test_synthetic_control_plot_out_writes_a_real_png(run, tmp_path):
    df, treat_date = _make_markets()
    path = tmp_path / "geo.csv"
    df.to_csv(path, index=False)
    plot_path = tmp_path / "plot.png"
    result = run("synthetic_control.py", ["--data", str(path), "--treated-unit", "TREATED",
                                           "--treatment-date", str(treat_date.date()),
                                           "--plot-out", str(plot_path)], tmp_path)
    assert result.returncode == 0
    assert plot_path.exists()
    assert plot_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_synthetic_control_plot_covers_pre_and_post_period():
    # Regression test for a real bug: path_plot() defaults to only the pre-period (the
    # optimization window) unless time_period is passed explicitly, so the post-period -
    # the whole point of the chart - silently never appeared. Check this directly against
    # the plotted line's data, not a fuzzy proxy like file size.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import synthetic_control as sc

    df, treat_date = _make_markets(n_weeks=12)
    all_dates = sorted(pd.to_datetime(df["date"]).unique())
    date_to_t = {d: i for i, d in enumerate(all_dates)}
    df2 = pd.DataFrame({"unit": df["unit"], "t": pd.to_datetime(df["date"]).map(date_to_t), "metric": df["metric"]})
    pre_times = [date_to_t[d] for d in all_dates if d < treat_date]
    post_times = [date_to_t[d] for d in all_dates if d >= treat_date]
    donor_pool = [u for u in df2["unit"].unique() if u != "TREATED"]
    _, _, _, synth = sc.fit_scm(df2, "TREATED", donor_pool, pre_times, post_times)

    fig, ax = synth.path_plot(time_period=pre_times + post_times, treatment_time=post_times[0])
    n_points_full_range = len(ax.lines[0].get_xdata())
    plt.close(fig)

    fig2, ax2 = synth.path_plot(treatment_time=post_times[0])  # no time_period passed - the buggy default
    n_points_default = len(ax2.lines[0].get_xdata())
    plt.close(fig2)

    assert n_points_full_range == len(pre_times) + len(post_times)
    assert n_points_default == len(pre_times)  # documents pysyncon's default; our script must not rely on it
    assert n_points_full_range > n_points_default
