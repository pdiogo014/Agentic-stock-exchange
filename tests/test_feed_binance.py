"""Real feed, step 1a: turn Binance messages into engine numbers.

The engine only uses integers. For BTCUSDT:
- prices in cents: "97250.40000000" -> 9725040 (PRICE_SCALE = 100, a tick of $0.01);
- quantities in units of 0.00001 BTC: "0.00123000" -> 123 (QTY_SCALE = 100_000).
Binance sends numbers as text. They are converted exactly, never through a float, and a
value that is not a whole number of ticks or units is an error.

Messages come from the combined stream: {"stream": name, "data": payload}.
- "btcusdt@depth20@100ms": the best 20 levels, {"lastUpdateId", "bids", "asks"}, each
  level ["price", "quantity"], best first.
- "btcusdt@trade": one trade, {"T": trade time in ms, "p", "q", "m": buyer is maker}.
  "m" true means the seller crossed the spread: a market sell.
"""
import json

import pytest

from src.exchange.order import Side
from src.feed.binance import (
    PRICE_SCALE,
    QTY_SCALE,
    BookTop,
    FeedTrade,
    parse_depth,
    parse_message,
    parse_trade,
    to_ticks,
    to_units,
)

DEPTH = {
    "lastUpdateId": 160,
    "bids": [["97250.40000000", "1.20000000"], ["97250.30000000", "0.00080000"]],
    "asks": [["97250.50000000", "0.95000000"], ["97251.00000000", "2.00000000"]],
}

TRADE = {
    "e": "trade",
    "E": 1766166000123,
    "s": "BTCUSDT",
    "t": 5123456789,
    "p": "97250.50000000",
    "q": "0.01500000",
    "T": 1766166000120,
    "m": False,
    "M": True,
}


def wrap(stream, data):
    return json.dumps({"stream": stream, "data": data})


# Scales


def test_scales():
    assert PRICE_SCALE == 100
    assert QTY_SCALE == 100_000


# to_ticks


def test_to_ticks():
    assert to_ticks("97250.40000000") == 9725040
    assert to_ticks("97250.4") == 9725040
    assert to_ticks("0.01") == 1
    assert to_ticks("100") == 10000


def test_to_ticks_is_exact():
    # through a float, 0.29 * 100 is 28.999999999999996
    assert to_ticks("0.29") == 29
    assert to_ticks("1234567.89") == 123456789


def test_to_ticks_refuses_part_of_a_tick():
    with pytest.raises(ValueError):
        to_ticks("97250.405")


# to_units


def test_to_units():
    assert to_units("0.00123000") == 123
    assert to_units("1.20000000") == 120000
    assert to_units("0.00001") == 1
    assert to_units("0") == 0


def test_to_units_refuses_part_of_a_unit():
    with pytest.raises(ValueError):
        to_units("0.000001")


# parse_depth


def test_parse_depth():
    book = parse_depth(DEPTH)
    assert book == BookTop(
        update_id=160,
        bids=[(9725040, 120000), (9725030, 80)],
        asks=[(9725050, 95000), (9725100, 200000)],
    )


def test_parse_depth_best_prices():
    book = parse_depth(DEPTH)
    assert book.best_bid() == 9725040
    assert book.best_ask() == 9725050


def test_parse_depth_empty_side():
    book = parse_depth({"lastUpdateId": 1, "bids": [], "asks": [["10.00", "1"]]})
    assert book.bids == []
    assert book.best_bid() is None
    assert book.best_ask() == 1000


# parse_trade


def test_parse_trade_market_buy():
    assert parse_trade(TRADE) == FeedTrade(
        trade_id=5123456789, time_ms=1766166000120, price=9725050, quantity=1500, side=Side.BUY
    )


def test_parse_trade_market_sell():
    sell = dict(TRADE, m=True)
    assert parse_trade(sell).side == Side.SELL


# parse_message


def test_parse_message_depth():
    kind, value = parse_message(wrap("btcusdt@depth20@100ms", DEPTH))
    assert kind == "depth"
    assert value == parse_depth(DEPTH)


def test_parse_message_trade():
    kind, value = parse_message(wrap("btcusdt@trade", TRADE))
    assert kind == "trade"
    assert value == parse_trade(TRADE)


def test_parse_message_other_stream_is_none():
    assert parse_message(wrap("btcusdt@kline_1m", {"k": {}})) is None


def test_parse_message_without_stream_is_none():
    # replies to subscribe requests look like this
    assert parse_message(json.dumps({"result": None, "id": 1})) is None
