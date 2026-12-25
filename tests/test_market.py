"""Step 7 of phase 2: a long run of the default market, the test that closes the phase."""
import json
import pathlib
import statistics

import pytest

from src.agents.flow import FlowAgent
from src.agents.liquidity import LiquidityAgent
from src.agents.value import ValueAgent
from src.market.live_sim import OURS, build_market
from src.market.news import News
from src.market.recorder import Recorder
from src.market.scenario import (
    CASH,
    CROWD_CASH,
    MARKET,
    POSITION,
    REGIMES,
    SIGMA,
    START_PRICE,
    TICKS_PER_DOLLAR,
    VALUE,
    default_market,
)
from src.paper import agents as paper

STEPS = 10_000
WARMUP = 1_000


@pytest.fixture(scope="module")
def run():
    sim = default_market(seed=1)
    sim.run(STEPS)
    return sim


# How the market is built


def test_constants():
    assert TICKS_PER_DOLLAR == 10_000
    assert START_PRICE == 10 * TICKS_PER_DOLLAR
    assert CASH == 100_000 * TICKS_PER_DOLLAR
    assert CROWD_CASH == 100_000 * CASH
    assert POSITION * START_PRICE == CROWD_CASH / 10


def count(sim, kind):
    return sum(isinstance(a, kind) for a in sim.agents)


def test_default_agents():
    sim = default_market(seed=1)
    assert count(sim, LiquidityAgent) == 20
    assert count(sim, FlowAgent) == 10
    assert count(sim, ValueAgent) == 5
    assert len(sim.agents) == 35
    assert len({a.agent_id for a in sim.agents}) == 35


def test_number_of_agents_can_change():
    sim = default_market(seed=1, n_liquidity=3, n_flow=1, n_value=2)
    assert [count(sim, k) for k in (LiquidityAgent, FlowAgent, ValueAgent)] == [3, 1, 2]


def test_every_agent_starts_with_the_same_account():
    sim = default_market(seed=1)
    for agent in sim.agents:
        account = sim.exchange.accounts.get(agent.agent_id)
        assert account.cash == CROWD_CASH
        assert account.position == POSITION


def test_the_fundamental_moves_with_news():
    sim = default_market(seed=1)
    f = sim.fundamental
    assert isinstance(f, News)
    assert f.value == START_PRICE
    assert f.sigma == SIGMA
    assert f.regimes == REGIMES
    assert SIGMA / START_PRICE * 10_000 == pytest.approx(0.28)  # basis points a step, about 2.6 percent a day
    assert sim.initial_price == START_PRICE


def test_value_agents_have_the_settings_of_this_market():
    for agent in default_market(seed=1, n_liquidity=0, n_flow=0).agents:
        assert {name: getattr(agent, name) for name in VALUE} == VALUE


def test_our_agents_have_the_settings_of_the_paper_trading():
    # 10 ticks are 1 basis point and 1 unit is $10
    sim = default_market(seed=1, n_liquidity=0, n_flow=0, n_value=0, n_momentum=1, n_reversion=1, n_maker=1)
    momentum, reversion, maker = sim.agents
    assert maker.half_spread == 10 * paper.MAKER_HALF_SPREAD_BPS
    assert maker.quantity * 10 == paper.MAKER_QUOTE_USD
    assert maker.max_position * 10 == paper.MAKER_LIMIT_USD
    assert maker.skew * maker.max_position == 10 * paper.MAKER_SKEW_BPS_AT_LIMIT
    assert momentum.threshold == 10 * paper.MOMENTUM_THRESHOLD_BPS
    for agent in (momentum, reversion):
        assert agent.quantity * 10 == paper.TRADER_ORDER_USD
        assert agent.max_position * 10 == paper.TRADER_LIMIT_USD


def test_fees_like_a_us_stock():
    sim = default_market(seed=1)
    assert sim.exchange.taker_fee_bps == 1
    assert sim.exchange.maker_fee_bps == 0


def test_the_crowd_watches_the_simulation_fundamental():
    sim = default_market(seed=1)
    for agent in sim.agents:
        watched = agent.news if isinstance(agent, FlowAgent) else agent.fundamental
        assert watched is sim.fundamental


def test_the_site_and_the_experiments_have_the_same_market():
    site = build_market(seed=4, start_ms=0)
    site.agents = [a for a in site.agents if a.agent_id not in OURS]
    experiment = default_market(seed=4)
    site.run(300)
    experiment.run(300)
    assert site.events == experiment.events


def test_this_market_has_its_measures_saved():
    path = pathlib.Path(__file__).parent.parent / "results" / MARKET / "realism.json"
    saved = json.loads(path.read_text())
    assert saved["market"] == MARKET
    assert len(saved["measures"]) == 43
    for m in saved["measures"].values():
        assert m["inside"] == (m["btc_low"] <= m["sim"] <= m["btc_high"])
    assert saved["inside"] == sum(m["inside"] for m in saved["measures"].values())


def test_has_a_recorder():
    sim = default_market(seed=1)
    assert isinstance(sim.recorder, Recorder)
    assert sim.recorder.snapshots == []


# A long run


def test_one_snapshot_per_step(run):
    assert len(run.recorder.snapshots) == STEPS


def test_cash_and_units_are_kept(run):
    accounts = run.exchange.accounts.by_agent.values()
    assert sum(a.cash for a in accounts) + run.exchange.fees == 35 * CROWD_CASH
    assert sum(a.position for a in accounts) == 35 * POSITION


def test_trades_happen(run):
    volume = sum(t.quantity for s in run.recorder.snapshots for t in s.trades)
    assert volume > STEPS


def test_fees_are_paid(run):
    assert run.exchange.fees > 0


def test_book_has_both_sides_almost_always(run):
    snaps = run.recorder.snapshots[WARMUP:]
    both = [s for s in snaps if s.best_bid is not None and s.best_ask is not None]
    assert len(both) > 0.95 * len(snaps)
    assert all(s.best_bid < s.best_ask for s in both)


def test_price_moves(run):
    prices = [s.last_price for s in run.recorder.snapshots if s.last_price is not None]
    assert statistics.stdev(prices) > 5


def test_price_follows_the_fundamental(run):
    snaps = run.recorder.snapshots[WARMUP:]
    gaps = [abs(s.last_price - s.fundamental) for s in snaps]
    assert statistics.mean(gaps) < 100  # ticks, 10 basis points
    assert gaps[-1] < 500


# Same seed, same run


def test_same_seed_same_run():
    a = default_market(seed=2)
    b = default_market(seed=2)
    a.run(2000)
    b.run(2000)
    assert a.recorder.snapshots == b.recorder.snapshots


def test_different_seed_different_run():
    a = default_market(seed=2)
    b = default_market(seed=3)
    a.run(2000)
    b.run(2000)
    assert a.recorder.snapshots != b.recorder.snapshots
