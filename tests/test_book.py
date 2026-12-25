"""Tests for OrderBook, step 1: resting orders only, no matching yet.

Most tests use the example worked out on paper:

    ASKS   2002 | 8        (#3)
    -----------------
    BIDS   2000 | 12       (#2, then #4)
           1999 | 10       (#1)
"""
import pickle
import random

import pytest

from src.exchange.book import OrderBook
from src.exchange.order import Order, Side


@pytest.fixture
def book():
    """The book from the paper example, orders added in this order."""
    b = OrderBook()
    b.add(Order(1, "a", Side.BUY, 1999, 10))
    b.add(Order(2, "b", Side.BUY, 2000, 5))
    b.add(Order(3, "c", Side.SELL, 2002, 8))
    b.add(Order(4, "d", Side.BUY, 2000, 7))
    return b


# Empty book


def test_empty_book_has_no_best_prices():
    b = OrderBook()
    assert b.best_bid() is None
    assert b.best_ask() is None


def test_empty_book_has_no_volume():
    b = OrderBook()
    assert b.volume_at(Side.BUY, 2000) == 0
    assert b.volume_at(Side.SELL, 2000) == 0


# One side only


def test_only_asks_means_no_best_bid():
    b = OrderBook()
    b.add(Order(1, "a", Side.SELL, 2003, 1))
    assert b.best_bid() is None
    assert b.best_ask() == 2003


def test_only_bids_means_no_best_ask():
    b = OrderBook()
    b.add(Order(1, "a", Side.BUY, 1998, 1))
    assert b.best_bid() == 1998
    assert b.best_ask() is None


# Paper example


def test_best_bid_is_highest_buy_price(book):
    assert book.best_bid() == 2000


def test_best_ask_is_lowest_sell_price(book):
    book.add(Order(5, "e", Side.SELL, 2005, 1))
    assert book.best_ask() == 2002


def test_volume_adds_up_all_orders_at_a_price(book):
    assert book.volume_at(Side.BUY, 2000) == 12
    assert book.volume_at(Side.BUY, 1999) == 10
    assert book.volume_at(Side.SELL, 2002) == 8


def test_volume_is_per_side(book):
    """There are bids at 2000 but no asks, so the SELL side has nothing there."""
    assert book.volume_at(Side.SELL, 2000) == 0


def test_volume_at_missing_price_is_zero(book):
    assert book.volume_at(Side.BUY, 1500) == 0


def test_asking_for_a_missing_price_does_not_create_a_level(book):
    """A lookup must not leave an empty level behind (a ghost order)."""
    book.volume_at(Side.BUY, 1500)
    book.volume_at(Side.SELL, 1500)
    assert set(book.bids) == {1999, 2000}
    assert set(book.asks) == {2002}


# Time priority


def test_orders_at_same_price_keep_arrival_order(book):
    """#2 arrived before #4, so #2 is first in the queue at 2000."""
    assert [o.order_id for o in book.bids[2000]] == [2, 4]


def test_orders_go_to_the_side_they_belong_to(book):
    assert all(o.side == Side.BUY for level in book.bids.values() for o in level)
    assert all(o.side == Side.SELL for level in book.asks.values() for o in level)


# Orders by agent


def assert_index(book):
    """by_agent holds the same orders as orders, split by agent, in the same order."""
    for agent_id, mine in book.by_agent.items():
        assert list(mine) == [i for i, o in book.orders.items() if o.agent_id == agent_id]
    assert sum(len(mine) for mine in book.by_agent.values()) == len(book.orders)


def test_orders_of_gives_only_the_orders_of_that_agent(book):
    book.add(Order(5, "b", Side.BUY, 1990, 1))
    assert list(book.orders_of("b")) == [2, 5]
    assert list(book.orders_of("nobody")) == []


def test_orders_of_follows_fills_and_cancels():
    rng = random.Random(3)
    b = OrderBook()
    for order_id in range(1, 2000):
        price = rng.choice([None, *range(95, 106)])
        b.add(Order(order_id, rng.choice("abc"), rng.choice(list(Side)), price, rng.randint(1, 9)))
        if rng.random() < 0.3 and b.orders:
            assert b.cancel(rng.choice(list(b.orders)))
        assert_index(b)
    assert b.orders


def test_a_book_saved_before_by_agent_still_loads(book):
    del book.by_agent
    back = pickle.loads(pickle.dumps(book))
    assert_index(back)
    assert list(back.orders_of("d")) == [4]
    assert back.orders_of("d")[4] is back.bids[2000][1]
    assert back.cancel(4)
    assert_index(back)
