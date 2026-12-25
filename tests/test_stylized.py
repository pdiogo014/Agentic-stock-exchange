"""Step 8 of phase 2: measures of the stylized facts of a market."""
import math
import random

import pytest

from src.analysis.stylized import (
    abs_return_profile,
    acf_profile,
    autocorrelation,
    kurtosis,
    last_prices,
    mid_prices,
    returns,
    sample,
    spreads,
    summary,
)
from src.market.recorder import Snapshot
from src.market.scenario import default_market


def snap(best_bid=None, best_ask=None, last_price=None):
    return Snapshot(
        time_ms=0,
        last_price=last_price,
        best_bid=best_bid,
        best_ask=best_ask,
        fundamental=None,
        trades=[],
        liquidations=[],
        refused=0,
        cash={},
        positions={},
    )


# sample


def test_sample_takes_every_nth():
    assert sample(list(range(10)), 3) == [0, 3, 6, 9]


def test_sample_every_one_keeps_all():
    assert sample([5, 6, 7], 1) == [5, 6, 7]


# returns


def test_returns_are_log_changes():
    r = returns([100, 110, 99])
    assert len(r) == 2
    assert r[0] == pytest.approx(math.log(110 / 100))
    assert r[1] == pytest.approx(math.log(99 / 110))


def test_returns_of_a_flat_price_are_zero():
    assert returns([100, 100, 100, 100]) == [0.0, 0.0, 0.0]


def test_returns_up_and_down_cancel():
    r = returns([100, 120, 100])
    assert r[0] == pytest.approx(-r[1])


# kurtosis (excess: 0 for a normal distribution)


def test_kurtosis_of_two_values():
    assert kurtosis([1, -1, 1, -1]) == pytest.approx(-2)


def test_kurtosis_of_rare_big_moves():
    assert kurtosis([0, 0, 0, 0, 0, 0, 0, 0, 10, -10]) == pytest.approx(2)


def test_kurtosis_does_not_depend_on_scale_or_shift():
    xs = [0, 0, 0, 0, 0, 0, 0, 0, 10, -10]
    assert kurtosis([3 * x + 7 for x in xs]) == pytest.approx(2)


def test_kurtosis_of_a_normal_is_zero():
    rng = random.Random(1)
    xs = [rng.gauss(0, 1) for _ in range(200_000)]
    assert abs(kurtosis(xs)) < 0.1


def test_kurtosis_of_a_uniform_is_negative():
    rng = random.Random(2)
    xs = [rng.random() for _ in range(200_000)]
    assert kurtosis(xs) == pytest.approx(-1.2, abs=0.05)


def test_kurtosis_of_fat_tails_is_positive():
    rng = random.Random(3)
    xs = [rng.choice([-1, 1]) * rng.expovariate(1) for _ in range(100_000)]
    assert 2.4 < kurtosis(xs) < 3.6


def test_kurtosis_of_a_constant_is_an_error():
    with pytest.raises(ValueError):
        kurtosis([5, 5, 5, 5])


# autocorrelation


def test_autocorrelation_at_lag_zero_is_one():
    assert autocorrelation([1, 4, 2, 8, 5], 0) == pytest.approx(1)


def test_autocorrelation_of_an_alternating_series():
    xs = [1, -1] * 5
    assert autocorrelation(xs, 1) == pytest.approx(-0.9)
    assert autocorrelation(xs, 2) == pytest.approx(0.8)


def test_autocorrelation_of_noise_is_about_zero():
    rng = random.Random(4)
    xs = [rng.gauss(0, 1) for _ in range(50_000)]
    assert abs(autocorrelation(xs, 1)) < 0.02


def test_autocorrelation_finds_memory():
    rng = random.Random(5)
    xs = [0.0]
    for _ in range(50_000):
        xs.append(0.8 * xs[-1] + rng.gauss(0, 1))
    assert autocorrelation(xs, 1) == pytest.approx(0.8, abs=0.02)


def test_autocorrelation_of_a_constant_is_an_error():
    with pytest.raises(ValueError):
        autocorrelation([5, 5, 5, 5], 1)


# acf_profile and abs_return_profile (step 8b)


def test_acf_profile_is_one_value_per_lag():
    xs = [1, -1] * 5
    assert acf_profile(xs, 3) == pytest.approx([-0.9, 0.8, -0.7])


def test_acf_profile_starts_at_lag_one():
    rng = random.Random(6)
    xs = [rng.gauss(0, 1) for _ in range(500)]
    profile = acf_profile(xs, 10)
    assert len(profile) == 10
    assert profile[0] == pytest.approx(autocorrelation(xs, 1))
    assert profile[9] == pytest.approx(autocorrelation(xs, 10))


def test_acf_profile_of_long_memory_decays_slowly():
    rng = random.Random(7)
    xs = [0.0]
    for _ in range(50_000):
        xs.append(0.95 * xs[-1] + rng.gauss(0, 1))
    profile = acf_profile(xs, 20)
    assert profile[0] == pytest.approx(0.95, abs=0.02)
    assert profile[19] == pytest.approx(0.95**20, abs=0.05)


