"""The frame the site draws, made from what the feed knows, in real units."""
from collections import deque

from src.exchange.order import Side
from src.feed.binance import PRICE_SCALE, QTY_SCALE


def to_dollars(ticks):
    """Cents to dollars: 9725040 -> 97250.4."""
    return ticks / PRICE_SCALE


def to_coins(units):
    """Units of 0.00001 BTC to BTC: 120000 -> 1.2."""
    return units / QTY_SCALE


class FrameMaker:
    """Turns a FeedState into one frame for the site. Keeps the volume of earlier
    frames, to know how much traded in the last window_ms."""

    def __init__(self, asset="BTCUSDT", levels=20, window_ms=60_000, tape=30):
        """levels: book levels per side in the frame (20, all the feed sends, so the page
        can group them). tape: how many of the last market trades go in the frame."""
        self.asset = asset
        self.levels = levels
        self.window_ms = window_ms
        self.tape = tape
        self.seen = deque()

    def frame(self, state, now_ms):
        """The frame at now_ms, or None before the first book. "last" is the price of
        the last trade, or the mid before any trade. "tape" is the last market trades, newest
        first. No agents and no agent trades yet."""
        book = state.book
        if book is None:
            return None

        self.seen.append((now_ms, state.volume))
        while self.seen[0][0] < now_ms - self.window_ms:
            self.seen.popleft()
        window = state.volume - self.seen[0][1]

        if state.trades:
            last = to_dollars(state.trades[-1].price)
        else:
            last = to_dollars(book.best_bid() + book.best_ask()) / 2

        asset = {
            "last": last,
            "best_bid": to_dollars(book.best_bid()),
            "best_ask": to_dollars(book.best_ask()),
            "volume_total": to_coins(state.volume),
            "volume_window": to_coins(window),
            "book": {"bids": self._side(book.bids), "asks": self._side(book.asks)},
            "tape": [self._trade(t) for t in reversed(state.trades[-self.tape :])],
        }
        return {
            "t": now_ms,
            "real_t": now_ms,
            "server_t": now_ms,
            "assets": {self.asset: asset},
            "agents": {},
            "trades": [],
        }

    def _side(self, levels):
        """The first `levels` levels of one side, as [dollars, coins] lists for JSON."""
        return [[to_dollars(price), to_coins(qty)] for price, qty in levels[: self.levels]]

    def _trade(self, trade):
        """One market trade as [time_ms, dollars, coins, side], side "buy" or "sell" as
        the order that crossed the book."""
        side = "buy" if trade.side is Side.BUY else "sell"
        return [trade.time_ms, to_dollars(trade.price), to_coins(trade.quantity), side]
