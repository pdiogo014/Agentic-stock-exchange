"""Past candles from Binance for the live chart: the address, the rows, the message."""
from src.feed.klines import INTERVALS, history_message, klines_url, parse_klines

ROW = [1797850800000, "45120.00000000", "45282.73000000", "44900.01000000", "45159.03000000",
       "992.73510000", 1797854399999, "44763298.85", 212274, "437.09", "19710398.26", "0"]


def test_intervals_are_the_site_candle_sizes():
    assert INTERVALS == ("1m", "5m", "15m", "1h", "4h", "1d")


def test_klines_url():
    assert klines_url("btcusdt", "1h", 500) == (
        "https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1h&limit=500"
    )


def test_klines_url_default_limit_is_the_most_binance_gives():
    assert klines_url("BTCUSDT", "1m").endswith("&limit=1000")


def test_parse_klines_keeps_time_and_ohlcv_as_numbers():
    assert parse_klines([ROW]) == [[1797850800000, 45120.0, 45282.73, 44900.01, 45159.03, 992.7351]]


def test_parse_klines_empty():
    assert parse_klines([]) == []


def test_history_message_asks_for_every_size():
    asked = []

    def fake_get(url):
        asked.append(url)
        return [ROW]

    message = history_message("btcusdt", get=fake_get, limit=3)
    assert asked == [klines_url("btcusdt", i, 3) for i in INTERVALS]
    assert message["type"] == "history"
    assert message["asset"] == "BTCUSDT"
    assert list(message["candles"]) == list(INTERVALS)
    assert message["candles"]["1h"] == parse_klines([ROW])
