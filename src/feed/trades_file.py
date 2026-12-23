"""Real trades of past days, from the files Binance publishes for free on
data.binance.vision: one zip a day, ready the day after, holding one CSV file with a
line per trade:

    id, price, quantity, quote quantity, time, buyer was the maker, best match

The time is in microseconds since 2025 (milliseconds before). The trades are the same
as those of the live @trade stream, with the same ids, so they become FeedTrades.
"""
import csv
import io
import urllib.request
import zipfile
from pathlib import Path

from src.exchange.order import Side
from src.feed.binance import FeedTrade, to_ticks, to_units

TRADES_URL = "https://data.binance.vision/data/spot/daily/trades/{symbol}/{symbol}-trades-{day}.zip"
MICROSECONDS = 10**14  # a time above this is in microseconds: 10**14 ms is the year 5138


def trades_url(day, symbol="BTCUSDT"):
    """The address of the trades of one day, given as "YYYY-MM-DD"."""
    return TRADES_URL.format(symbol=symbol, day=day)


def parse_trade_row(row):
    """One CSV line, already split into its fields, to a FeedTrade."""
    time = int(row[4])
    if time > MICROSECONDS:
        time //= 1000
    if row[5] == "True":
        side = Side.SELL  # the buyer was resting, so the seller crossed the spread
    else:
        side = Side.BUY  # the seller was resting, so the buyer crossed the spread
    return FeedTrade(trade_id=int(row[0]), time_ms=time, price=to_ticks(row[1]),
                     quantity=to_units(row[2]), side=side)


def download(url, path):
    """Save the file at url to path, through a temporary file, so a download cut half way
    never leaves a file that looks whole. HTTPError 404 if Binance has not published it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with urllib.request.urlopen(url, timeout=60) as response, tmp.open("wb") as f:
        while chunk := response.read(1 << 20):
            f.write(chunk)
    tmp.replace(path)


def trades_file(day, folder, symbol="BTCUSDT", get=download):
    """The path of the zip of one day in folder, downloaded first if it is not there yet.
    get(url, path) does the download; tests pass their own."""
    path = Path(folder) / f"{symbol}-trades-{day}.zip"
    if not path.exists():
        get(trades_url(day, symbol), path)
    return path


def read_trades_file(path):
    """Every trade in a zip, oldest first, one at a time: a day has millions of trades,
    too many to hold in memory at once."""
    with zipfile.ZipFile(path) as z:
        name = z.namelist()[0]
        with z.open(name) as raw:
            for row in csv.reader(io.TextIOWrapper(raw, encoding="ascii")):
                yield parse_trade_row(row)
