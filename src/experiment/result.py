"""The result file: the same shape for the simulated market, the backtest and the paper
trading, so one page and one report can read all three.

source: "sim", "backtest" or "paper".
market: the name of the simulated market, or "BTCUSDT".
commit: the code that made it, with "+changes" if some of it was not committed.
config: everything needed to run it again.
unit: what one row is, "seed" or "day". Rows of different units are independent.
rows: one per strategy, condition, delay and unit, with the metrics of the trader. On the
real market the condition is "real" and the delay 0.
points: the rows of each strategy, condition and delay together, with the profit per hour
in dollars as interval() gives it, the mean of the other metrics, and the verdict.
differences: B less A, C less B and D less C, made inside each seed, so that what a seed
does to both sides cancels out. Below zero, the trader earns less because of it.
"""
import hashlib
import json
import subprocess
from pathlib import Path

from src.experiment.stats import interval, verdict

ROOT = Path(__file__).resolve().parents[2]
# (what each difference is the effect of, condition, condition it is compared with)
DIFFERENCES = (("being slow", "B", "A"), ("having rivals", "C", "B"), ("faster rivals", "D", "C"))


def commit():
    """The commit of the code that is running, with "+changes" if src, tools or
    experiments differ from it."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    changes = git("status", "--porcelain", "--", "src", "tools", "experiments")
    return git("rev-parse", "--short", "HEAD") + ("+changes" if changes else "")


def code_hash():
    """A number that changes with any change to src, committed or not."""
    digest = hashlib.sha256()
    for path in sorted((ROOT / "src").rglob("*.py")):
        digest.update(path.relative_to(ROOT).as_posix().encode() + path.read_bytes())
    return digest.hexdigest()[:16]


def per_hour(row):
    return row["trader"]["profit_usd"] / row["hours"]


def _mean(rows, key):
    values = [row["trader"][key] for row in rows if row["trader"].get(key) is not None]
    return sum(values) / len(values) if values else None


def summarise(rows):
    """points and differences of these rows."""
    groups = {}
    for row in rows:
        groups.setdefault((row["strategy"], row["condition"], row["delay_ms"]), {})[row["unit"]] = row
    points = []
    for (strategy, condition, delay), by_unit in groups.items():
        group = list(by_unit.values())
        profit = interval([per_hour(row) for row in group])
        traded = _mean(group, "traded_usd")
        points.append({
            "strategy": strategy, "condition": condition, "delay_ms": delay,
            "profit_per_hour": profit, "verdict": verdict(profit),
            "profit_bps_of_traded": _mean(group, "profit_usd") / traded * 10_000 if traded else None,
            **{key: _mean(group, key) for key in ("sharpe", "sortino", "max_drawdown", "win_rate", "trades")},
        })
    fast = {strategy: delay for strategy, condition, delay in groups if condition == "A"}
    differences = []
    for (strategy, condition, delay), here in groups.items():
        for name, one, other in DIFFERENCES:
            if condition != one:
                continue
            if delay == fast.get(strategy):
                other = "A"  # at the delay of the fastest, B is A
            base = groups.get((strategy, other, fast.get(strategy) if other == "A" else delay), {})
            both = [unit for unit in here if unit in base]
            if both:
                gap = interval([per_hour(here[u]) - per_hour(base[u]) for u in both])
                differences.append({"strategy": strategy, "delay_ms": delay, "effect_of": name, "profit_per_hour": gap})
    return {"points": points, "differences": differences}


def make_result(name, source, market, config, unit, rows, code):
    """The whole result file, as a dict."""
    return {"name": name, "source": source, "market": market, "commit": code, "config": config,
            "unit": unit, **summarise(rows), "rows": rows}


def write_json(path, data):
    """Write through a temporary file, so a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    tmp.replace(path)
