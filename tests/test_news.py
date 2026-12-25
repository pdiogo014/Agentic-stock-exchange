"""News: the value stands still, then moves with each piece of news, and news makes more news likely."""
import itertools
import math
import statistics

import pytest

from src.market.news import News

STEPS = 200_000


def make(**changes):
    settings = {"mean": 100_000, "sigma": 4, "seed": 1}
    settings.update(changes)
    return News(**settings)


def moves(f, steps=STEPS):
    """The change of the exact value in each step."""
    exact = [f.exact]
    for _ in range(steps):
        f.step()
        exact.append(f.exact)
    return [b - a for a, b in itertools.pairwise(exact)]


@pytest.fixture(scope="module")
def run():
    return moves(make())


def test_starts_at_the_mean_with_no_news():
    f = make()
    assert f.value == 100_000
    assert f.attention == 0
    assert f.direction == 0


def test_same_seed_same_path():
    assert moves(make(seed=5), 5_000) == moves(make(seed=5), 5_000)


def test_step_returns_the_value_in_whole_ticks():
    f = make()
    for _ in range(500):
        value = f.step()
        assert isinstance(value, int)
        assert value == f.value == round(f.exact)


def test_the_value_stands_still_in_most_steps(run):
    share = sum(m != 0 for m in run) / len(run)
    assert 0.04 < share < 0.06  # rate is 0.05, echoes included


def test_the_average_move_is_sigma(run):
    assert math.sqrt(statistics.fmean(m * m for m in run)) == pytest.approx(4, rel=0.1)


def bursts(changes):
    """Variance over mean of the news per minute: 1 if each step does not care about the others."""
    news = [m != 0 for m in changes]
    counts = [sum(news[i:i + 600]) for i in range(0, len(news), 600)]
    return statistics.pvariance(counts) / statistics.fmean(counts)


def test_news_brings_more_news(run):
    assert bursts(run) > 3


def test_without_echoes_news_does_not_bring_news():
    assert bursts(moves(make(quick=(0, 60), slow=(0, 3_000)))) == pytest.approx(1, abs=0.3)


def test_news_goes_the_same_way_a_little_more_than_half_of_the_time(run):
    signs = [m > 0 for m in run if m != 0]
    same = [a == b for a, b in itertools.pairwise(signs)]
    assert statistics.fmean(same) == pytest.approx(0.55, abs=0.02)


def test_same_1_always_goes_the_same_way():
    assert len({m > 0 for m in moves(make(same=1), 2_000) if m != 0}) == 1


def test_direction_is_the_side_of_the_last_news():
    f = make()
    last = f.exact
    for _ in range(2_000):
        f.step()
        if f.exact != last:
            assert f.direction == (1 if f.exact > last else -1)
        last = f.exact


def test_attention_grows_with_the_size_of_the_news():
    small, large = make(), make()
    small.rng.expovariate = lambda rate: 1
    large.rng.expovariate = lambda rate: 3
    small._news(mood=1)
    large._news(mood=1)
    assert large.attention == pytest.approx(9 * small.attention)


def test_attention_is_gone_after_two_seconds():
    f = make(rate=0)
    f.attention = 1
    for _ in range(20):
        f.step()
    assert 0 < f.attention < 0.01


def test_agitated_periods_have_more_and_larger_news():
    calm, agitated = make(quick=(0, 60), slow=(0, 3_000)), make(quick=(0, 60), slow=(0, 3_000))
    calm._shock_size = lambda: 2  # half of sigma
    agitated._shock_size = lambda: 8  # twice sigma
    a = [abs(m) for m in moves(calm, 50_000) if m != 0]
    b = [abs(m) for m in moves(agitated, 50_000) if m != 0]
    assert len(b) == pytest.approx(4 * len(a), rel=0.15)
    assert statistics.fmean(b) == pytest.approx(2 * statistics.fmean(a), rel=0.15)


def test_the_value_never_goes_below_one():
    f = make(mean=5, sigma=20)
    for _ in range(5_000):
        assert f.step() >= 1


def test_echoes_that_never_stop_are_refused():
    with pytest.raises(ValueError):
        make(quick=(0.6, 60), slow=(0.4, 3_000))
