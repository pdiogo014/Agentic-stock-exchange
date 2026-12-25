"""Experiments: the file that describes one, the run, the statistics and the result."""
import json
from dataclasses import replace

import pytest

from src.agents.mean_reversion import MeanReversionAgent
from src.analysis.metrics import curve_metrics
from src.experiment.config import Experiment, Point, load
from src.experiment.result import make_result, summarise
from src.experiment.run import run_point
from src.experiment.stats import LOST, NOT_SHOWN, SURVIVES, interval, verdict
from src.market.scenario import MARKET, REVERSION, crowd_market
from tools.experiment import main

TEXT = f"""
question = "Does it work?"
market = "{MARKET}"
hours = 0.05
warmup_minutes = 0.5
seeds = [1, 2]
delays_ms = [0, 400]
rivals = 2

[strategies.maker]
kind = "maker"

[strategies.reversion]
kind = "reversion"
window = 50
"""


def write(tmp_path, text=TEXT):
    path = tmp_path / "small.toml"
    path.write_text(text)
    return path


# The file


def test_load_reads_the_file(tmp_path):
    e = load(write(tmp_path))
    assert (e.name, e.seeds, e.delays_ms, e.rivals) == ("small", (1, 2), (0, 400), 2)
    assert list(e.all_seeds()) == [1, 2]


def test_the_settings_go_over_those_of_the_market(tmp_path):
    agent = load(write(tmp_path)).make_agent("reversion", "x")
    assert isinstance(agent, MeanReversionAgent)
    assert (agent.agent_id, agent.window, agent.quantity) == ("x", 50, REVERSION["quantity"])


def test_points_with_and_without_delay(tmp_path):
    points = [p for p in load(write(tmp_path)).points() if p.strategy == "maker"]
    assert [(p.condition, p.delay_ms) for p in points] == [("A", 0), ("C", 0), ("B", 400), ("C", 400), ("D", 400)]


def test_the_fastest_can_have_a_delay_too(tmp_path):
    e = load(write(tmp_path, TEXT.replace("[0, 400]", "[200, 400]").replace("rivals = 2", "rivals = 2\nfast_ms = 200")))
    points = [p for p in e.points() if p.strategy == "maker"]
    assert [(p.condition, p.delay_ms) for p in points] == [("A", 200), ("C", 200), ("B", 400), ("C", 400), ("D", 400)]


def test_a_sweep_of_the_plan_has_42_points():
    strategies = {f"r{w}": {"kind": "reversion", "window": w} for w in (1000, 3000, 9000)}
    e = Experiment("x", "?", MARKET, 4, 10, (1, 100), (0, 200, 1000, 5000, 30_000), 5, strategies)
    assert len(e.points()) == 42


@pytest.mark.parametrize("old, new", [
    ("[1, 2]", "[2, 1]"),
    ("[1, 2]", "[1]"),
    ("[0, 400]", "[300]"),
    ("[0, 400]", "[-200]"),
    ("[0, 400]", "[400, 400]"),
    ("[0, 400]", "[]"),
    ("hours = 0.05", "hours = 0"),
    ("rivals = 2", "rivals = 0"),
    ('kind = "maker"', 'kind = "magic"'),
    ("window = 50", "windw = 50"),
    ("rivals = 2", ""),
    ("rivals = 2", "rivals = 2\nseed = 3"),
    ("rivals = 2", "rivals = 2\nfast_ms = 200"),
    ("rivals = 2", "rivals = 2\nfast_ms = -200"),
    ("rivals = 2", "rivals = 2\ntaker_fee_bps = -1"),
    ("rivals = 2", "rivals = 2\ntaker_fee_bps = 0.5"),
])
def test_a_mistake_in_the_file_is_refused(tmp_path, old, new):
    assert old in TEXT
    with pytest.raises(ValueError):
        load(write(tmp_path, TEXT.replace(old, new)))


def test_the_fee_is_that_of_the_market_unless_the_file_says_otherwise(tmp_path):
    assert load(write(tmp_path)).taker_fee_bps == crowd_market(1).exchange.taker_fee_bps
    assert load(write(tmp_path, TEXT.replace("rivals = 2", "rivals = 2\ntaker_fee_bps = 0"))).taker_fee_bps == 0


