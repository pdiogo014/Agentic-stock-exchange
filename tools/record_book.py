"""Record the live Binance order book to one gzip file per day, until stopped.

Usage: uv run python tools/record_book.py [--symbol btcusdt] [--out data/book]
       [--minutes M] [--report 60]

Files go to OUT/SYMBOL/YYYY-MM-DD.jsonl.gz (see src/feed/book_file.py). Without
--minutes it runs until stopped with Ctrl+C or by the service manager.
"""
import argparse
import asyncio
import logging
import pathlib
import signal
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.feed.book_file import BookWriter
from src.feed.stream import FeedState, run, stream_url

log = logging.getLogger("record_book")


async def report(state, writer, every):
    """Every `every` seconds, log how many messages, broken messages and book lines."""
    while True:
        await asyncio.sleep(every)
        log.info(
            "messages %d, errors %d, book lines %d, file %s",
            state.messages,
            state.errors,
            writer.lines,
            writer.day,
        )


async def record(state, writer, symbol, minutes, every):
    """Run the feed until the deadline (or forever), with the report beside it."""
    stop = None
    if minutes is not None:
        deadline = time.time() + minutes * 60
        stop = lambda: time.time() >= deadline
    reporter = asyncio.create_task(report(state, writer, every))
    try:
        await run(state, url=stream_url(symbol), stop=stop)
    finally:
        reporter.cancel()


def on_term(signum, frame):
    """The service manager stops us with SIGTERM: leave like Ctrl+C, so the file closes."""
    raise SystemExit(0)


def main(argv=None):
    """Read the options, record, and always close the open file at the end."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--symbol", default="btcusdt")
    parser.add_argument("--out", default=str(ROOT / "data" / "book"))
    parser.add_argument("--minutes", type=float, default=None)
    parser.add_argument("--report", type=float, default=60, help="seconds between status lines")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, on_term)

    folder = pathlib.Path(args.out) / args.symbol
    writer = BookWriter(folder)
    state = FeedState(writer=writer)
    log.info("recording %s to %s", args.symbol, folder)
    try:
        asyncio.run(record(state, writer, args.symbol, args.minutes, args.report))
    except KeyboardInterrupt:
        pass
    finally:
        writer.close()
        log.info("stopped: messages %d, errors %d, book lines %d", state.messages, state.errors, writer.lines)


if __name__ == "__main__":
    main()
