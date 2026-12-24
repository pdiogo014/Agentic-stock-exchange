"""Step 4 of phase 3: how well each agent did.

Every measure starts from the agent's equity at each step: cash + position * last
price, in ticks. Fees are already out of the cash.

- profit: last equity - first equity. profit_pct: the same in percent of the first.
- returns: simple returns between consecutive equity values, (new - old) / old.
- volatility: population deviation of the returns.
- sharpe: mean return / volatility, per period (not annualised), risk free rate 0.
  None when the volatility is 0.
- sortino: mean return / downside deviation, where the downside deviation is
  sqrt(mean of min(r, 0) squared) over all returns. None when it is 0.
- max_drawdown: largest fall from a peak, as a fraction of that peak.
- win_rate: share of positive returns among the returns that are not 0. None if all are 0.
- trade_count: trades the agent was in, its own and forced buy ins. A trade with
  itself counts once.
"""
import math

import pytest

from src.agents.momentum import MomentumAgent
from src.analysis.metrics import (
    agent_metrics,
    equity,
    max_drawdown,
    profit,
    profit_pct,
    sharpe,
    simple_returns,
    sortino,
    trade_count,
    volatility,
    win_rate,
)
from src.exchange.trade import Trade
from src.market.recorder import Snapshot
from src.market.scenario import CASH, default_market


def snap(last_price=100, cash=None, positions=None, trades=(), liquidations=()):
    return Snapshot(
        time_ms=0,
        last_price=last_price,
        best_bid=None,
        best_ask=None,
        fundamental=None,
        trades=list(trades),
        liquidations=list(liquidations),
        refused=0,
        cash=cash or {},
        positions=positions or {},
    )


def trade(buyer, seller, price=100, quantity=1):
    return Trade(1, 2, buyer, seller, price, quantity)


# equity


def test_equity_is_cash_plus_position_at_last_price():
    s = snap(last_price=10, cash={"a": 100}, positions={"a": 2})
    assert equity([s], "a") == [120]


def test_equity_with_a_short_position():
    s = snap(last_price=10, cash={"a": 100}, positions={"a": -3})
    assert equity([s], "a") == [70]


def test_equity_leaves_out_the_time_before_the_first_trade():
    before = snap(last_price=None, cash={"a": 100}, positions={"a": 2})
    after = snap(last_price=10, cash={"a": 100}, positions={"a": 2})
    assert equity([before, before, after], "a") == [120]


def test_equity_follows_every_snapshot():
    snaps = [
        snap(last_price=10, cash={"a": 100}, positions={"a": 1}),
        snap(last_price=12, cash={"a": 100}, positions={"a": 1}),
        snap(last_price=12, cash={"a": 76}, positions={"a": 3}),
    ]
    assert equity(snaps, "a") == [110, 112, 112]


def test_equity_only_looks_at_its_agent():
    s = snap(last_price=10, cash={"a": 100, "b": 5}, positions={"a": 0, "b": 50})
    assert equity([s], "a") == [100]
    assert equity([s], "b") == [505]


# profit


def test_profit_is_last_minus_first():
    assert profit([100, 110, 99]) == -1
    assert profit([100, 90, 130]) == 30


def test_profit_pct():
    assert profit_pct([200, 150, 230]) == pytest.approx(15.0)


# returns


def test_simple_returns():
    assert simple_returns([100, 110, 99]) == pytest.approx([0.1, -0.1])


def test_simple_returns_has_one_fewer():
    assert len(simple_returns([5, 6, 7, 8])) == 3
    assert simple_returns([5]) == []


# volatility


def test_volatility_is_the_population_deviation():
    assert volatility([0.1, -0.1]) == pytest.approx(0.1)


def test_volatility_of_no_returns_is_zero():
    assert volatility([]) == 0.0


# sharpe


def test_sharpe_is_mean_over_deviation():
    assert sharpe([0.02, 0.04]) == pytest.approx(3.0)


def test_sharpe_is_negative_when_losing():
    assert sharpe([-0.02, -0.04]) == pytest.approx(-3.0)


def test_sharpe_without_risk_is_none():
    assert sharpe([0.0, 0.0, 0.0]) is None
    assert sharpe([]) is None


# sortino


def test_sortino_only_counts_losses_as_risk():
    # mean 0.01, downside sqrt((0 + 0.0001) / 2)
    assert sortino([0.03, -0.01]) == pytest.approx(0.01 / math.sqrt(0.00005))


def test_sortino_without_losses_is_none():
    assert sortino([0.01, 0.02]) is None
    assert sortino([]) is None


