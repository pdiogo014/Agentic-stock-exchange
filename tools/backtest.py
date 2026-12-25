"""Run our agents on past days of the real BTCUSDT market and save the results.

The books come from data/book/btcusdt/ (recorded on the server). The trades are
downloaded from data.binance.vision into data/trades/btcusdt/ the first time a day is
used. A day can only be run once Binance has published it, the day after.

Usage: uv run python tools/backtest.py --days 2026-12-22 [2026-12-23 ...] [--seed 1]
"""
import argparse
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.experiment.result import commit, make_result, write_json
from src.feed.book_file import iter_book_file
from src.feed.trades_file import read_trades_file, trades_file
from src.paper.backtest import about, rows, run


def main(argv=None):
    """Run each day as a market of its own, with new agents and new cash, so the days can
    be compared and averaged. Write backtest/result.json in --out, in the shape of
    src/experiment/result.py, and print a table.

    argv: the options as a list, for tests. None reads them from the command line.
    """
    parser = argparse.ArgumentParser(description="Our agents on past days of real BTCUSDT.")
    parser.add_argument("--days", nargs="+", required=True, help="days as YYYY-MM-DD")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--books", default="data/book/btcusdt")
    parser.add_argument("--trades", default="data/trades/btcusdt")
    parser.add_argument("--out", default="results")
    args = parser.parse_args(argv)

    days = sorted(set(args.days))
    book_paths = {day: pathlib.Path(args.books) / f"{day}.jsonl.gz" for day in days}
    for path in book_paths.values():
        if not path.exists():
            parser.error(f"no recorded books: {path}")

    all_rows = []
    markets = {}
    for day in days:
        began = time.monotonic()
        market = run(iter_book_file(book_paths[day]), read_trades_file(trades_file(day, args.trades)), seed=args.seed)
        if market is None:
            parser.error(f"no book with both sides on {day}")
        info = markets[day] = about(market)
        all_rows += rows(market, day)
        print(f"{day}: ${info['start_price']:.2f} to ${info['end_price']:.2f}, {info['fills']} fills, "
              f"${info['fees_usd']:.2f} in fees, {time.monotonic() - began:.0f} s", flush=True)

    config = {"days": days, "seed": args.seed, "markets": markets}
    result = make_result("backtest", "backtest", "BTCUSDT", config, "day", all_rows, commit())
    write_json(pathlib.Path(args.out) / "backtest" / "result.json", result)
    for row in all_rows:
        r = row["trader"]
        print(f"{row['unit']}  {row['strategy']:15} {r['profit_usd']:>10.2f} $  {r['profit_pct']:>7.3f} %  "
              f"drawdown {r['max_drawdown'] * 100:.3f} %  btc {r['btc']:.5f}")
    return result


if __name__ == "__main__":
    main()
