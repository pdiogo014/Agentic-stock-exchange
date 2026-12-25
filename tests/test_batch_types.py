"""Step 6 of phase 3: run the mixed market over many seeds and average each type of agent."""
import json
import statistics

import pytest

from src.analysis.batch import average, average_profile, average_types, measure_types
from src.analysis.metrics import metrics_by_type
from src.analysis.stylized import abs_return_profile, summary
from src.market.scenario import default_market
from tools.run_mixed import cell, main

TYPES = {"liquidity", "flow", "value", "momentum", "reversion", "maker"}


@pytest.fixture(scope="module")
def rows():
    return measure_types(seeds=[1, 2], steps=1500, every=10, max_lag=10)


# measure_types


def test_one_row_per_seed(rows):
    assert [row["seed"] for row in rows] == [1, 2]
    for row in rows:
        assert set(row) == {"seed", "types", "trading", "mid", "profile"}
        assert set(row["types"]) == TYPES
        assert set(row["trading"]) == TYPES
        assert len(row["profile"]) == 10


def test_rows_are_the_mixed_market(rows):
    sim = default_market(seed=2, n_momentum=5, n_reversion=5, n_maker=1)
    sim.run(1500)
    snaps = sim.recorder.snapshots
    assert rows[1]["types"] == metrics_by_type(snaps, every=10)
    assert rows[1]["trading"] == metrics_by_type(snaps, every=10, trading=True)
    assert rows[1]["mid"] == summary(snaps, every=10, price="mid")
    assert rows[1]["profile"] == abs_return_profile(snaps, every=10, price="mid", max_lag=10)


def test_agent_counts_can_change():
    rows = measure_types(seeds=[1], steps=600, n_momentum=2, n_reversion=0, n_maker=3)
    types = rows[0]["types"]
    assert set(types) == {"liquidity", "flow", "value", "momentum", "maker"}
    assert types["momentum"]["agents"] == 2
    assert types["maker"]["agents"] == 3


def test_measure_types_is_reproducible(rows):
    assert measure_types(seeds=[1, 2], steps=1500, every=10, max_lag=10) == rows


# average_types


def row(seed, profit, sharpe):
    return {"seed": seed, "types": {"x": {"profit": profit, "sharpe": sharpe}}}


def test_average_types_gives_mean_and_sd():
    made_up = [row(1, 10, 1.0), row(2, 30, 3.0)]
    result = average_types(made_up)
    assert result["x"]["profit"] == {"mean": pytest.approx(20), "sd": pytest.approx(10)}
    assert result["x"]["sharpe"] == {"mean": pytest.approx(2.0), "sd": pytest.approx(1.0)}


def test_average_types_skips_none():
    made_up = [row(1, 10, None), row(2, 30, 3.0), row(3, 20, 5.0)]
    result = average_types(made_up)
    assert result["x"]["sharpe"] == {"mean": pytest.approx(4.0), "sd": pytest.approx(1.0)}


def test_average_types_reads_the_key_it_is_given():
    made_up = [
        {"seed": 1, "types": {"x": {"profit": 1}}, "trading": {"x": {"profit": 10}}},
        {"seed": 2, "types": {"x": {"profit": 3}}, "trading": {"x": {"profit": 30}}},
    ]
    assert average_types(made_up)["x"]["profit"]["mean"] == pytest.approx(2)
    assert average_types(made_up, "trading")["x"]["profit"]["mean"] == pytest.approx(20)


def test_new_agents_are_the_same_in_both(rows):
    # they start with no shares, so trading equity is equity
    for t in ["momentum", "reversion", "maker"]:
        assert rows[0]["trading"][t] == rows[0]["types"][t]


def test_average_types_all_none():
    made_up = [row(1, 10, None), row(2, 30, None)]
    assert average_types(made_up)["x"]["sharpe"] == {"mean": None, "sd": None}


def test_average_types_of_real_rows(rows):
    result = average_types(rows)
    assert set(result) == TYPES
    values = [r["types"]["value"]["profit_pct"] for r in rows]
    assert result["value"]["profit_pct"]["mean"] == pytest.approx(sum(values) / 2)
    assert result["value"]["profit_pct"]["sd"] == pytest.approx(statistics.pstdev(values))
    assert result["maker"]["agents"] == {"mean": 1, "sd": 0}


# The script


def test_cell():
    assert cell({"mean": 1.23456, "sd": 0.5}) == "1.235 ± 0.500"
    assert cell({"mean": None, "sd": None}) == "-"


def test_script_writes_the_table(tmp_path, capsys):
    main(["--seeds", "2", "--minutes", "1", "--max-lag", "5", "--out", str(tmp_path)])
    with open(tmp_path / "mixed.json") as f:
        table = json.load(f)
    assert table["seeds"] == [1, 2]
    assert table["minutes"] == 1
    assert table["agents"] == {"momentum": 5, "reversion": 5, "maker": 1}
    expected = measure_types(seeds=[1, 2], steps=600, every=10, max_lag=5)
    assert table["rows"] == json.loads(json.dumps(expected))
    assert set(table["average"]) == {"types", "trading", "mid", "profile"}
    assert set(table["average"]["types"]) == TYPES
    assert set(table["average"]["trading"]) == TYPES
    assert table["average"]["mid"] == pytest.approx(average(expected, "mid"))
    assert table["average"]["profile"] == pytest.approx(average_profile(expected))
    out = capsys.readouterr().out
    assert "trading equity" in out
    for t in TYPES:
        assert t + " |" in out


def test_script_agent_counts(tmp_path):
    main(["--seeds", "1", "--minutes", "1", "--max-lag", "5", "--maker", "0", "--out", str(tmp_path)])
    with open(tmp_path / "mixed.json") as f:
        table = json.load(f)
    assert "maker" not in table["average"]["types"]
