"""Run our agents on past days of the real BTCUSDT market and save the results.

The books come from data/book/btcusdt/ (recorded on the server). The trades are
downloaded from data.binance.vision into data/trades/btcusdt/ the first time a day is
used. A day can only be run once Binance has published it, the day after.

Usage: uv run python tools/backtest.py --days 2026-12-22 [2026-12-23 ...] [--seed 1]
"""
import argparse
import itertools
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.feed.book_file import iter_book_file
from src.feed.trades_file import read_trades_file, trades_file
from src.paper.backtest import results, run


def main(argv=None):
    """Run the days in order as one market, write backtest.json in --out and print a table.

    argv: the options as a list, for tests. None reads them from the command line.
    """
    parser = argparse.ArgumentParser(description="Our agents on past days of real BTCUSDT.")
    parser.add_argument("--days", nargs="+", required=True, help="days as YYYY-MM-DD, in order")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--books", default="data/book/btcusdt")
    parser.add_argument("--trades", default="data/trades/btcusdt")
    parser.add_argument("--out", default="results")
    args = parser.parse_args(argv)

    book_paths = [pathlib.Path(args.books) / f"{day}.jsonl.gz" for day in args.days]
    for path in book_paths:
        if not path.exists():
            parser.error(f"no recorded books: {path}")
    trade_paths = [trades_file(day, args.trades) for day in args.days]

    books = itertools.chain.from_iterable(iter_book_file(p) for p in book_paths)
    trades = itertools.chain.from_iterable(read_trades_file(p) for p in trade_paths)
    began = time.monotonic()
    market = run(books, trades, seed=args.seed)
    if market is None:
        parser.error("no book with both sides")

    table = {"days": args.days, "seed": args.seed, **results(market)}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "backtest.json", "w") as f:
        json.dump(table, f, indent=2)

    print(f"{', '.join(args.days)}: ${table['start_price']:.2f} to ${table['end_price']:.2f}, "
          f"{table['fills']} fills, ${table['fees_usd']:.2f} in fees, {time.monotonic() - began:.0f} s")
    for name, row in table["agents"].items():
        print(f"{name:15} {row['profit_usd']:>10.2f} $  {row['profit_pct']:>7.3f} %  "
              f"drawdown {row['max_drawdown'] * 100:.3f} %  btc {row['btc']:.5f}")
    return table


if __name__ == "__main__":
    main()
