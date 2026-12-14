"""Tests for step 6: market orders in Order and OrderBook.

Rules:
- A market order is an Order with price None. It takes any price.
- It trades against the other side, best price first, then oldest first, until it has no
  quantity left or the other side is empty.
- It never rests. Whatever is left is dropped, and order.quantity shows how much.
"""
import pytest

from src.exchange.book import OrderBook
from src.exchange.order import Order, Side


def buy(order_id, agent, price, quantity):
    return Order(order_id, agent, Side.BUY, price, quantity)


def sell(order_id, agent, price, quantity):
    return Order(order_id, agent, Side.SELL, price, quantity)


def asks_board():
    """Ana sells 2 at 20, Eva 4 at 21, To 1 at 23."""
    b = OrderBook()
    b.add(sell(1, "ana", 20, 2))
    b.add(sell(2, "eva", 21, 4))
    b.add(sell(3, "to", 23, 1))
    return b


# The order itself


def test_market_order_has_no_price():
    order = buy(1, "ze", None, 5)
    assert order.price is None


def test_limit_price_must_still_be_above_zero():
    with pytest.raises(ValueError):
        buy(1, "ze", 0, 5)


def test_market_order_quantity_must_be_above_zero():
    with pytest.raises(ValueError):
        buy(1, "ze", None, 0)


# Trading


def test_market_buy_walks_up_the_asks():
    b = asks_board()
    trades = b.add(buy(4, "ze", None, 5))
    assert [(t.seller_id, t.quantity, t.price) for t in trades] == [
        ("ana", 2, 20),
        ("eva", 3, 21),
    ]
    assert 20 not in b.asks
    assert b.volume_at(Side.SELL, 21) == 1


def test_market_sell_walks_down_the_bids():
    b = OrderBook()
    b.add(buy(1, "rui", 20, 5))
    b.add(buy(2, "eva", 20, 3))
    b.add(buy(3, "to", 19, 4))
    trades = b.add(sell(4, "ana", None, 10))
    assert [(t.buyer_id, t.quantity, t.price) for t in trades] == [
        ("rui", 5, 20),
        ("eva", 3, 20),
        ("to", 2, 19),
    ]


def test_market_order_takes_any_price():
    """A limit buy at 22 would stop before To's 23. A market buy does not."""
    b = asks_board()
    trades = b.add(buy(4, "ze", None, 7))
    assert [t.price for t in trades] == [20, 21, 23]
    assert b.best_ask() is None


# Never rests


def test_market_order_into_empty_book_does_nothing():
    b = OrderBook()
    order = buy(1, "ze", None, 5)
    assert b.add(order) == []
    assert b.best_bid() is None
    assert order.quantity == 5


def test_what_is_left_is_dropped_not_rested():
    """Ze wants 10, there are 7. He gets 7, the other 3 are dropped."""
    b = asks_board()
    order = buy(4, "ze", None, 10)
    trades = b.add(order)
    assert sum(t.quantity for t in trades) == 7
    assert order.quantity == 3
    assert b.best_bid() is None
    assert b.best_ask() is None


def test_market_order_is_not_in_the_index():
    b = asks_board()
    b.add(buy(4, "ze", None, 10))
    assert 4 not in b.orders
    assert b.cancel(4) is False


def test_dropped_market_order_does_not_trade_later():
    b = OrderBook()
    b.add(buy(1, "ze", None, 5))
    assert b.add(sell(2, "ana", 20, 5)) == []
    assert b.volume_at(Side.SELL, 20) == 5


def test_limit_orders_still_rest():
    """Market orders change nothing for limit orders."""
    b = asks_board()
    b.add(buy(4, "ze", 19, 5))
    assert b.volume_at(Side.BUY, 19) == 5
