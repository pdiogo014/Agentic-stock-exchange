"""A long run: the price must stay with the fundamental for hours, not only minutes.

A mid that always rounded down made the noise agents sell a little more than they
bought. The value agents held the price up until their cash ran out, after about
half an hour, and then the price fell towards zero. Runs of 10,000 steps were too
short to show it.
"""
from src.market.scenario import default_market


def test_price_follows_the_fundamental_for_two_hours():
    sim = default_market(1)
    sim.run(2 * 36_000)
    assert sim.recorder is not None
    snaps = sim.recorder.snapshots
    gaps = [abs(s.last_price - s.fundamental) for s in snaps if s.last_price is not None]
    assert sum(gaps) / len(gaps) < 100  # ticks, 10 basis points