# max drawdown


def test_max_drawdown_is_the_largest_fall_from_a_peak():
    # 120 -> 90 is 25 percent; 130 -> 117 is only 10 percent
    assert max_drawdown([100, 120, 90, 130, 117]) == pytest.approx(0.25)


def test_max_drawdown_counts_a_fall_that_never_recovers():
    assert max_drawdown([100, 80, 60]) == pytest.approx(0.4)


def test_no_drawdown_when_equity_never_falls():
    assert max_drawdown([100, 100, 105, 110]) == 0.0


# win rate


def test_win_rate_ignores_flat_periods():
    assert win_rate([0.1, -0.1, 0.0, 0.2]) == pytest.approx(2 / 3)


def test_win_rate_without_moves_is_none():
    assert win_rate([0.0, 0.0]) is None
    assert win_rate([]) is None


# trade count


def test_trade_count_counts_both_sides():
    snaps = [
        snap(trades=[trade("a", "b"), trade("b", "c")]),
        snap(trades=[trade("c", "a")]),
    ]
    assert trade_count(snaps, "a") == 2
    assert trade_count(snaps, "b") == 2
    assert trade_count(snaps, "c") == 2
    assert trade_count(snaps, "d") == 0


def test_trade_count_includes_forced_buy_ins():
    snaps = [snap(trades=[trade("a", "b")], liquidations=[trade("b", "c")])]
    assert trade_count(snaps, "b") == 2
    assert trade_count(snaps, "c") == 1


def test_a_trade_with_itself_counts_once():
    assert trade_count([snap(trades=[trade("a", "a")])], "a") == 1


# all together


def test_agent_metrics_has_every_measure():
    snaps = [
        snap(last_price=10, cash={"a": 100}, positions={"a": 0}),
        snap(last_price=10, cash={"a": 90}, positions={"a": 1}, trades=[trade("a", "b", 10)]),
        snap(last_price=12, cash={"a": 90}, positions={"a": 1}),
        snap(last_price=8, cash={"a": 90}, positions={"a": 1}),
    ]
    m = agent_metrics(snaps, "a", every=1)
    eq = [100, 100, 102, 98]
    rets = simple_returns(eq)
    assert m == {
        "profit": -2,
        "profit_pct": pytest.approx(-2.0),
        "volatility": pytest.approx(volatility(rets)),
        "sharpe": pytest.approx(sharpe(rets)),
        "sortino": pytest.approx(sortino(rets)),
        "max_drawdown": pytest.approx(4 / 102),
        "win_rate": pytest.approx(0.5),
        "trades": 1,
    }


def test_agent_metrics_samples_the_equity():
    # every=2 keeps equity 100, 102: one return of 2 percent, no drawdown
    snaps = [
        snap(last_price=10, cash={"a": 100}, positions={"a": 0}),
        snap(last_price=10, cash={"a": 90}, positions={"a": 1}),
        snap(last_price=12, cash={"a": 90}, positions={"a": 1}),
        snap(last_price=8, cash={"a": 90}, positions={"a": 1}),
    ]
    m = agent_metrics(snaps, "a", every=2)
    assert m["profit"] == 2
    assert m["max_drawdown"] == 0.0
    assert m["win_rate"] == 1.0


def test_agent_metrics_counts_trades_in_every_step_even_when_sampling():
    snaps = [snap(cash={"a": 100}, positions={"a": 0}, trades=[trade("a", "b")]) for _ in range(4)]
    assert agent_metrics(snaps, "a", every=3)["trades"] == 4


def test_agent_metrics_default_samples_every_10_steps():
    snaps = [snap(last_price=100 + i, cash={"a": 0}, positions={"a": 1}) for i in range(25)]
    # kept: steps 0, 10, 20, equity 100, 110, 120
    assert agent_metrics(snaps, "a")["profit"] == 20


def test_metrics_of_agents_in_a_market():
    sim = default_market(seed=1)
    for i in range(3):
        sim.add_agent(MomentumAgent(f"mom{i}"), cash=CASH)
    sim.run(3000)
    snaps = sim.recorder.snapshots
    for agent_id in ["noise0", "value0", "mom0"]:
        m = agent_metrics(snaps, agent_id)
        eq = equity(snaps, agent_id)[::10]
        assert m["profit"] == eq[-1] - eq[0]
        assert 0.0 <= m["max_drawdown"] < 1.0
        assert m["volatility"] >= 0.0
    assert agent_metrics(snaps, "noise0")["trades"] > 0
