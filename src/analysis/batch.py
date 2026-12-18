"""Run the default market over many seeds and gather the stylized facts of each run."""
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