"""Past candles from Binance (klines), for the chart of a live market.

Binance keeps every candle since a pair started, so they never need to be recorded: the
order book is the only part we have to save ourselves (tools/record_book.py). One request
gives the last `limit` candles of one size, at most 1000: 1000 one minute candles are the
last 16 hours, 1000 one hour candles the last 41 days.

Rows are [open time in ms, open, high, low, close, volume in coins], the format the site
uses for its candles.
"""
import json
import urllib.request

KLINES_URL = "https://data-api.binance.vision/api/v3/klines"
INTERVALS = ("1m", "5m", "15m", "1h", "4h", "1d")


def klines_url(symbol, interval, limit=1000):
    """The address of the last `limit` candles of one size."""
    return f"{KLINES_URL}?symbol={symbol.upper()}&interval={interval}&limit={limit}"


def parse_klines(rows):
    """Binance kline rows to site rows. Binance sends prices and volume as text."""
    return [[r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])] for r in rows]


def get_json(url, timeout=10):
    """GET an address and read the JSON answer."""
    with urllib.request.urlopen(url, timeout=timeout) as answer:
        return json.load(answer)


def history_message(symbol, get=get_json, limit=1000):
    """The past candles of every size, as one message for the site. get is the function
    that reads an address; the tests give a fake one."""
    candles = {interval: parse_klines(get(klines_url(symbol, interval, limit))) for interval in INTERVALS}
    return {"type": "history", "asset": symbol.upper(), "candles": candles}
