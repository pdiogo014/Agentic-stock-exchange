"""Real trades of past days, from Binance's daily files: one zip, one CSV line a trade."""
import zipfile

from src.exchange.order import Side
from src.feed.binance import FeedTrade
from src.feed.trades_file import parse_trade_row, read_trades_file, trades_file, trades_url

# Two lines as Binance writes them for 2026-12-22, the time in microseconds
LINES = (
    "7061583075,45047.52000000,0.00017000,7.65807840,1797897600170950,True,True\n"
    "7061583076,45047.53000000,0.01000000,450.47530000,1797897600271000,False,True\n"
)


def write_zip(path, text=LINES, name="BTCUSDT-trades-2026-12-22.csv"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(name, text)


def test_the_address_of_a_day():
    assert trades_url("2026-12-22") == (
        "https://data.binance.vision/data/spot/daily/trades/BTCUSDT/BTCUSDT-trades-2026-12-22.zip")


def test_a_line_in_engine_units():
    row = LINES.splitlines()[0].split(",")
    assert parse_trade_row(row) == FeedTrade(
        trade_id=7061583075, time_ms=1797897600170, price=4504752, quantity=17, side=Side.SELL)


def test_the_buyer_crossed_when_the_buyer_was_not_the_maker():
    row = LINES.splitlines()[1].split(",")
    assert parse_trade_row(row).side == Side.BUY


def test_a_time_in_milliseconds_stays_as_it_is():
    row = ["1", "100.00", "1.00000", "100.0", "1700000000123", "True", "True"]
    assert parse_trade_row(row).time_ms == 1700000000123


def test_reading_a_zip(tmp_path):
    path = tmp_path / "day.zip"
    write_zip(path)
    trades = list(read_trades_file(path))
    assert [t.trade_id for t in trades] == [7061583075, 7061583076]
    assert [t.price for t in trades] == [4504752, 4504753]
    assert trades[1].quantity == 1000


def test_reading_gives_one_trade_at_a_time(tmp_path):
    path = tmp_path / "day.zip"
    write_zip(path)
    trades = read_trades_file(path)
    assert next(trades).trade_id == 7061583075  # a generator, not a list


def test_a_day_is_downloaded_once(tmp_path):
    asked = []

    def get(url, path):
        asked.append(url)
        write_zip(path)

    first = trades_file("2026-12-22", tmp_path, get=get)
    second = trades_file("2026-12-22", tmp_path, get=get)
    assert first == second == tmp_path / "BTCUSDT-trades-2026-12-22.zip"
    assert asked == [trades_url("2026-12-22")]
