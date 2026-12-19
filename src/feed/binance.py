"""Binance market data turned into engine numbers: prices in cents, quantities in
units of 0.00001 BTC."""
import json
from dataclasses import dataclass
from decimal import Decimal

from src.exchange.order import Side

PRICE_SCALE = 100
QTY_SCALE = 100_000


def to_ticks(text):
    """A price as text to cents, exactly. ValueError if it is not a whole number of cents."""
    return _scaled(text, PRICE_SCALE)

def to_units(text):
    """A quantity as text to units of 0.00001 BTC, exactly. ValueError if not whole."""
    return _scaled(text, QTY_SCALE)

def _scaled(text, scale):
    value = Decimal(text) * scale
    if value != value.to_integral_value():
        raise ValueError(f"not a whole number of steps: {text}")
    return int(value)


@dataclass(frozen=True)
class BookTop:
    """The best levels of the book, best first. Each level is (price, quantity)."""
    update_id: int
    bids: list
    asks: list

    def best_bid(self):
        """The first bid price, or None if there are no bids."""
        if not self.bids:
            return None
        return self.bids[0][0]

    def best_ask(self):
        """The first ask price, or None if there are no asks."""
        if not self.asks:
            return None
        return self.asks[0][0]


@dataclass(frozen=True)
class FeedTrade:
    """One real trade. side is the side that crossed the spread."""
    trade_id: int
    time_ms: int
    price: int
    quantity: int
    side: Side


def parse_depth(data):
    """A depth payload to a BookTop."""
    bids = []
    for price, qty in data["bids"]:
        bids.append((to_ticks(price), to_units(qty)))
    asks = []
    for price, qty in data["asks"]:
        asks.append((to_ticks(price), to_units(qty)))
    return BookTop(update_id=data["lastUpdateId"], bids=bids, asks=asks)

def parse_trade(data):
    """A trade payload to a FeedTrade."""
    if data["m"]:
        side = Side.SELL   # the buyer was resting, so the seller crossed the spread
    else:
        side = Side.BUY    # the seller was resting, so the buyer crossed the spread
    return FeedTrade(
        trade_id=data["t"],
        time_ms=data["T"],
        price=to_ticks(data["p"]),
        quantity=to_units(data["q"]),
        side=side,
    )


def parse_message(raw):
    """One message of the combined stream, as text, to ("depth", BookTop) or
    ("trade", FeedTrade). None for other streams and for messages without "stream"."""
    message = json.loads(raw)
    stream = message.get("stream")
    if stream is None:
        return None
    if "@depth" in stream:
        return ("depth", parse_depth(message["data"]))
    if stream.endswith("@trade"):
        return ("trade", parse_trade(message["data"]))
    return None
