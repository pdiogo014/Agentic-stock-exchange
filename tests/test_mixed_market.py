"""Step 5 of phase 3: the mixed market, and the metrics of each type of agent.

default_market takes three more counts, all 0 by default so the phase 2 market does
not change: n_momentum, n_reversion and n_maker. The new agents are added after the
crowd, with ids momentum0, reversion0, maker0, ..., the settings in
scenario.py, CASH and no shares, since their position limits count from zero.

metrics_by_type averages agent_metrics over the agents of each type. The type is the
id without its number at the end. A measure that is None for some agents is
averaged over the others, and is None if it is None for all of them.
"""
import pytest

from src.agents.flow import FlowAgent
from src.agents.liquidity import LiquidityAgent
from src.agents.market_maker import MarketMakerAgent
from src.agents.mean_reversion import MeanReversionAgent
from src.agents.momentum import MomentumAgent
from src.agents.value import ValueAgent
from src.analysis.metrics import agent_metrics, agent_type, metrics_by_type
from src.market.recorder import Snapshot
from src.market.scenario import CASH, CROWD_CASH, POSITION, default_market

# The market


def ids(sim):
    return [a.agent_id for a in sim.agents]


def test_default_market_is_unchanged_without_the_new_counts():
    sim = default_market(seed=1)
    assert len(sim.agents) == 35
    assert all(isinstance(a, (LiquidityAgent, FlowAgent, ValueAgent)) for a in sim.agents)


def test_new_agents_come_after_the_old_ones():
    sim = default_market(seed=1, n_momentum=2, n_reversion=3, n_maker=1)
    assert ids(sim)[35:] == [
        "momentum0",
        "momentum1",
        "reversion0",
        "reversion1",
        "reversion2",
        "maker0",
    ]


def test_new_agents_have_the_right_class():
    sim = default_market(seed=1, n_momentum=1, n_reversion=1, n_maker=1)
    by_id = {a.agent_id: a for a in sim.agents}
    assert isinstance(by_id["momentum0"], MomentumAgent)
    assert isinstance(by_id["reversion0"], MeanReversionAgent)
    assert isinstance(by_id["maker0"], MarketMakerAgent)


def test_new_agents_start_with_cash_and_no_shares():
    sim = default_market(seed=1, n_momentum=1, n_reversion=1, n_maker=1)
    for agent_id in ["momentum0", "reversion0", "maker0"]:
        account = sim.exchange.accounts.get(agent_id)
        assert account.cash == CASH
        assert account.position == 0
    assert sim.exchange.accounts.get("value0").position == POSITION


def test_counts_can_be_used_alone():
    assert len(default_market(seed=1, n_momentum=4).agents) == 39
    assert len(default_market(seed=1, n_liquidity=0, n_flow=0, n_value=0, n_maker=2).agents) == 2


def test_mixed_market_keeps_cash_and_shares():
    sim = default_market(seed=1, n_momentum=5, n_reversion=5, n_maker=1)
    sim.run(3000)
    accounts = sim.exchange.accounts.by_agent.values()
    assert sum(a.cash for a in accounts) + sim.exchange.fees == 35 * CROWD_CASH + 11 * CASH
    assert sum(a.position for a in accounts) == 35 * POSITION


def test_every_new_type_trades_in_the_mixed_market():
    sim = default_market(seed=1, n_momentum=5, n_reversion=5, n_maker=1)
    sim.run(3000)
    by_type = metrics_by_type(sim.recorder.snapshots)
    for t in ["momentum", "reversion", "maker"]:
        assert by_type[t]["trades"] > 0


def test_same_seed_same_mixed_market():
    runs = []
    for _ in range(2):
        sim = default_market(seed=3, n_momentum=3, n_reversion=3, n_maker=1)
        sim.run(500)
        runs.append([(s.last_price, s.cash, s.positions) for s in sim.recorder.snapshots])
    assert runs[0] == runs[1]


# Agent types


def test_agent_type_drops_the_number():
    assert agent_type("noise0") == "noise"
    assert agent_type("value12") == "value"
    assert agent_type("maker0") == "maker"


def test_agent_type_without_a_number():
    assert agent_type("a") == "a"


# Metrics by type


def snap(last_price, cash, positions):
    return Snapshot(
        time_ms=0,
        last_price=last_price,
        best_bid=None,
        best_ask=None,
        fundamental=None,
        trades=[],
        liquidations=[],
        refused=0,
        cash=cash,
        positions=positions,
    )


def test_metrics_by_type_averages_each_type():
    # x0 makes 10, x1 makes 30, y0 loses 20
    snaps = [
        snap(10, {"x0": 100, "x1": 100, "y0": 100}, {"x0": 0, "x1": 0, "y0": 0}),
        snap(10, {"x0": 110, "x1": 130, "y0": 80}, {"x0": 0, "x1": 0, "y0": 0}),
    ]
    by_type = metrics_by_type(snaps, every=1)
    assert set(by_type) == {"x", "y"}
    assert by_type["x"]["profit"] == pytest.approx(20)
    assert by_type["x"]["profit_pct"] == pytest.approx(20.0)
    assert by_type["y"]["profit"] == pytest.approx(-20)
    assert by_type["x"]["agents"] == 2
    assert by_type["y"]["agents"] == 1


def test_metrics_by_type_has_every_measure_and_the_count():
    snaps = [
        snap(10, {"x0": 100}, {"x0": 0}),
        snap(10, {"x0": 110}, {"x0": 0}),
    ]
    one = agent_metrics(snaps, "x0", every=1)
    by_type = metrics_by_type(snaps, every=1)
    assert set(by_type["x"]) == set(one) | {"agents"}


def test_metrics_by_type_skips_none():
    # x0 never moves (sharpe None), x1 has a sharpe
    snaps = [
        snap(10, {"x0": 100, "x1": 100}, {"x0": 0, "x1": 0}),
        snap(10, {"x0": 100, "x1": 110}, {"x0": 0, "x1": 0}),
        snap(10, {"x0": 100, "x1": 99}, {"x0": 0, "x1": 0}),
    ]
    by_type = metrics_by_type(snaps, every=1)
    x1 = agent_metrics(snaps, "x1", every=1)
    assert by_type["x"]["sharpe"] == pytest.approx(x1["sharpe"])


def test_metrics_by_type_is_none_when_every_agent_is_none():
    snaps = [
        snap(10, {"x0": 100, "x1": 100}, {"x0": 0, "x1": 0}),
        snap(10, {"x0": 100, "x1": 100}, {"x0": 0, "x1": 0}),
    ]
    assert metrics_by_type(snaps, every=1)["x"]["sharpe"] is None


def test_metrics_by_type_samples_every_10_by_default():
    snaps = [snap(100 + i, {"x0": 0}, {"x0": 1}) for i in range(25)]
    assert metrics_by_type(snaps)["x"]["profit"] == pytest.approx(20)
