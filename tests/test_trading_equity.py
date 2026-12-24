"""Step 7 of phase 3: profit without the shares an agent started with.

trading_equity = cash + (position - start position) * last price. A price move on the
shares the agent was given no longer counts; only its own trades do. The start
position is the one before the first step, worked back from the first snapshot and its
trades.
"""
import pytest

from src.analysis.metrics import (
    agent_metrics,
    equity,
    metrics_by_type,
    start_position,
    trading_equity,
)
from src.exchange.trade import Trade
from src.market.recorder import Snapshot
from src.market.scenario import POSITION, default_market


def snap(last_price, cash, positions, trades=(), liquidations=()):
    return Snapshot(
        time_ms=0,
        last_price=last_price,
        best_bid=None,
        best_ask=None,
        fundamental=None,
        trades=list(trades),
        liquidations=list(liquidations),
        refused=0,
        cash=cash,
        positions=positions,
    )


def trade(buyer, seller, quantity, price=10):
    return Trade(1, 2, buyer, seller, price, quantity)


# start_position


def test_start_position_without_trades_in_the_first_step():
    assert start_position([snap(10, {"a": 0}, {"a": 50})], "a") == 50


def test_start_position_undoes_a_buy_in_the_first_step():
    s = snap(10, {"a": 0, "b": 0}, {"a": 53, "b": 7}, trades=[trade("a", "b", 3)])
    assert start_position([s], "a") == 50
    assert start_position([s], "b") == 10


def test_start_position_undoes_a_forced_buy_in():
    s = snap(10, {"a": 0, "b": 0}, {"a": 0, "b": 4}, liquidations=[trade("a", "b", 5)])
    assert start_position([s], "a") == -5


def test_start_position_of_a_trade_with_itself():
    s = snap(10, {"a": 0}, {"a": 50}, trades=[trade("a", "a", 4)])
    assert start_position([s], "a") == 50


def test_start_position_only_looks_at_the_first_snapshot():
    snaps = [snap(10, {"a": 0}, {"a": 50}), snap(10, {"a": 0}, {"a": 60}, trades=[trade("a", "b", 10)])]
    assert start_position(snaps, "a") == 50


# trading_equity


def test_trading_equity_leaves_out_the_time_before_the_first_trade():
    snaps = [snap(None, {"a": 100}, {"a": 50}), snap(10, {"a": 80}, {"a": 52})]
    assert trading_equity(snaps, "a") == [100]


def test_price_move_on_start_shares_does_not_count():
    # holds its 100 start shares and never trades; the price doubles
    snaps = [snap(10, {"a": 1000}, {"a": 100}), snap(20, {"a": 1000}, {"a": 100})]
    assert equity(snaps, "a") == [2000, 3000]
    assert trading_equity(snaps, "a") == [1000, 1000]


def test_its_own_trades_still_count():
    # starts with 100, buys 10 more at 10, the price goes to 12: makes 20 on its trade
    snaps = [
        snap(10, {"a": 1000}, {"a": 100}),
        snap(10, {"a": 900}, {"a": 110}),
        snap(12, {"a": 900}, {"a": 110}),
    ]
    assert trading_equity(snaps, "a") == [1000, 1000, 1020]


def test_selling_start_shares_locks_in_their_value():
    # sells 50 of its 100 start shares at 10, then the price falls to 6
    snaps = [
        snap(10, {"a": 1000}, {"a": 100}),
        snap(10, {"a": 1500}, {"a": 50}),
        snap(6, {"a": 1500}, {"a": 50}),
    ]
    # it no longer holds the 50 it sold: (50 - 100) * 6 = -300
    assert trading_equity(snaps, "a") == [1000, 1000, 1200]


def test_same_as_equity_without_start_shares():
    snaps = [snap(10, {"a": 1000}, {"a": 0}), snap(10, {"a": 900}, {"a": 10}), snap(15, {"a": 900}, {"a": 10})]
    assert trading_equity(snaps, "a") == equity(snaps, "a")


# agent_metrics and metrics_by_type


def test_agent_metrics_with_trading():
    snaps = [snap(10, {"a": 1000}, {"a": 100}), snap(20, {"a": 1000}, {"a": 100})]
    assert agent_metrics(snaps, "a", every=1)["profit"] == 1000
    assert agent_metrics(snaps, "a", every=1, trading=True)["profit"] == 0


def test_metrics_by_type_with_trading():
    snaps = [snap(10, {"x0": 1000}, {"x0": 100}), snap(20, {"x0": 1000}, {"x0": 100})]
    assert metrics_by_type(snaps, every=1)["x"]["profit"] == pytest.approx(1000)
    assert metrics_by_type(snaps, every=1, trading=True)["x"]["profit"] == pytest.approx(0)


def test_start_position_in_the_default_market():
    sim = default_market(seed=1, n_momentum=1)
    sim.run(100)
    snaps = sim.recorder.snapshots
    assert start_position(snaps, "noise0") == POSITION
    assert start_position(snaps, "value3") == POSITION
    assert start_position(snaps, "momentum0") == 0