def test_abs_return_profile_of_made_up_snapshots():
    books = [(99, 101), (100, 104), (98, 101), (101, 104), (99, 100), (102, 106), (100, 101)]
    snaps = [snap(b, a, 100) for b, a in books]
    r = returns([(b + a) / 2 for b, a in books])
    expected = acf_profile([abs(x) for x in r], 2)
    assert abs_return_profile(snaps, every=1, price="mid", max_lag=2) == pytest.approx(expected)


def test_abs_return_profile_samples_first():
    prices = [100, 101, 103, 102, 104, 101, 105, 103, 108, 104, 106, 101, 107]
    snaps = [snap(p - 1, p + 1, p) for p in prices]
    r = returns(sample(prices, 2))
    expected = acf_profile([abs(x) for x in r], 2)
    assert abs_return_profile(snaps, every=2, price="last", max_lag=2) == pytest.approx(expected)


# spreads


def test_spreads_of_two_sided_books():
    snaps = [snap(99, 101), snap(100, 103), snap(98, 99)]
    assert spreads(snaps) == [2, 3, 1]


def test_spreads_skip_one_sided_books():
    snaps = [snap(99, 101), snap(None, 101), snap(99, None), snap(None, None)]
    assert spreads(snaps) == [2]


# prices


def test_last_prices_skip_steps_before_the_first_trade():
    snaps = [snap(99, 101, None), snap(99, 101, 100), snap(None, None, 102)]
    assert last_prices(snaps) == [100, 102]


def test_mid_prices_keep_the_half_tick():
    snaps = [snap(99, 101), snap(100, 103), snap(None, 101), snap(99, None)]
    assert mid_prices(snaps) == [100, 101.5]


# summary


@pytest.fixture(scope="module")
def market_summary():
    sim = default_market(seed=1)
    sim.run(5_000)
    return summary(sim.recorder.snapshots, every=10)


def test_summary_has_every_measure(market_summary):
    assert set(market_summary) == {
        "kurtosis",
        "acf_returns",
        "acf_abs_returns",
        "mean_spread",
        "two_sided",
    }
    assert all(isinstance(v, float) for v in market_summary.values())


def test_summary_spread_and_book(market_summary):
    assert market_summary["mean_spread"] > 0
    assert 0 < market_summary["two_sided"] <= 1


def test_summary_correlations_are_correlations(market_summary):
    assert -1 <= market_summary["acf_returns"] <= 1
    assert -1 <= market_summary["acf_abs_returns"] <= 1


def test_summary_on_made_up_snapshots():
    prices = [100, 101, 100, 102, 101, 103, 100, 104]
    snaps = [snap(p - 1, p + 1, p) for p in prices] + [snap(None, 101, 104)]
    s = summary(snaps, every=1)
    r = returns(prices + [104])
    assert s["kurtosis"] == pytest.approx(kurtosis(r))
    assert s["acf_returns"] == pytest.approx(autocorrelation(r, 1))
    assert s["acf_abs_returns"] == pytest.approx(autocorrelation([abs(x) for x in r], 1))
    assert s["mean_spread"] == pytest.approx(2.0)
    assert s["two_sided"] == pytest.approx(8 / 9)


def test_summary_with_the_mid():
    books = [(99, 101), (100, 103), (98, 101), (101, 104), (99, 100), (102, 105)]
    snaps = [snap(b, a, 100) for b, a in books] + [snap(None, 101, 100)]
    s = summary(snaps, every=1, price="mid")
    r = returns([(b + a) / 2 for b, a in books])
    assert s["kurtosis"] == pytest.approx(kurtosis(r))
    assert s["acf_returns"] == pytest.approx(autocorrelation(r, 1))
    assert s["mean_spread"] == pytest.approx(sum(a - b for b, a in books) / 6)


def test_summary_price_must_be_last_or_mid():
    snaps = [snap(99, 101, p) for p in [100, 101, 100, 102]]
    with pytest.raises(ValueError):
        summary(snaps, every=1, price="close")


def test_mid_removes_the_bid_ask_bounce():
    # the mid barely moves, and each trade is at the bid or at the ask
    rng = random.Random(1)
    snaps = []
    mid = 100_000
    for _ in range(2_000):
        mid += rng.choice((-1, 0, 1))
        snaps.append(snap(mid - 5, mid + 5, mid + rng.choice((-5, 5))))
    assert summary(snaps, every=1, price="last")["acf_returns"] < -0.4
    assert abs(summary(snaps, every=1, price="mid")["acf_returns"]) < 0.1


def test_summary_skips_steps_before_the_first_trade():
    snaps = [snap(99, 101, None), snap(99, 101, None)]
    prices = [100, 102, 101, 103, 100, 104]
    snaps += [snap(p - 1, p + 1, p) for p in prices]
    s = summary(snaps, every=1)
    assert s["kurtosis"] == pytest.approx(kurtosis(returns(prices)))