def test_without_fees_nobody_pays(tmp_path, monkeypatch):
    markets = []
    def keep(seed):
        markets.append(crowd_market(seed))
        return markets[-1]
    monkeypatch.setattr("src.experiment.run.crowd_market", keep)
    for fee in (1, 0):
        e = load(write(tmp_path, TEXT.replace("rivals = 2", f"rivals = 2\ntaker_fee_bps = {fee}")))
        run_point(e, Point("maker", "A", 0), 1)
    assert markets[0].exchange.fees > 0
    assert markets[1].exchange.fees == 0


def test_the_experiments_of_the_repository_load():
    from src.experiment.result import ROOT
    paths = list((ROOT / "experiments").glob("*.toml"))
    assert paths
    for path in paths:
        load(path)


# One run


def test_a_run_gives_a_row(tmp_path):
    row = run_point(load(write(tmp_path)), Point("maker", "D", 400), seed=1)
    assert (row["strategy"], row["condition"], row["delay_ms"], row["unit"]) == ("maker", "D", 400, 1)
    assert len(row["rivals"]) == 2
    assert row["rivals"][0]["trades"] > 0
    json.dumps(row)


def test_only_c_and_d_have_rivals(tmp_path):
    e = load(write(tmp_path))
    counts = [len(run_point(e, Point("maker", c, d), 1)["rivals"]) for c, d in (("A", 0), ("B", 400), ("C", 400), ("D", 400))]
    assert counts == [0, 0, 2, 2]


def test_the_same_run_gives_the_same_row(tmp_path):
    e = load(write(tmp_path))
    assert run_point(e, Point("maker", "C", 400), 2) == run_point(e, Point("maker", "C", 400), 2)


def test_who_has_the_delay(tmp_path, monkeypatch):
    from src.market.simulation import Simulation
    given = {}
    plain = Simulation.add_agent

    def spy(self, agent, cash, position=0, see_ms=0, send_ms=0):
        given[agent.agent_id] = (see_ms, send_ms)
        plain(self, agent, cash, position, see_ms, send_ms)

    monkeypatch.setattr(Simulation, "add_agent", spy)
    e = load(write(tmp_path))
    for condition, trader, rival in (("C", (200, 200), (200, 200)), ("D", (200, 200), (0, 0))):
        run_point(e, Point("maker", condition, 400), 1)
        assert (given["trader"], given["rival1"]) == (trader, rival)
    run_point(replace(e, delays_ms=(400,), fast_ms=200), Point("maker", "D", 400), 1)
    assert (given["trader"], given["rival1"]) == ((200, 200), (100, 100))


def test_profit_is_the_change_in_equity_in_dollars():
    m = curve_metrics([100_000.0, 100_050.0, 99_990.0, 100_010.0])
    assert m["profit_usd"] == 10.0
    assert m["profit_pct"] == pytest.approx(0.01)
    assert m["max_drawdown"] == pytest.approx(60 / 100_050)
    assert m["win_rate"] == pytest.approx(2 / 3)


# Statistics


def test_interval_against_a_worked_example():
    """Mean 3, deviation sqrt(2.5), 5 values: 2.776 * 1.5811 / sqrt(5) = 1.963."""
    x = interval([1, 2, 3, 4, 5])
    assert (x["mean"], x["n"]) == (3, 5)
    assert x["low"] == pytest.approx(3 - 1.9632, abs=1e-3)
    assert x["high"] == pytest.approx(3 + 1.9632, abs=1e-3)


def test_one_value_has_no_interval():
    assert interval([7]) == {"mean": 7, "low": None, "high": None, "n": 1}
    assert verdict(interval([7])) == NOT_SHOWN


def test_the_interval_holds_the_mean_95_times_in_100():
    import random
    rng = random.Random(1)
    held = 0
    for _ in range(2000):
        x = interval([rng.gauss(5, 3) for _ in range(8)])
        held += x["low"] < 5 < x["high"]
    assert 0.935 < held / 2000 < 0.965


@pytest.mark.parametrize("values, expected", [
    ([10, 11, 12], SURVIVES), ([-10, -11, -12], LOST), ([-1, 0, 1.5], NOT_SHOWN)])
def test_the_verdict(values, expected):
    assert verdict(interval(values)) == expected


# The result


