"""Tests for step 6b: market orders through the exchange.

Rules:
- OrderBook.cost_to_fill(side, quantity) walks the other side, best price first, and
  returns (units, cost) for what a market order would get now. It changes nothing.
- A market buy is accepted only if cash, minus the agent's resting buys, covers its cost.
- A market sell is checked for margin on the units that would really trade, valued at
  the best bid. If nothing would trade, there is nothing to check.
- An accepted market order uses an order id, even if it does not trade.
"""
import random

import pytest

from src.exchange.book import OrderBook
from src.exchange.exchange import Exchange
from src.exchange.order import Order, Side


def state(ex, agent):
    acc = ex.accounts.get(agent)
    return (acc.cash, acc.position)


# cost_to_fill


def asks_book():
    """Ana sells 2 at 20, Eva 4 at 21, To 1 at 23."""
    b = OrderBook()
    b.add(Order(1, "ana", Side.SELL, 20, 2))
    b.add(Order(2, "eva", Side.SELL, 21, 4))
    b.add(Order(3, "to", Side.SELL, 23, 1))
    return b


def test_cost_to_fill_a_buy_walks_up_the_asks():
    assert asks_book().cost_to_fill(Side.BUY, 5) == (5, 2 * 20 + 3 * 21)


def test_cost_to_fill_stops_when_the_book_runs_out():
    assert asks_book().cost_to_fill(Side.BUY, 10) == (7, 2 * 20 + 4 * 21 + 1 * 23)


def test_cost_to_fill_a_sell_walks_down_the_bids():
    b = OrderBook()
    b.add(Order(1, "rui", Side.BUY, 20, 5))
    b.add(Order(2, "eva", Side.BUY, 20, 3))
    b.add(Order(3, "to", Side.BUY, 19, 4))
    assert b.cost_to_fill(Side.SELL, 10) == (10, 8 * 20 + 2 * 19)


def test_cost_to_fill_on_an_empty_side_is_nothing():
    assert OrderBook().cost_to_fill(Side.BUY, 5) == (0, 0)


def test_cost_to_fill_changes_nothing():
    b = asks_book()
    b.cost_to_fill(Side.BUY, 10)
    assert b.volume_at(Side.SELL, 20) == 2
    assert b.volume_at(Side.SELL, 21) == 4
    assert b.volume_at(Side.SELL, 23) == 1
    assert set(b.orders) == {1, 2, 3}


# Market buys


def asks_exchange(rui_cash):
    """Ana sells 2 at 20, Eva 4 at 21, To 1 at 23, all from units they hold."""
    e = Exchange()
    e.open_account("ana", 0, position=2)
    e.open_account("eva", 0, position=4)
    e.open_account("to", 0, position=1)
    e.open_account("rui", rui_cash)
    e.submit("ana", Side.SELL, 20, 2)
    e.submit("eva", Side.SELL, 21, 4)
    e.submit("to", Side.SELL, 23, 1)
    return e


def test_market_buy_trades_and_settles():
    e = asks_exchange(1000)
    order_id, trades = e.submit("rui", Side.BUY, None, 5)
    assert order_id == 4
    assert [(t.seller_id, t.quantity, t.price) for t in trades] == [
        ("ana", 2, 20),
        ("eva", 3, 21),
    ]
    assert state(e, "rui") == (1000 - 103, 5)
    assert state(e, "ana") == (40, 0)
    assert state(e, "eva") == (63, 1)


def test_market_buy_for_exactly_all_the_cash_is_accepted():
    e = asks_exchange(103)
    e.submit("rui", Side.BUY, None, 5)
    assert state(e, "rui") == (0, 5)


def test_market_buy_above_cash_is_refused_and_changes_nothing():
    e = asks_exchange(102)
    with pytest.raises(ValueError):
        e.submit("rui", Side.BUY, None, 5)
    assert state(e, "rui") == (102, 0)
    assert e.book.volume_at(Side.SELL, 20) == 2
    assert e.submit("rui", Side.BUY, 20, 1)[0] == 4


