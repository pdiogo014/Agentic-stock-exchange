"""The order book recorded to disk: one gzip file of JSON lines per day, in UTC."""
import datetime
import gzip
import json
import pathlib

from src.feed.binance import BookTop


def book_line(time_ms, book):
    """One snapshot as one line of compact JSON, without the newline."""
    data = {
        "t": time_ms,
        "u": book.update_id,
        "b": [list(level) for level in book.bids],
        "a": [list(level) for level in book.asks],
    }
    return json.dumps(data, separators=(",", ":"))


def parse_book_line(line):
    """A line back to (time_ms, BookTop). Levels come back as tuples."""
    d = json.loads(line)
    bids = [tuple(level) for level in d["b"]]
    asks = [tuple(level) for level in d["a"]]
    return d["t"], BookTop(update_id=d["u"], bids=bids, asks=asks)


def day_of(time_ms):
    """The day of a time in ms, in UTC, as "YYYY-MM-DD"."""
    moment = datetime.datetime.fromtimestamp(time_ms / 1000, datetime.UTC)
    return moment.strftime("%Y-%m-%d")


class BookWriter:
    """Writes snapshots to folder/YYYY-MM-DD.jsonl.gz. Appends, and starts a new file
    when the day changes."""

    def __init__(self, folder):
        """folder is made on the first write. self.lines counts the lines written."""
        self.folder = pathlib.Path(folder)
        self.day = None
        self.file = None
        self.lines = 0

    def write(self, time_ms, book):
        """Add one line to the file of that day, opening it if needed."""
        day = day_of(time_ms)
        if day != self.day:
            self.close()
            self.folder.mkdir(parents=True, exist_ok=True)
            self.file = gzip.open(self.folder / f"{day}.jsonl.gz", "at")  # noqa: SIM115, open across writes
            self.day = day
        self.file.write(book_line(time_ms, book) + "\n")
        self.lines += 1

    def close(self):
        """Close the open file, if there is one."""
        if self.file is not None:
            self.file.close()
            self.file = None
            self.day = None


def read_book_file(path):
    """Every (time_ms, BookTop) in a file, as a list. See iter_book_file."""
    return list(iter_book_file(path))


def iter_book_file(path):
    """Every (time_ms, BookTop) in a file, one at a time, so a whole day (864,000 books)
    never sits in memory. A cut last line or a cut gzip file, left by a process that
    died while writing, ends the reading without an error."""
    with gzip.open(path, "rt") as f:
        try:
            for line in f:
                try:
                    book = parse_book_line(line)
                except json.JSONDecodeError:
                    continue
                yield book
        except EOFError:
            pass
