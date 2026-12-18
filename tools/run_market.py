"""Run the default market over many seeds and save the stylized facts.

Usage: uv run python tools/run_market.py [--seeds 10] [--minutes 60] [--every 10] [--save]
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.analysis.batch import average, average_profile, measure, steps_for
from src.market.scenario import default_market


def main(argv=None):
    """Run the seeds, write stylized.json in --out, print one line per seed and the averages.

    argv: the options as a list, for tests. None reads them from the command line.
    """
    parser = argparse.ArgumentParser(description="Stylized facts of the default market.")
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--minutes", type=int, default=60)
    parser.add_argument("--every", type=int, default=10)
    parser.add_argument("--out", default="results")
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--max-lag", type=int, default=60)
    args = parser.parse_args(argv)

    seeds = list(range(1, args.seeds + 1))
    steps = steps_for(args.minutes)
    rows = measure(seeds, steps, args.every, args.max_lag)

    table = {
        "seeds": seeds,
        "minutes": args.minutes,
        "every": args.every,
        "max_lag": args.max_lag,
        "rows": rows,
        "average": {"last": average(rows, "last"), "mid": average(rows, "mid"), "profile": average_profile(rows)},
    }

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "stylized.json", "w") as f:
        json.dump(table, f, indent=2)

    for row in rows:
        print(row["seed"], row["last"], row["mid"])
    print("average last", table["average"]["last"])
    print("average mid", table["average"]["mid"])

    if args.save:
        raw = out / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        for seed in seeds:
            sim = default_market(seed)
            sim.run(steps)
            assert sim.recorder is not None
            sim.recorder.save(raw / f"seed{seed}.json")


if __name__ == "__main__":
    main()