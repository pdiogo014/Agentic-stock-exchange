"""Real feed, live site: the frame the page draws, made from what the feed knows.

The page already knows this format (site/static/fixtures/frame_example.json). The engine
keeps integers; the page wants real units, so prices go back to dollars and quantities
to BTC: 9725040 cents is 97250.4, 120000 units is 1.2 BTC.

There are no agents on the real feed yet, so "agents" and "trades" stay empty.
"""
from src.exchange.order import Side
from src.feed.binance import BookTop, FeedTrade
from src.feed.live_frame import FrameMaker, to_coins, to_dollars
from src.feed.stream import FeedState

BOOK = BookTop(
    update_id=160,
    bids=[(9725040, 120000), (9725030, 80), (9725000, 5)],
    asks=[(9725050, 95000), (9725100, 200000)],
)


def fed_state(book=BOOK, trades=(), volume=0):
    state = FeedState()
    state.book = book
    state.book_time = 1000
    state.trades = list(trades)
    state.volume = volume
    return state


def trade(price, quantity=100, time_ms=900, side=Side.BUY):
    return FeedTrade(trade_id=1, time_ms=time_ms, price=price, quantity=quantity, side=side)


# Units


def test_to_dollars():
    assert to_dollars(9725040) == 97250.4
    assert to_dollars(1) == 0.01


def test_to_coins():
    assert to_coins(120000) == 1.2
    assert to_coins(1) == 0.00001


# The frame


def test_no_frame_before_the_first_book():
    assert FrameMaker().frame(FeedState(), 1000) is None


def test_frame_has_the_page_format():
    frame = FrameMaker().frame(fed_state(trades=[trade(9725050)]), 5000)
    assert set(frame) == {"t", "real_t", "server_t", "assets", "agents", "trades"}
    assert frame["t"] == frame["real_t"] == frame["server_t"] == 5000
    assert frame["agents"] == {}
    assert frame["trades"] == []
    assert list(frame["assets"]) == ["BTCUSDT"]


def test_asset_in_real_units():
    a = FrameMaker().frame(fed_state(trades=[trade(9725050)]), 5000)["assets"]["BTCUSDT"]
    assert a["last"] == 97250.5
    assert a["best_bid"] == 97250.4
    assert a["best_ask"] == 97250.5
    assert a["book"]["bids"] == [[97250.4, 1.2], [97250.3, 0.0008], [97250.0, 0.00005]]
    assert a["book"]["asks"] == [[97250.5, 0.95], [97251.0, 2.0]]


def test_last_is_the_last_trade():
    state = fed_state(trades=[trade(9725000), trade(9725100)])
    assert FrameMaker().frame(state, 1)["assets"]["BTCUSDT"]["last"] == 97251.0


def test_last_is_the_mid_before_any_trade():
    a = FrameMaker().frame(fed_state(), 1)["assets"]["BTCUSDT"]
    assert a["last"] == 97250.45


def test_book_is_cut_to_levels():
    a = FrameMaker(levels=2).frame(fed_state(), 1)["assets"]["BTCUSDT"]
    assert len(a["book"]["bids"]) == 2
    assert len(a["book"]["asks"]) == 2


def test_other_asset_name():
    frame = FrameMaker(asset="ETHUSDT").frame(fed_state(), 1)
    assert list(frame["assets"]) == ["ETHUSDT"]


def test_volume_total_in_coins():
    a = FrameMaker().frame(fed_state(volume=250000), 1)["assets"]["BTCUSDT"]
    assert a["volume_total"] == 2.5


# Volume in the last window


def test_volume_window_is_what_traded_in_the_last_minute():
    maker = FrameMaker(window_ms=60_000)
    state = fed_state()
    rows = [(0, 0), (30_000, 500000), (60_000, 800000), (90_000, 1000000)]
    windows = []
    for t, volume in rows:
        state.volume = volume
        windows.append(maker.frame(state, t)["assets"]["BTCUSDT"]["volume_window"])
    # at 90 s the window starts at 30 s, when 5 BTC had traded: 10 - 5
    assert windows == [0.0, 5.0, 8.0, 5.0]


def test_volume_window_at_the_start_counts_from_the_first_frame():
    maker = FrameMaker()
    state = fed_state(volume=300000)
    assert maker.frame(state, 0)["assets"]["BTCUSDT"]["volume_window"] == 0.0
    state.volume = 400000
    assert maker.frame(state, 200)["assets"]["BTCUSDT"]["volume_window"] == 1.0


# The feed counts the volume


def test_feed_state_counts_traded_volume():
    import json

    state = FeedState()
    for q in ("0.015", "0.5"):
        data = {"t": 1, "T": 1, "p": "97250.50", "q": q, "m": False}
        state.handle(json.dumps({"stream": "btcusdt@trade", "data": data}), 1)
    assert state.volume == 1500 + 50000


# The tape: the last market trades, for the page's trade list


def test_tape_is_empty_before_any_trade():
    a = FrameMaker().frame(fed_state(), 1)["assets"]["BTCUSDT"]
    assert a["tape"] == []


def test_tape_has_time_price_size_and_side_in_real_units():
    trades = [trade(9725000, 120000, time_ms=900), trade(9725100, 5, time_ms=950, side=Side.SELL)]
    a = FrameMaker().frame(fed_state(trades=trades), 1000)["assets"]["BTCUSDT"]
    assert a["tape"] == [[950, 97251.0, 0.00005, "sell"], [900, 97250.0, 1.2, "buy"]]


def test_tape_keeps_only_the_newest_trades():
    trades = [trade(9725000 + i, time_ms=i) for i in range(10)]
    a = FrameMaker(tape=3).frame(fed_state(trades=trades), 1000)["assets"]["BTCUSDT"]
    assert [row[0] for row in a["tape"]] == [9, 8, 7]


def test_book_has_all_twenty_levels_by_default():
    deep = BookTop(update_id=1, bids=[(9725000 - i, 1) for i in range(25)], asks=[(9725100 + i, 1) for i in range(25)])
    a = FrameMaker().frame(fed_state(book=deep), 1)["assets"]["BTCUSDT"]
    assert len(a["book"]["bids"]) == 20
    assert len(a["book"]["asks"]) == 20