def test_market_buy_counts_resting_buys():
    """Rui has 912 promised at 19, so 88 left: 5 units cost 103, 4 units cost 82."""
    e = asks_exchange(1000)
    e.submit("rui", Side.BUY, 19, 48)
    with pytest.raises(ValueError):
        e.submit("rui", Side.BUY, None, 5)
    e.submit("rui", Side.BUY, None, 4)
    assert state(e, "rui") == (1000 - 82, 4)


def test_market_buy_bigger_than_the_book_pays_for_what_it_gets():
    e = asks_exchange(1000)
    _, trades = e.submit("rui", Side.BUY, None, 10)
    assert sum(t.quantity for t in trades) == 7
    assert state(e, "rui") == (1000 - 147, 7)
    assert e.book.best_bid() is None
    assert e.book.best_ask() is None


def test_market_buy_into_empty_book_is_accepted_and_does_nothing():
    e = Exchange()
    e.open_account("rui", 0)
    assert e.submit("rui", Side.BUY, None, 5) == (1, [])
    assert e.book.best_bid() is None
    assert state(e, "rui") == (0, 0)


# Market sells


def bids_exchange(ana_cash, ana_position=0):
    """Rui bids 5 at 20, Eva 3 at 20, To 4 at 19."""
    e = Exchange()
    for agent in ["rui", "eva", "to"]:
        e.open_account(agent, 1000)
    e.open_account("ana", ana_cash, position=ana_position)
    e.submit("rui", Side.BUY, 20, 5)
    e.submit("eva", Side.BUY, 20, 3)
    e.submit("to", Side.BUY, 19, 4)
    return e


def test_market_sell_of_units_held_needs_no_margin():
    e = bids_exchange(0, ana_position=8)
    _, trades = e.submit("ana", Side.SELL, None, 8)
    assert [(t.buyer_id, t.quantity, t.price) for t in trades] == [("rui", 5, 20), ("eva", 3, 20)]
    assert state(e, "ana") == (160, 0)


def test_market_short_within_margin_is_accepted():
    """Short 12, valued at the best bid 20: 240, needs 120."""
    e = bids_exchange(120)
    e.submit("ana", Side.SELL, None, 12)
    assert state(e, "ana") == (120 + 8 * 20 + 4 * 19, -12)


def test_market_short_above_margin_is_refused_and_changes_nothing():
    e = bids_exchange(119)
    with pytest.raises(ValueError):
        e.submit("ana", Side.SELL, None, 12)
    assert state(e, "ana") == (119, 0)
    assert e.book.volume_at(Side.BUY, 20) == 8


def test_market_short_margin_counts_only_units_that_trade():
    """Ana asks for 100 but only 12 can trade, so the margin is on 12, not 100."""
    e = bids_exchange(120)
    _, trades = e.submit("ana", Side.SELL, None, 100)
    assert sum(t.quantity for t in trades) == 12
    assert state(e, "ana")[1] == -12


def test_market_sell_into_empty_book_is_accepted_and_does_nothing():
    e = Exchange()
    e.open_account("ana", 0)
    assert e.submit("ana", Side.SELL, None, 5) == (1, [])
    assert state(e, "ana") == (0, 0)


# Rules that hold whatever the agents do


def test_cash_never_negative_and_totals_never_change_with_market_orders():
    rng = random.Random(11)
    e = Exchange()
    agents = ["a", "b", "c", "d"]
    for agent in agents:
        e.open_account(agent, 1000, position=20)
    order_ids = []
    for _ in range(2000):
        agent = rng.choice(agents)
        if order_ids and rng.random() < 0.2:
            e.cancel(agent, rng.choice(order_ids))
            continue
        side = rng.choice([Side.BUY, Side.SELL])
        price = None if rng.random() < 0.3 else rng.randint(15, 25)
        try:
            order_id, _ = e.submit(agent, side, price, rng.randint(1, 30))
        except ValueError:
            continue
        order_ids.append(order_id)
        liquidated = {t.buyer_id for t in e.liquidations}
        assert all(e.accounts.get(x).cash >= 0 or x in liquidated for x in agents)
        assert sum(e.accounts.get(x).cash for x in agents) == 4000
        assert sum(e.accounts.get(x).position for x in agents) == 80
