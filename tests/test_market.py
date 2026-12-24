"""Step 7 of phase 2: a long run of the default market, the test that closes the phase."""
import statistics

import pytest

from src.agents.noise import NoiseAgent
from src.agents.value import ValueAgent
from src.market.recorder import Recorder
from src.market.scenario import (
    CASH,
    CROWD_ACT,
    CROWD_CASH,
    CROWD_MAX,
    CROWD_TAIL,
    POSITION,
    SIGMA,
    START_PRICE,
    default_market,
)

STEPS = 10_000
WARMUP = 1_000


@pytest.fixture(scope="module")
def run():
    sim = default_market(seed=1)
    sim.run(STEPS)
    return sim


# How the market is built


def test_constants():
    assert START_PRICE == 100_000
    assert CASH == 10_000_000
    assert CROWD_CASH == 10_000 * CASH
    assert POSITION == 1_000


def test_default_agents():
    sim = default_market(seed=1)
    noise = [a for a in sim.agents if isinstance(a, NoiseAgent)]
    value = [a for a in sim.agents if isinstance(a, ValueAgent)]
    assert len(noise) == 20
    assert len(value) == 5
    assert len(sim.agents) == 25
    assert len({a.agent_id for a in sim.agents}) == 25


def test_number_of_agents_can_change():
    sim = default_market(seed=1, n_noise=3, n_value=2)
    assert sum(isinstance(a, NoiseAgent) for a in sim.agents) == 3
    assert sum(isinstance(a, ValueAgent) for a in sim.agents) == 2


def test_every_agent_starts_with_the_same_account():
    sim = default_market(seed=1)
    for agent in sim.agents:
        account = sim.exchange.accounts.get(agent.agent_id)
        assert account.cash == CROWD_CASH
        assert account.position == POSITION


def test_fundamental_like_a_real_stock():
    sim = default_market(seed=1)
    f = sim.fundamental
    assert f.value == START_PRICE
    assert f.kappa == 0
    assert f.sigma == SIGMA
    assert SIGMA / START_PRICE == 0.4 / 10_000  # 0.4 basis points a step, about 2 percent a day
    assert sim.initial_price == START_PRICE


def test_the_crowd_sends_few_orders_of_uneven_sizes():
    sim = default_market(seed=1)
    for agent in sim.agents:
        assert agent.p_act == CROWD_ACT
        assert agent.max_quantity == CROWD_MAX
        assert agent.tail == CROWD_TAIL


def test_fees_like_a_us_stock():
    sim = default_market(seed=1)
    assert sim.exchange.taker_fee_bps == 1
    assert sim.exchange.maker_fee_bps == 0


def test_value_agents_watch_the_simulation_fundamental():
    sim = default_market(seed=1)
    for agent in sim.agents:
        if isinstance(agent, ValueAgent):
            assert agent.fundamental is sim.fundamental


def test_has_a_recorder():
    sim = default_market(seed=1)
    assert isinstance(sim.recorder, Recorder)
    assert sim.recorder.snapshots == []


# A long run


def test_one_snapshot_per_step(run):
    assert len(run.recorder.snapshots) == STEPS


def test_cash_and_units_are_kept(run):
    accounts = run.exchange.accounts.by_agent.values()
    assert sum(a.cash for a in accounts) + run.exchange.fees == 25 * CROWD_CASH
    assert sum(a.position for a in accounts) == 25 * POSITION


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
