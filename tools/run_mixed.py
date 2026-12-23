"""Run the mixed market over many seeds and save how each type of agent did.

Usage: uv run python tools/run_mixed.py [--seeds 10] [--minutes 60] [--every 10]
       [--momentum 5] [--reversion 5] [--maker 1]
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.analysis.batch import average, average_profile, average_types, measure_types, steps_for

COLUMNS = ["agents", "profit", "profit_pct", "sharpe", "sortino", "max_drawdown", "win_rate", "trades"]


def cell(stats):
    """mean ± sd with 3 decimals, or - when the measure is None."""
    if stats["mean"] is None:
        return "-"
    return f"{stats['mean']:.3f} ± {stats['sd']:.3f}"


def main(argv=None):
    """Run the seeds, write mixed.json in --out, print two tables (equity and trading
    equity) with one line per type, and the stylized facts of the mid.

    argv: the options as a list, for tests. None reads them from the command line.
    """
    parser = argparse.ArgumentParser(description="Metrics of each type of agent in the mixed market.")
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--minutes", type=int, default=60)
    parser.add_argument("--every", type=int, default=10)
    parser.add_argument("--max-lag", type=int, default=60)
    parser.add_argument("--momentum", type=int, default=5)
    parser.add_argument("--reversion", type=int, default=5)
    parser.add_argument("--maker", type=int, default=1)
    parser.add_argument("--out", default="results")
    args = parser.parse_args(argv)

    seeds = list(range(1, args.seeds + 1))
    steps = steps_for(args.minutes)
    rows = measure_types(
        seeds, steps, args.every, args.max_lag,
        n_momentum=args.momentum, n_reversion=args.reversion, n_maker=args.maker,
    )
    types = average_types(rows)
    trading = average_types(rows, "trading")

    table = {
        "seeds": seeds,
        "minutes": args.minutes,
        "every": args.every,
        "max_lag": args.max_lag,
        "agents": {"momentum": args.momentum, "reversion": args.reversion, "maker": args.maker},
        "rows": rows,
        "average": {"types": types, "trading": trading, "mid": average(rows, "mid"), "profile": average_profile(rows)},
    }

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "mixed.json", "w") as f:
        json.dump(table, f, indent=2)

    for title, averages in [("equity", types), ("trading equity, without the start shares", trading)]:
        print(title)
        print("type | " + " | ".join(COLUMNS))
        for t, measures in averages.items():
            print(t + " | " + " | ".join(cell(measures[c]) for c in COLUMNS))
    print("average mid", table["average"]["mid"])


if __name__ == "__main__":
    main()
