"""Tests for OrderBook, step 3: cancelling resting orders.

Rules:
- cancel(order_id) removes the order from the book and returns True.
- An id that is not in the book (unknown, filled or already cancelled) returns False
  and changes nothing.
- A price level left with no orders is removed.
- book.orders maps order_id to Order for the orders resting in the book, and only those.
"""
from src.exchange.book import OrderBook
from src.exchange.order import Order, Side


def buy(order_id, agent, price, quantity):
    return Order(order_id, agent, Side.BUY, price, quantity)


def sell(order_id, agent, price, quantity):
    return Order(order_id, agent, Side.SELL, price, quantity)


def queue_ids(levels, price):
    return [o.order_id for o in levels[price]]


def market_board():
    """Rui 5 at 20, Eva 3 at 20, To 4 at 19, Ana sells 2 at 22."""
    b = OrderBook()
    b.add(buy(1, "rui", 20, 5))
    b.add(buy(2, "eva", 20, 3))
    b.add(buy(3, "to", 19, 4))
    b.add(sell(4, "ana", 22, 2))
    return b


# Cancelling


def test_cancel_resting_order_returns_true_and_removes_it():
    b = market_board()
    assert b.cancel(1) is True
    assert queue_ids(b.bids, 20) == [2]
    assert b.volume_at(Side.BUY, 20) == 3


def test_cancel_in_the_middle_keeps_the_order_of_the_others():
    b = OrderBook()
    for order_id in [1, 2, 3]:
        b.add(buy(order_id, "x", 20, 1))
    b.cancel(2)
    assert queue_ids(b.bids, 20) == [1, 3]


def test_cancel_last_order_at_a_price_removes_the_level():
    b = market_board()
    b.cancel(3)
    assert 19 not in b.bids


def test_cancel_best_level_moves_the_best_price():
    b = market_board()
    b.cancel(1)
    b.cancel(2)
    assert 20 not in b.bids
    assert b.best_bid() == 19


def test_cancel_works_on_the_sell_side():
    b = market_board()
    assert b.cancel(4) is True
    assert b.best_ask() is None


# Nothing to cancel


def test_cancel_unknown_id_returns_false():
    b = market_board()
    assert b.cancel(99) is False
    assert b.volume_at(Side.BUY, 20) == 8


def test_cancel_twice_returns_false_the_second_time():
    b = market_board()
    assert b.cancel(1) is True
    assert b.cancel(1) is False


def test_cancel_filled_resting_order_returns_false():
    """Rui is filled by Ana, so there is nothing left to cancel."""
    b = market_board()
    b.add(sell(5, "ana", 20, 5))
    assert b.cancel(1) is False


def test_cancel_fully_filled_incoming_order_returns_false():
    """An incoming order that fills at once never rests, so it cannot be cancelled."""
    b = market_board()
    b.add(sell(5, "ana", 20, 2))
    assert b.cancel(5) is False


# Cancel and matching together


def test_cancel_rest_of_a_partly_filled_order():
    b = market_board()
    b.add(sell(5, "ana", 20, 2))
    assert b.cancel(1) is True
    assert queue_ids(b.bids, 20) == [2]


def test_cancel_rest_of_an_incoming_order_that_rested():
    """Ana sells 10 at 20, trades 8, rests 2. She can cancel those 2."""
    b = market_board()
    b.add(sell(5, "ana", 20, 10))
    assert b.cancel(5) is True
    assert b.volume_at(Side.SELL, 20) == 0


def test_cancelled_order_does_not_trade():
    b = market_board()
    b.cancel(1)
    trades = b.add(sell(5, "ana", 20, 1))
    assert [t.buyer_id for t in trades] == ["eva"]


# The index


def test_index_holds_exactly_the_resting_orders():
    b = market_board()
    b.add(sell(5, "ana", 20, 6))   # fills Rui, takes 1 from Eva
    b.add(buy(6, "ze", 23, 1))     # fills 1 of Ana's 2 at 22
    b.cancel(3)
    resting = {o.order_id for levels in (b.bids, b.asks)
               for queue in levels.values() for o in queue}
    assert set(b.orders) == resting == {2, 4}
