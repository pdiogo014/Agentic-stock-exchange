"""Run the default market over many seeds and gather the stylized facts of each run."""
from src.analysis.stylized import summary
from src.market.scenario import default_market


def steps_for(minutes):
    """Steps in this many minutes of market, at 100 ms a step."""
    return minutes * 600


def measure(seeds, steps, every=10):
    """One run of the default market per seed. Returns one row per seed:
    {"seed": seed, "last": summary with the last price, "mid": summary with the mid}.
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