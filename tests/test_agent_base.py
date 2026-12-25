"""Step 1 of phase 2: actions, the market view and the agent base class."""
import dataclasses
import random
import statistics

import pytest

from src.agents.base import Agent, Cancel, MarketView, Submit, draw_quantity
from src.exchange.exchange import Exchange
from src.exchange.order import Side
from src.market.view import make_view


def view(**changes):
    fields = {
        "time_ms": 0,
        "best_bid": 99,
        "best_ask": 101,
        "last_price": 100,
        "cash": 1000,
        "position": 0,
        "open_orders": (),
    }
    fields.update(changes)
    return MarketView(**fields)


def exchange_with(*agents):
    e = Exchange()
    for agent_id in agents:
        e.open_account(agent_id, cash=100_000, position=100)
    return e


# MarketView


def test_mid_is_halfway():
    assert view(best_bid=99, best_ask=101).mid() == 100


def test_mid_half_tick_goes_to_the_even_price():
    assert view(best_bid=99, best_ask=100).mid() == 100
    assert view(best_bid=100, best_ask=101).mid() == 100


def test_mid_has_no_bias():
    # over many one tick spreads, the rounding errors cancel out
    errors = []
    for bid in range(1000, 1100):
        v = view(best_bid=bid, best_ask=bid + 1)
        errors.append(v.mid() - (bid + bid + 1) / 2)
    assert sum(errors) == 0


def test_mid_is_none_without_bids():
    assert view(best_bid=None).mid() is None


def test_mid_is_none_without_asks():
    assert view(best_ask=None).mid() is None


def test_spread():
    assert view(best_bid=99, best_ask=104).spread() == 5


def test_spread_is_none_when_a_side_is_empty():
    assert view(best_bid=None).spread() is None
    assert view(best_ask=None).spread() is None


def test_view_is_read_only():
    with pytest.raises(dataclasses.FrozenInstanceError):
        view().cash = 0


# Actions


def test_actions_compare_by_value():
    assert Submit(Side.BUY, 100, 2) == Submit(Side.BUY, 100, 2)
    assert Cancel(7) == Cancel(7)
    assert Submit(Side.BUY, 100, 2) != Submit(Side.SELL, 100, 2)


def test_actions_are_read_only():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Submit(Side.BUY, 100, 2).price = 50
    with pytest.raises(dataclasses.FrozenInstanceError):
        Cancel(7).order_id = 8


# Agent


class AlwaysBuys(Agent):
    def act(self, view, rng):
        return [Submit(Side.BUY, view.last_price, 1)]


def test_base_agent_cannot_be_created():
    with pytest.raises(TypeError):
        Agent("ana")


def test_subclass_keeps_its_id():
    assert AlwaysBuys("ana").agent_id == "ana"


def test_subclass_acts_on_the_view():
    actions = AlwaysBuys("ana").act(view(last_price=250), random.Random(0))
    assert actions == [Submit(Side.BUY, 250, 1)]


# make_view


def test_empty_market_uses_initial_price():
    e = exchange_with("ana")
    v = make_view(e, "ana", time_ms=0, initial_price=1000)
    assert v.best_bid is None
    assert v.best_ask is None
    assert v.last_price == 1000
    assert v.open_orders == ()


def test_view_carries_the_time():
    e = exchange_with("ana")
    assert make_view(e, "ana", time_ms=300, initial_price=1000).time_ms == 300


def test_view_shows_the_account():
    e = exchange_with("ana")
    v = make_view(e, "ana", time_ms=0, initial_price=1000)
    assert v.cash == 100_000
    assert v.position == 100


def test_view_shows_top_of_book():
    e = exchange_with("ana", "rui")
    e.submit("ana", Side.BUY, 99, 1)
    e.submit("ana", Side.BUY, 97, 1)
    e.submit("rui", Side.SELL, 101, 1)
    e.submit("rui", Side.SELL, 104, 1)
    v = make_view(e, "ana", time_ms=0, initial_price=1000)
    assert v.best_bid == 99
    assert v.best_ask == 101


def test_last_price_after_a_trade():
    e = exchange_with("ana", "rui")
    e.submit("rui", Side.SELL, 105, 1)
    e.submit("ana", Side.BUY, 105, 1)
    v = make_view(e, "ana", time_ms=0, initial_price=1000)
    assert v.last_price == 105
    assert v.cash == 100_000 - 105
    assert v.position == 101


def test_open_orders_are_own_and_oldest_first():
    e = exchange_with("ana", "rui")
    a1, _ = e.submit("ana", Side.BUY, 90, 1)
    r1, _ = e.submit("rui", Side.BUY, 91, 1)
    a2, _ = e.submit("ana", Side.SELL, 110, 1)
    a3, _ = e.submit("ana", Side.BUY, 95, 1)
    assert make_view(e, "ana", time_ms=0, initial_price=1000).open_orders == (a1, a2, a3)
    assert make_view(e, "rui", time_ms=0, initial_price=1000).open_orders == (r1,)


def test_open_orders_is_a_tuple():
    e = exchange_with("ana")
    e.submit("ana", Side.BUY, 90, 1)
    assert isinstance(make_view(e, "ana", time_ms=0, initial_price=1000).open_orders, tuple)


def test_filled_and_cancelled_orders_leave_open_orders():
    e = exchange_with("ana", "rui")
    a1, _ = e.submit("ana", Side.BUY, 90, 1)
    a2, _ = e.submit("ana", Side.BUY, 91, 1)
    a3, _ = e.submit("ana", Side.SELL, 120, 1)
    e.cancel("ana", a1)
    e.submit("rui", Side.SELL, 91, 1)
    assert a2 not in e.book.orders
    assert make_view(e, "ana", time_ms=0, initial_price=1000).open_orders == (a3,)


# Order sizes


def sizes(max_quantity, tail, draws=20_000):
    rng = random.Random(1)
    return [draw_quantity(rng, max_quantity, tail) for _ in range(draws)]


def test_without_a_tail_every_size_is_as_likely():
    drawn = sizes(5, None)
    for q in range(1, 6):
        assert 0.18 < drawn.count(q) / len(drawn) < 0.22


def test_without_a_tail_it_is_the_same_draw_as_randint():
    assert draw_quantity(random.Random(3), 5) == random.Random(3).randint(1, 5)


def test_with_a_tail_sizes_are_integers_from_one_to_the_maximum():
    drawn = sizes(200, 1.1)
    assert all(isinstance(q, int) for q in drawn)
    assert min(drawn) == 1
    assert max(drawn) == 200


def test_with_a_tail_most_orders_are_small_and_a_few_hold_much_of_the_volume():
    drawn = sorted(sizes(200, 1.1))
    assert drawn[len(drawn) // 2] <= 2
    assert sum(drawn[-len(drawn) // 100:]) > 0.15 * sum(drawn)


def test_a_smaller_tail_gives_more_large_orders():
    assert sum(q >= 20 for q in sizes(200, 1.1)) > sum(q >= 20 for q in sizes(200, 2.0))


def test_scale_multiplies_the_sizes():
    rng = random.Random(1)
    drawn = [draw_quantity(rng, 20_000, 1.3, scale=500) for _ in range(5_000)]
    assert min(drawn) == 500
    assert max(drawn) == 20_000
    assert statistics.median(drawn) == pytest.approx(500 * 2 ** (1 / 1.3), rel=0.05)
