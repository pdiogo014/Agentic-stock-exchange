"""What each agent bought and sold in every candle, for the arrows on the chart."""
from src.market.trade_bars import KEEP, TradeBars

SIZES = {"1m": 60_000, "5m": 300_000}


def test_trades_add_up_in_the_candle_of_every_size():
    bars = TradeBars(SIZES)
    bars.add("momentum", "buy", 2, 10.0, 60_000)
    bars.add("momentum", "buy", 1, 13.0, 119_999)
    bars.add("momentum", "sell", 1, 12.0, 120_000)
    assert bars.rows["1m"]["momentum"] == [[60_000, 2, 3, 33.0, 0, 0, 0.0], [120_000, 0, 0, 0.0, 1, 1, 12.0]]
    assert bars.rows["5m"]["momentum"] == [[0, 2, 3, 33.0, 1, 1, 12.0]]


def test_a_trade_between_two_of_ours_counts_for_both():
    bars = TradeBars(SIZES)
    bars.add_rows([{"t": 0, "price": 10.0, "qty": 4, "buyer": "momentum", "seller": "noise_1"},
                   {"t": 0, "price": 10.0, "qty": 4, "buyer": None, "seller": "noise_1"}])
    assert bars.rows["1m"]["momentum"] == [[0, 1, 4, 40.0, 0, 0, 0.0]]
    assert bars.rows["1m"]["noise_1"] == [[0, 0, 0, 0.0, 2, 8, 80.0]]


def test_only_the_last_candles_are_kept():
    bars = TradeBars(SIZES)
    for i in range(KEEP + 10):
        bars.add("momentum", "buy", 1, 10.0, i * 60_000)
    rows = bars.rows["1m"]["momentum"]
    assert len(rows) == KEEP
    assert rows[-1][0] == (KEEP + 9) * 60_000


def test_the_message_has_no_noise_of_the_sums():
    bars = TradeBars(SIZES)
    for _ in range(3):
        bars.add("momentum", "buy", 0.1, 1.0, 0)
    assert bars.message()["1m"] == {"momentum": [[0, 3, 0.3, 0.3, 0, 0, 0.0]]}
