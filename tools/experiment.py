"""Run an experiment and save its result.

Usage: uv run python tools/experiment.py experiments/NAME.toml [--workers 3] [--out results]

Writes results/NAME/result.json. Each finished run goes at once to results/NAME/runs.jsonl,
so the same command goes on from where it stopped. It refuses to go on if the experiment
or the code changed in between: move the folder away to start again.
"""
import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.experiment.config import load
from src.experiment.result import code_hash, commit, make_result, write_json
from src.experiment.run import run_point
from src.market.scenario import MARKET


def finished(path, header):
    """The rows already in runs.jsonl, whose first line says what made them. A last line cut
    short by a crash is dropped."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(header) + "\n")
        return []
    text = path.read_text()
    lines = text.split("\n")
    if lines.pop():
        path.write_text("".join(line + "\n" for line in lines))
    if not lines or json.loads(lines[0]) != header:
        raise SystemExit(f"{path} was made by another version of the experiment or of the code: move it away to start again")
    return [json.loads(line) for line in lines[1:]]


def show(result):
    """The points and the differences, in dollars per hour."""
    def cell(x):
        if x["low"] is None:
            return f"{x['mean']:9.2f}"
        return f"{x['mean']:9.2f}  ({x['low']:.2f} to {x['high']:.2f})"

    print(f"{result['name']} on {result['market']}, commit {result['commit']}. Dollars per hour, 95% interval.")
    for p in result["points"]:
        print(f"{p['strategy']:16} {p['condition']:5} {p['delay_ms']:>6} ms {cell(p['profit_per_hour']):36} {p['verdict']}")
    for d in result["differences"]:
        print(f"{d['strategy']:16} effect of {d['effect_of']:14} {d['delay_ms']:>6} ms {cell(d['profit_per_hour'])}")


def main(argv=None):
    """argv: the options as a list, for tests. None reads them from the command line."""
    parser = argparse.ArgumentParser(description="Run an experiment and save its result.")
    parser.add_argument("experiment")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--out", default="results")
    args = parser.parse_args(argv)

    experiment = load(args.experiment)
    if experiment.market != MARKET:
        parser.error(f"the experiment is for {experiment.market}, and this code has {MARKET}")
    code = commit()
    if code.endswith("+changes"):
        print("Warning: some code is not committed, so nobody can run exactly this again.")
    folder = Path(args.out) / experiment.name
    runs = folder / "runs.jsonl"
    rows = finished(runs, {"code": code_hash(), "config": experiment.as_dict()})
    done = {(r["strategy"], r["condition"], r["delay_ms"], r["unit"]) for r in rows}
    # seed by seed, so a run that is stopped has every point on the same seeds
    todo = [(p, seed) for seed in experiment.all_seeds() for p in experiment.points()
            if (p.strategy, p.condition, p.delay_ms, seed) not in done]
    print(f"{len(done)} runs done, {len(todo)} to go")
    began = time.monotonic()
    with ProcessPoolExecutor(args.workers) as pool, runs.open("a") as f:
        futures = [pool.submit(run_point, experiment, p, seed) for p, seed in todo]
        for i, future in enumerate(as_completed(futures), 1):
            row = future.result()
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            f.flush()
            if i % 10 == 0:
                left = (time.monotonic() - began) / i * (len(todo) - i)
                print(f"{i} of {len(todo)}, about {left / 60:.0f} minutes left", flush=True)

    order = {(p.strategy, p.condition, p.delay_ms): i for i, p in enumerate(experiment.points())}
    rows.sort(key=lambda r: (order[r["strategy"], r["condition"], r["delay_ms"]], r["unit"]))
    result = make_result(experiment.name, "sim", MARKET, experiment.as_dict(), "seed", rows, code)
    write_json(folder / "result.json", result)
    show(result)
    return result


if __name__ == "__main__":
    main()
