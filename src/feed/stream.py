"""The live connection to Binance: every message goes to a FeedState, and the
connection is opened again when it ends or fails."""
import asyncio
import logging
import time

from src.feed.binance import parse_message

MAX_WAIT = 60

log = logging.getLogger(__name__)


def stream_url(symbol="btcusdt"):
    """The address of the combined stream: the best 20 levels every 100 ms, and every trade."""
    streams = f"{symbol}@depth20@100ms/{symbol}@trade"
    return f"wss://data-stream.binance.vision/stream?streams={streams}"


def backoff(attempt):
    """Seconds to wait before connecting again: 1, 2, 4, 8, ... up to MAX_WAIT."""
    return min(MAX_WAIT, 2**attempt)


def now_ms():
    """The time now, in ms."""
    return int(time.time() * 1000)


class FeedState:
    """What the feed knows: the last book, when it arrived, and the last trades."""

    def __init__(self, writer=None, keep_trades=1000):
        """writer, if given, gets every book. Counters: messages (all), errors (broken),
        and volume (units traded since the start)."""
        self.writer = writer
        self.keep_trades = keep_trades
        self.book = None
        self.book_time = None
        self.trades = []
        self.messages = 0
        self.errors = 0
        self.volume = 0

    def handle(self, raw, now_ms):
        """Handle one message. Returns "depth", "trade", or None for other or broken
        messages. A broken message is counted in errors and does not stop the feed."""
        self.messages += 1
        try:
            parsed = parse_message(raw)
        except (ValueError, KeyError):
            self.errors += 1
            return None
        if parsed is None:
            return None
        kind, value = parsed
        if kind == "depth":
            self.book = value
            self.book_time = now_ms
            if self.writer is not None:
                self.writer.write(now_ms, value)
        else:
            self.trades.append(value)
            self.volume += value.quantity
            if len(self.trades) > self.keep_trades:
                del self.trades[: -self.keep_trades]
        return kind


async def run(state, url=None, connect=None, clock=now_ms, sleep=asyncio.sleep, stop=None):
    """Connect, hand every message to state with the time it arrived, and connect again
    when the connection ends or fails, waiting backoff(attempt) seconds. stop, if
    given, is checked before each connection and after each message."""
    if url is None:
        url = stream_url()
    if connect is None:
        import websockets

        connect = websockets.connect
    attempt = 0
    while stop is None or not stop():
        try:
            async with connect(url) as ws:
                attempt = 0
                async for raw in ws:
                    state.handle(raw, clock())
                    if stop is not None and stop():
                        return
        except Exception as error:  # noqa: BLE001, nothing may stop the recorder
            log.warning("connection failed: %r", error)
        await sleep(backoff(attempt))
        attempt += 1
