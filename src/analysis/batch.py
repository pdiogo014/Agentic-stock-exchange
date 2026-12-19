"""Run the default market over many seeds and gather the stylized facts of each run."""
import statistics

from src.analysis.metrics import metrics_by_type
from src.analysis.stylized import abs_return_profile, summary
from src.market.scenario import default_market


def steps_for(minutes):
    """Steps in this many minutes of market, at 100 ms a step."""
    return minutes * 600


def measure(seeds, steps, every=10, max_lag=60):
    """One run of the default market per seed. Returns one row per seed:
    {"seed": seed, "last": summary with the last price, "mid": summary with the mid,
     "profile": abs_return_profile of the mid, lags 1 to max_lag}.
    """
    rows = []
    for seed in seeds:
        sim = default_market(seed)
        sim.run(steps)
        assert sim.recorder is not None
        snaps = sim.recorder.snapshots
        rows.append({
            "seed": seed,
            "last": summary(snaps, every, price="last"),
            "mid": summary(snaps, every, price="mid"),
            "profile": abs_return_profile(snaps, every, price="mid", max_lag=max_lag),
        })
    return rows


def average(rows, price):
    """The mean of each measure over the rows, for price "last" or "mid"."""
    result = {}
    names = rows[0][price]
    for name in names:
        values = []
        for row in rows:
            values.append(row[price][name])
        result[name] = sum(values) / len(values)
    return result

def average_profile(rows):
    """The mean of the profiles over the rows, lag by lag."""
    result = []
    n_lags = len(rows[0]["profile"])
    for i in range(n_lags):
        lags = []
        for row in rows:
            lags.append(row["profile"][i])
        result.append(sum(lags) / len(lags))
    return result


def measure_types(seeds, steps, every=10, max_lag=60, n_momentum=5, n_reversion=5, n_maker=1):
    """One run of the mixed market per seed. Returns one row per seed:
    {"seed": seed, "types": metrics_by_type, "trading": metrics_by_type with
     trading_equity, "mid": summary with the mid, "profile": abs_return_profile of the
     mid, lags 1 to max_lag}.
    """
    rows = []
    for seed in seeds:
        sim = default_market(seed, n_momentum=n_momentum, n_reversion=n_reversion, n_maker=n_maker)
        sim.run(steps)
        assert sim.recorder is not None
        snaps = sim.recorder.snapshots
        rows.append({
            "seed": seed,
            "types": metrics_by_type(snaps, every),
            "trading": metrics_by_type(snaps, every, trading=True),
            "mid": summary(snaps, every, price="mid"),
            "profile": abs_return_profile(snaps, every, price="mid", max_lag=max_lag),
        })
    return rows


def average_types(rows, key="types"):
    """For each type and measure, the mean and the population deviation over the seeds:
    {type: {measure: {"mean": m, "sd": s}}}. key picks "types" or "trading" in each row.
    Seeds where the measure is None are left out; if it is None in every seed, mean and
    sd are None.
    """
    result = {}
    for t in rows[0][key]:
        result[t] = {}
        for name in rows[0][key][t]:
            values = []
            for row in rows:
                value = row[key][t][name]
                if value is not None:
                    values.append(value)
            if values:
                result[t][name] = {"mean": sum(values) / len(values), "sd": statistics.pstdev(values)}
            else:
                result[t][name] = {"mean": None, "sd": None}
    return result