def row(condition, delay, unit, profit, strategy="s", hours=2):
    return {"strategy": strategy, "condition": condition, "delay_ms": delay, "unit": unit, "hours": hours,
            "trader": {"profit_usd": profit, "traded_usd": 1000, "sharpe": None}, "rivals": []}


def test_differences_are_made_inside_each_seed():
    """The seeds are very different (100 and 1000), the cost of the delay is always 10."""
    rows = [row("A", 0, 1, 100), row("A", 0, 2, 1000), row("B", 400, 1, 80), row("B", 400, 2, 980)]
    out = summarise(rows)["differences"]
    assert [(d["effect_of"], d["delay_ms"]) for d in out] == [("being slow", 400)]
    assert out[0]["profit_per_hour"] == {"mean": -10, "low": -10, "high": -10, "n": 2}


def test_every_difference_has_the_right_base():
    rows = [row(c, d, 1, p) for c, d, p in (("A", 0, 200), ("C", 0, 180), ("B", 400, 160), ("C", 400, 120), ("D", 400, 20))]
    out = {(d["effect_of"], d["delay_ms"]): d["profit_per_hour"]["mean"] for d in summarise(rows)["differences"]}
    assert out == {("having rivals", 0): -10, ("being slow", 400): -20, ("having rivals", 400): -20, ("faster rivals", 400): -50}


def test_the_bases_when_the_fastest_have_a_delay():
    rows = [row(c, d, 1, p) for c, d, p in (("A", 200, 200), ("C", 200, 180), ("B", 400, 160), ("C", 400, 120), ("D", 400, 20))]
    out = {(d["effect_of"], d["delay_ms"]): d["profit_per_hour"]["mean"] for d in summarise(rows)["differences"]}
    assert out == {("having rivals", 200): -10, ("being slow", 400): -20, ("having rivals", 400): -20, ("faster rivals", 400): -50}


def test_a_seed_missing_on_one_side_is_left_out():
    rows = [row("A", 0, 1, 100), row("B", 400, 1, 80), row("B", 400, 2, 5)]
    assert summarise(rows)["differences"][0]["profit_per_hour"]["n"] == 1


def test_points_are_per_hour_and_per_dollar_traded():
    point = summarise([row("A", 0, 1, 100), row("A", 0, 2, 300)])["points"][0]
    assert point["profit_per_hour"]["mean"] == 100
    assert point["profit_bps_of_traded"] == 2000
    assert point["sharpe"] is None


def test_make_result_has_what_is_needed_to_run_it_again():
    out = make_result("x", "sim", MARKET, {"a": 1}, "seed", [row("A", 0, 1, 1)], "abc")
    assert [out[k] for k in ("name", "source", "market", "commit", "config", "unit")] == ["x", "sim", MARKET, "abc", {"a": 1}, "seed"]
    assert len(out["rows"]) == 1


# The script

FAST = TEXT.replace("[0, 400]", "[400]").replace("""
[strategies.reversion]
kind = "reversion"
window = 50
""", "")


def test_the_script_runs_it_all_and_goes_on_from_where_it_stopped(tmp_path):
    path = write(tmp_path, FAST)
    first = main([str(path), "--workers", "2", "--out", str(tmp_path / "out")])
    assert len(first["rows"]) == 8
    runs = tmp_path / "out" / "small" / "runs.jsonl"
    lines = runs.read_text().splitlines(keepends=True)
    runs.write_text("".join(lines[:4]) + lines[4][:30])  # stopped while writing the 4th run
    again = main([str(path), "--workers", "1", "--out", str(tmp_path / "out")])
    assert again == first
    assert len(runs.read_text().splitlines()) == 9
    assert json.loads((tmp_path / "out" / "small" / "result.json").read_text()) == first


def test_the_script_does_not_mix_two_versions(tmp_path):
    main([str(write(tmp_path, FAST)), "--workers", "2", "--out", str(tmp_path / "out")])
    path = write(tmp_path, FAST.replace("rivals = 2", "rivals = 3"))
    with pytest.raises(SystemExit, match="another version"):
        main([str(path), "--out", str(tmp_path / "out")])


def test_the_script_refuses_another_market(tmp_path):
    with pytest.raises(SystemExit):
        main([str(write(tmp_path, FAST.replace(MARKET, "sim-v0"))), "--out", str(tmp_path / "out")])
