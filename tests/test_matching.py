"""Tests for OrderBook, step 2: matching.

Rules:
- An incoming order trades while it has quantity left and the best price on the other
  side is good enough for it (a sell at or below the best bid, a buy at or above the
  best ask).
- Best price first, then the oldest order at that price.
- The trade price is the price of the resting order.
- Whatever is left of the incoming order rests in the book.
- A price level left with no orders is removed.

Prices here are small numbers so the cases read like the examples on paper.
"""
from src.exchange.book import OrderBook
from src.exchange.order import Order, Side
from src.exchange.trade import Trade


def buy(order_id, agent, price, quantity):
    return Order(order_id, agent, Side.BUY, price, quantity)


def sell(order_id, agent, price, quantity):
    return Order(order_id, agent, Side.SELL, price, quantity)


def queue_at(levels, price):
    """(order_id, quantity) for each order at one price, front of the queue first."""
    return [(o.order_id, o.quantity) for o in levels[price]]


# No trade


def test_order_into_empty_book_rests_and_makes_no_trades():
    b = OrderBook()
    assert b.add(buy(1, "rui", 20, 5)) == []
    assert b.best_bid() == 20


def test_prices_that_do_not_meet_make_no_trade():
    b = OrderBook()
    b.add(buy(1, "rui", 20, 5))
    assert b.add(sell(2, "ana", 22, 5)) == []
    assert b.best_bid() == 20
    assert b.best_ask() == 22


def test_buy_below_best_ask_makes_no_trade():
    """Ana sells 2 at 20, Ze buys 5 up to 19: no trade, Ze rests."""
    b = OrderBook()
    b.add(sell(1, "ana", 20, 2))
    assert b.add(buy(2, "ze", 19, 5)) == []
    assert b.volume_at(Side.BUY, 19) == 5
    assert b.volume_at(Side.SELL, 20) == 2


# One resting order


def test_same_quantity_fills_both_and_empties_the_book():
    b = OrderBook()
    b.add(buy(1, "rui", 20, 5))
    trades = b.add(sell(2, "ana", 20, 5))
    assert trades == [Trade(buy_order_id=1, sell_order_id=2, buyer_id="rui",
                            seller_id="ana", price=20, quantity=5)]
    assert b.best_bid() is None
    assert b.best_ask() is None


def test_smaller_incoming_order_leaves_the_rest_of_the_resting_order():
    b = OrderBook()
    b.add(buy(1, "rui", 20, 5))
    trades = b.add(sell(2, "ana", 20, 2))
    assert [(t.quantity, t.price) for t in trades] == [(2, 20)]
    assert queue_at(b.bids, 20) == [(1, 3)]
    assert b.best_ask() is None


def test_bigger_incoming_order_rests_what_is_left():
    b = OrderBook()
    b.add(buy(1, "rui", 20, 5))
    trades = b.add(sell(2, "ana", 20, 8))
    assert [(t.quantity, t.price) for t in trades] == [(5, 20)]
    assert b.best_bid() is None
    assert queue_at(b.asks, 20) == [(2, 3)]


def test_trade_price_is_the_resting_price():
    """Ana would take 18, Rui pays up to 20: they trade at 20."""
    b = OrderBook()
    b.add(buy(1, "rui", 20, 5))
    trades = b.add(sell(2, "ana", 18, 4))
    assert [(t.quantity, t.price) for t in trades] == [(4, 20)]
    assert queue_at(b.bids, 20) == [(1, 1)]


def test_trade_price_is_the_resting_price_for_a_buy_too():
    b = OrderBook()
    b.add(sell(1, "ana", 20, 5))
    trades = b.add(buy(2, "rui", 25, 5))
    assert [(t.quantity, t.price) for t in trades] == [(5, 20)]


def test_trade_names_buyer_and_seller_whichever_side_arrives():
    b = OrderBook()
    b.add(sell(1, "ana", 20, 5))
    (trade,) = b.add(buy(2, "rui", 20, 5))
    assert (trade.buy_order_id, trade.buyer_id) == (2, "rui")
    assert (trade.sell_order_id, trade.seller_id) == (1, "ana")


# Several resting orders (Rui 5 at 20, Eva 3 at 20, To 4 at 19)


def market_board():
    b = OrderBook()
    b.add(buy(1, "rui", 20, 5))
    b.add(buy(2, "eva", 20, 3))
    b.add(buy(3, "to", 19, 4))
    return b


def test_best_price_first_then_arrival_order():
    """Ana sells 10 down to 19: Rui 5 at 20, Eva 3 at 20, To 2 at 19."""
    b = market_board()
    trades = b.add(sell(4, "ana", 19, 10))
    assert [(t.buyer_id, t.quantity, t.price) for t in trades] == [
        ("rui", 5, 20),
        ("eva", 3, 20),
        ("to", 2, 19),
    ]
    assert queue_at(b.bids, 19) == [(3, 2)]
    assert b.best_ask() is None


def test_matching_stops_at_the_limit_price_and_the_rest_rests():
    """Ana sells 10 at 20 or more: Rui and Eva trade, To does not, Ana rests 2 at 20."""
    b = market_board()
    trades = b.add(sell(4, "ana", 20, 10))
    assert [(t.buyer_id, t.quantity) for t in trades] == [("rui", 5), ("eva", 3)]
    assert queue_at(b.bids, 19) == [(3, 4)]
    assert queue_at(b.asks, 20) == [(4, 2)]


def test_empty_level_is_removed():
    """After Rui and Eva are filled there is no level at 20 any more."""
    b = market_board()
    b.add(sell(4, "ana", 20, 8))
    assert 20 not in b.bids
    assert b.best_bid() == 19


def test_buy_walks_up_several_ask_levels():
    b = OrderBook()
    b.add(sell(1, "ana", 20, 2))
    b.add(sell(2, "eva", 21, 4))
    b.add(sell(3, "to", 23, 1))
    trades = b.add(buy(4, "ze", 22, 5))
    assert [(t.seller_id, t.quantity, t.price) for t in trades] == [
        ("ana", 2, 20),
        ("eva", 3, 21),
    ]
    assert 20 not in b.asks
    assert queue_at(b.asks, 21) == [(2, 1)]
    assert b.best_bid() is None


def test_book_never_stays_crossed():
    """After any add, the best bid is below the best ask."""
    b = market_board()
    for order in [sell(4, "ana", 20, 6), sell(5, "eva", 19, 1), buy(6, "ze", 21, 3)]:
        b.add(order)
        bid, ask = b.best_bid(), b.best_ask()
        if bid is not None and ask is not None:
            assert bid < ask
