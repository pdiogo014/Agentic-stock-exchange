"""Step 9 of phase 2: run the default market over many seeds and keep the measures."""
import json

import pytest

from src.analysis.batch import average, measure, steps_for
from src.analysis.stylized import summary
from src.market.scenario import default_market
from tools.run_market import main

MEASURES = {"kurtosis", "acf_returns", "acf_abs_returns", "mean_spread", "two_sided"}


# steps_for


def test_one_minute_is_600_steps():
    assert steps_for(1) == 600


def test_one_hour_is_36000_steps():
    assert steps_for(60) == 36_000


# measure


@pytest.fixture(scope="module")
def rows():
    return measure(seeds=[1, 2], steps=2000, every=10)


def test_one_row_per_seed(rows):
    assert [row["seed"] for row in rows] == [1, 2]


def test_each_row_has_last_and_mid(rows):
    for row in rows:
        assert set(row) == {"seed", "last", "mid"}
        assert set(row["last"]) == MEASURES
        assert set(row["mid"]) == MEASURES


def test_rows_are_the_summary_of_the_default_market(rows):
    sim = default_market(seed=2)
    sim.run(2000)
    assert rows[1]["last"] == summary(sim.recorder.snapshots, every=10, price="last")
    assert rows[1]["mid"] == summary(sim.recorder.snapshots, every=10, price="mid")


def test_measure_is_reproducible(rows):
    assert measure(seeds=[1, 2], steps=2000, every=10) == rows


# average


def test_average_over_rows():
    made_up = [
        {"seed": 1, "last": {"kurtosis": 1.0, "acf_returns": -0.2}, "mid": {}},
        {"seed": 2, "last": {"kurtosis": 3.0, "acf_returns": -0.4}, "mid": {}},
    ]
    assert average(made_up, "last") == pytest.approx({"kurtosis": 2.0, "acf_returns": -0.3})


def test_average_of_real_rows_has_every_measure(rows):
    assert set(average(rows, "mid")) == MEASURES


# The script


def test_script_writes_the_table(tmp_path, capsys):
    main(["--seeds", "2", "--minutes", "1", "--every", "10", "--out", str(tmp_path)])
    with open(tmp_path / "stylized.json") as f:
        table = json.load(f)
    assert table["seeds"] == [1, 2]
    assert table["minutes"] == 1
    assert table["every"] == 10
    assert table["rows"] == measure(seeds=[1, 2], steps=600, every=10)
    assert set(table["average"]) == {"last", "mid"}
    assert table["average"]["last"] == pytest.approx(average(table["rows"], "last"))
    assert "kurtosis" in capsys.readouterr().out


def test_script_does_not_save_raw_runs_by_default(tmp_path):
    main(["--seeds", "1", "--minutes", "1", "--out", str(tmp_path)])
    assert not (tmp_path / "raw").exists()


def test_script_saves_raw_runs_when_asked(tmp_path):
    main(["--seeds", "2", "--minutes", "1", "--out", str(tmp_path), "--save"])
    for seed in [1, 2]:
        with open(tmp_path / "raw" / f"seed{seed}.json") as f:
            snapshots = json.load(f)
        assert len(snapshots) == 600
