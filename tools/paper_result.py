"""Save how our agents did in the live paper trading, one row per whole UTC day.

Reads the state that tools/live_server.py saves every minute, and changes nothing in it.
Writes paper/result.json in --out, in the shape of src/experiment/result.py. The state only
has the last 7 days minute by minute, so the days already in that file are kept: run it at
least once a week.

Usage: uv run python tools/paper_result.py [--state data/paper/state.pkl]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.experiment.result import commit, make_result, write_json
from src.paper.backtest import live_rows
from src.paper.live import PaperMarket


def main(argv=None):
    """argv: the options as a list, for tests. None reads them from the command line."""
    parser = argparse.ArgumentParser(description="Results of the live paper trading.")
    parser.add_argument("--state", default="data/paper/state.pkl")
    parser.add_argument("--out", default="results")
    args = parser.parse_args(argv)
    market = PaperMarket.load(args.state)
    if market is None:
        parser.error(f"no paper market at {args.state}")
    path = Path(args.out) / "paper" / "result.json"
    days = {}
    if path.exists():
        days = {(row["unit"], row["strategy"]): row for row in json.loads(path.read_text())["rows"]}
    days.update({(row["unit"], row["strategy"]): row for row in live_rows(market)})
    rows = [days[key] for key in sorted(days)]
    if not rows:
        parser.error("no whole day yet")
    config = {"started_ms": market.started, "saved_ms": market.now_ms}
    result = make_result("paper", "paper", "BTCUSDT", config, "day", rows, commit())
    write_json(path, result)
    for row in rows:
        print(f"{row['unit']}  {row['strategy']:15} {row['trader']['profit_usd']:>10.2f} $")
    return result


if __name__ == "__main__":
    main()
