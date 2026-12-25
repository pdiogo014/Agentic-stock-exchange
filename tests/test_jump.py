"""The jump agent: enters with a sudden move and leaves a fixed time later."""
import random

import pytest

from src.agents.base import MarketView, Submit
from src.agents.jump import JumpAgent
from src.exchange.order import Side
from src.market.scenario import CASH, crowd_market

BUY = [Submit(Side.BUY, None, 5)]
SELL = [Submit(Side.SELL, None, 5)]


def view(mid=100_000, **changes):
    fields = {"time_ms": 0, "best_bid": mid - 1, "best_ask": mid + 1, "last_price": mid,
              "cash": 1_000_000, "position": 0, "open_orders": ()}
    fields.update(changes)
    return MarketView(**fields)


def agent(**settings):
    return JumpAgent("j", **{"lookback": 3, "threshold_bps": 1, "hold": 4, **settings})


def feed(a, mids, **changes):
    """The actions at each price."""
    return [a.act(view(m, **changes), random.Random(1)) for m in mids]


def test_waits_for_a_full_history():
    assert feed(agent(), [100_000, 100_000, 100_100]) == [[], [], []]


@pytest.mark.parametrize("last, expected", [
    (100_010, BUY), (100_009, []), (99_990, SELL), (99_991, []), (100_000, []),
])
def test_enters_with_a_move_of_the_threshold_or_more(last, expected):
    assert feed(agent(), [100_000] * 3 + [last])[-1] == expected


def test_compares_with_the_price_lookback_steps_ago():
    assert feed(agent(), [100_000, 100_004, 100_008, 100_009, 100_012]) == [[]] * 5
    assert feed(agent(), [100_000, 100_004, 100_008, 100_009, 100_015])[-1] == BUY


@pytest.mark.parametrize("last, position, exit_order", [(100_050, 5, SELL), (99_950, -5, BUY)])
def test_leaves_hold_steps_after_the_entry(last, position, exit_order):
    a = agent()
    assert feed(a, [100_000] * 3 + [last])[-1] in (BUY, SELL)
    assert feed(a, [last] * 4, position=position) == [[], [], [], exit_order]


def test_ignores_jumps_while_it_holds():
    a = agent()
    feed(a, [100_000] * 3 + [100_050])
    assert feed(a, [99_000], position=5) == [[]]


def test_tries_the_rest_of_an_exit_again():
    a = agent()
    feed(a, [100_000] * 3 + [100_050])
    feed(a, [100_050] * 4, position=5)
    assert feed(a, [100_050], position=2) == [[Submit(Side.SELL, None, 2)]]


def test_waits_for_the_result_of_its_order():
    a = agent()
    entry = feed(a, [100_000] * 3 + [100_050])[-1]
    assert feed(a, [100_100, 100_200], pending=tuple(entry)) == [[], []]


@pytest.mark.parametrize("last, side", [(100_050, "best_ask"), (99_950, "best_bid")])
def test_sends_nothing_into_an_empty_side(last, side):
    a = agent()
    feed(a, [100_000] * 3)
    assert a.act(view(last_price=last, **{side: None}), random.Random(1)) == []


@pytest.mark.parametrize("delay", [0, 500])
def test_in_the_market_it_trades_and_never_holds_more_than_one_entry(delay):
    sim = crowd_market(1)
    sim.add_agent(JumpAgent("j"), cash=CASH, see_ms=delay, send_ms=delay)
    held = set()
    for _ in range(6000):
        sim.step()
        held.add(sim.exchange.accounts.get("j").position)
    assert len(held) > 1
    assert max(map(abs, held)) <= 5
