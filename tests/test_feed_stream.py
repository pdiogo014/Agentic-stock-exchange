"""Real feed, step 1c: the connection to Binance, with reconnect.

The network part is kept thin. FeedState holds what the feed knows (the last book and
the recent trades) and does all the work for each message. run() only connects, hands
each message to FeedState, and connects again when the connection ends or fails.

run() takes the connection, the clock and the sleep as arguments, so the tests give it
fake ones and need no network.
"""
import asyncio
import contextlib
import json

from src.exchange.order import Side
from src.feed.binance import BookTop, FeedTrade
from src.feed.stream import FeedState, backoff, run, stream_url

DEPTH = {"lastUpdateId": 160, "bids": [["97250.40", "1.2"]], "asks": [["97250.50", "0.95"]]}
BOOK = BookTop(update_id=160, bids=[(9725040, 120000)], asks=[(9725050, 95000)])


def depth_msg(update_id=160):
    return json.dumps({"stream": "btcusdt@depth20@100ms", "data": dict(DEPTH, lastUpdateId=update_id)})


def trade_msg(trade_id, maker=False):
    data = {"t": trade_id, "T": 1000 + trade_id, "p": "97250.50", "q": "0.015", "m": maker}
    return json.dumps({"stream": "btcusdt@trade", "data": data})


class FakeWriter:
    def __init__(self):
        self.rows = []

    def write(self, time_ms, book):
        self.rows.append((time_ms, book))


# The address


def test_stream_url():
    assert stream_url() == (
        "wss://data-stream.binance.vision/stream?streams=btcusdt@depth20@100ms/btcusdt@trade"
    )


def test_stream_url_other_symbol():
    assert stream_url("ethusdt") == (
        "wss://data-stream.binance.vision/stream?streams=ethusdt@depth20@100ms/ethusdt@trade"
    )


# Waiting before a new connection


def test_backoff_doubles():
    assert [backoff(a) for a in range(5)] == [1, 2, 4, 8, 16]


def test_backoff_stops_at_one_minute():
    assert backoff(6) == 60
    assert backoff(50) == 60


# FeedState


def test_state_starts_empty():
    state = FeedState()
    assert state.book is None
    assert state.book_time is None
    assert state.trades == []
    assert state.messages == 0
    assert state.errors == 0


def test_depth_message_sets_the_book():
    state = FeedState()
    assert state.handle(depth_msg(), 5000) == "depth"
    assert state.book == BOOK
    assert state.book_time == 5000


def test_depth_message_goes_to_the_writer_with_arrival_time():
    writer = FakeWriter()
    state = FeedState(writer=writer)
    state.handle(depth_msg(1), 5000)
    state.handle(depth_msg(2), 5100)
    assert [t for t, _ in writer.rows] == [5000, 5100]
    assert [b.update_id for _, b in writer.rows] == [1, 2]


def test_trade_message_is_kept():
    state = FeedState()
    assert state.handle(trade_msg(7, maker=True), 5000) == "trade"
    assert state.trades == [FeedTrade(trade_id=7, time_ms=1007, price=9725050, quantity=1500, side=Side.SELL)]
    assert state.book is None


def test_trades_do_not_go_to_the_writer():
    writer = FakeWriter()
    state = FeedState(writer=writer)
    state.handle(trade_msg(1), 5000)
    assert writer.rows == []


def test_only_the_last_trades_are_kept():
    state = FeedState(keep_trades=3)
    for i in range(5):
        state.handle(trade_msg(i), 5000)
    assert [t.trade_id for t in state.trades] == [2, 3, 4]


def test_every_message_is_counted():
    state = FeedState()
    state.handle(depth_msg(), 1)
    state.handle(trade_msg(1), 2)
    state.handle(json.dumps({"result": None, "id": 1}), 3)
    assert state.messages == 3


def test_other_messages_change_nothing():
    state = FeedState()
    assert state.handle(json.dumps({"result": None, "id": 1}), 3) is None
    assert state.book is None
    assert state.trades == []
    assert state.errors == 0


def test_a_broken_message_is_counted_and_skipped():
    state = FeedState()
    assert state.handle("{not json", 1) is None
    assert state.handle(json.dumps({"stream": "btcusdt@trade", "data": {}}), 2) is None
    assert state.errors == 2
    assert state.handle(depth_msg(), 3) == "depth"
    assert state.book == BOOK


# run, with a fake connection


def fake_connect(sessions, urls):
    """Each call to connect takes the next item of sessions: a list of messages to
    send and then end, or an exception to raise."""
    sessions = iter(sessions)

    @contextlib.asynccontextmanager
    async def connect(url):
        urls.append(url)
        session = next(sessions)
        if isinstance(session, Exception):
            raise session

        async def messages():
            for raw in session:
                yield raw

        yield messages()

    return connect


def go(state, sessions, stop):
    urls, sleeps = [], []
    clock = iter(range(1000, 100000, 100))

    async def sleep(seconds):
        sleeps.append(seconds)

    asyncio.run(
        run(
            state,
            url="wss://test",
            connect=fake_connect(sessions, urls),
            clock=lambda: next(clock),
            sleep=sleep,
            stop=stop,
        )
    )
    return urls, sleeps


def test_run_hands_each_message_to_the_state_with_the_clock():
    writer = FakeWriter()
    state = FeedState(writer=writer)
    urls, sleeps = go(state, [[depth_msg(1), trade_msg(1), depth_msg(2)]], stop=lambda: state.messages >= 3)
    assert urls == ["wss://test"]
    assert sleeps == []
    assert [t for t, _ in writer.rows] == [1000, 1200]
    assert len(state.trades) == 1


def test_run_stops_before_connecting_if_told_to():
    state = FeedState()
    urls, _ = go(state, [], stop=lambda: True)
    assert urls == []


def test_run_connects_again_after_the_connection_ends():
    # Binance closes every connection after 24 hours
    state = FeedState()
    urls, sleeps = go(state, [[depth_msg(1)], [depth_msg(2)]], stop=lambda: state.messages >= 2)
    assert len(urls) == 2
    assert sleeps == [1]
    assert state.book.update_id == 2


def test_run_waits_longer_after_each_failure():
    state = FeedState()
    sessions = [OSError("down"), OSError("down"), OSError("down"), [depth_msg()]]
    urls, sleeps = go(state, sessions, stop=lambda: state.messages >= 1)
    assert len(urls) == 4
    assert sleeps == [1, 2, 4]
    assert state.book == BOOK


def test_run_starts_waiting_from_one_again_after_a_good_connection():
    state = FeedState()
    sessions = [OSError("down"), OSError("down"), [depth_msg(1)], OSError("down"), [depth_msg(2)]]
    _, sleeps = go(state, sessions, stop=lambda: state.messages >= 2)
    assert sleeps == [1, 2, 1, 2]
    assert state.book.update_id == 2
