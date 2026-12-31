"""Every trade of our agents, kept on disk: one gzip file of JSON lines per market and day, in UTC.

The site keeps only the last trades of each agent, so that a page opens fast. This file keeps
them all, for looking at an agent's trades later. Two kinds of line:

    {"k":"fill","id":7,"t":1798700000000,"price":10.01,"qty":3,"side":"buy","buyer":"momentum","seller":null}
    {"k":"trip","agent":"momentum","side":"long","qty":3,"entry_t":...,"entry_price":...,"exit_t":...,"exit_price":...,"pnl":0.12}

A fill is one trade with one of our agents on a side (side is that of the order that crossed the
spread). A trip is a round trip that ended: the position came back to zero or changed sign.
"""
import gzip
import json
import pathlib
import time

from src.feed.book_file import day_of

FLUSH_EVERY = 60  # seconds between two flushes to disk, so a crash loses at most a minute


class TradeLog:
    """Writes to folder/<market>/YYYY-MM-DD.jsonl.gz, market in lower case. Appends, and
    starts a new file when the day of a market changes."""

    def __init__(self, folder, clock=time.monotonic):
        """folder is made on the first write. self.lines counts the lines written."""
        self.folder = pathlib.Path(folder)
        self.clock = clock
        self.files = {}  # market -> (day, open file)
        self.lines = 0
        self.flushed = clock()

    def _write(self, market, time_ms, data):
        day = day_of(time_ms)
        held = self.files.get(market)
        if held is None or held[0] != day:
            if held is not None:
                held[1].close()
            folder = self.folder / market.lower()
            folder.mkdir(parents=True, exist_ok=True)
            held = (day, gzip.open(folder / f"{day}.jsonl.gz", "at"))  # noqa: SIM115, open across writes
            self.files[market] = held
        held[1].write(json.dumps(data, separators=(",", ":")) + "\n")
        self.lines += 1

    def write(self, fills, trips):
        """Add the new trades and the round trips that ended, in the shape the site gets
        them in a frame ("trades" and "closed_trades"). Each goes to the file of its market
        and of its own day: the day of the trade, or of the exit of the round trip."""
        for row in fills:
            data = {"k": "fill", **{key: value for key, value in row.items() if key not in ("asset", "status")}}
            self._write(row["asset"], row["t"], data)
        for trip in trips:
            data = {"k": "trip", **{key: value for key, value in trip.items() if key != "asset"}}
            self._write(trip["asset"], trip["exit_t"], data)
        if self.clock() - self.flushed >= FLUSH_EVERY:
            self.flush()

    def flush(self):
        """Hand what was written to the disk."""
        for _, file in self.files.values():
            file.flush()
        self.flushed = self.clock()

    def close(self):
        """Close the open files."""
        for _, file in self.files.values():
            file.close()
        self.files = {}


def read_trade_log(path):
    """Every line of a file, as a list of dicts. A cut last line or a cut gzip file, left by
    a process that died while writing, ends the reading without an error."""
    rows = []
    with gzip.open(path, "rt") as f:
        try:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        except EOFError:
            pass
    return rows
