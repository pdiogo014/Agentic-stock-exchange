"""Step 3 of phase 2: the fundamental value, a random walk pulled back to its mean."""
import itertools
import random
import statistics

from src.market.fundamental import Fundamental


def path(f, steps):
    return [f.step() for _ in range(steps)]


# Start


def test_starts_at_the_mean():
    f = Fundamental(mean=1000, kappa=0.1, sigma=5, seed=1)
    assert f.value == 1000


def test_can_start_elsewhere():
    f = Fundamental(mean=1000, kappa=0.1, sigma=5, seed=1, start=1100)
    assert f.value == 1100


# One step


def test_step_returns_and_keeps_the_new_value():
    f = Fundamental(mean=1000, kappa=0.1, sigma=5, seed=1)
    new = f.step()
    assert f.value == new


def test_value_stays_an_integer():
    f = Fundamental(mean=1000, kappa=0.1, sigma=5, seed=1)
    assert all(isinstance(v, int) for v in path(f, 100))
    assert isinstance(f.value, int)


# Without shocks (sigma 0) the walk is exact


def test_pulled_down_to_the_mean():
    f = Fundamental(mean=1000, kappa=0.1, sigma=0, seed=1, start=1100)
    assert path(f, 4) == [1090, 1081, 1073, 1066]


def test_pulled_up_to_the_mean():
    f = Fundamental(mean=1000, kappa=0.1, sigma=0, seed=1, start=900)
    assert path(f, 4) == [910, 919, 927, 934]


def test_no_pull_and_no_shocks_never_moves():
    f = Fundamental(mean=1000, kappa=0, sigma=0, seed=1, start=1100)
    assert path(f, 10) == [1100] * 10


# Chance


def test_same_seed_same_path():
    a = Fundamental(mean=1000, kappa=0.05, sigma=5, seed=7)
    b = Fundamental(mean=1000, kappa=0.05, sigma=5, seed=7)
    assert path(a, 200) == path(b, 200)


def test_different_seed_different_path():
    a = Fundamental(mean=1000, kappa=0.05, sigma=5, seed=1)
    b = Fundamental(mean=1000, kappa=0.05, sigma=5, seed=2)
    assert path(a, 200) != path(b, 200)


def test_has_its_own_random_generator():
    a = Fundamental(mean=1000, kappa=0.05, sigma=5, seed=7)
    b = Fundamental(mean=1000, kappa=0.05, sigma=5, seed=7)
    other = random.Random(99)
    random.seed(123)
    values_a = []
    for _ in range(200):
        other.random()
        random.random()
        values_a.append(a.step())
    assert values_a == path(b, 200)


def test_never_below_one():
    f = Fundamental(mean=5, kappa=0.01, sigma=50, seed=3)
    assert min(path(f, 2000)) >= 1


# Over a long run


def test_shocks_have_size_sigma():
    f = Fundamental(mean=100_000, kappa=0, sigma=10, seed=4)
    values = [f.value, *path(f, 10_000)]
    changes = [b - a for a, b in itertools.pairwise(values)]
    assert 9 < statistics.stdev(changes) < 11


def test_stays_around_the_mean():
    f = Fundamental(mean=1000, kappa=0.05, sigma=5, seed=5)
    values = path(f, 20_000)
    assert abs(statistics.mean(values) - 1000) < 10
    assert 8 < statistics.stdev(values) < 30


# The exact value: shocks smaller than a tick are kept


def test_exact_starts_at_the_start():
    assert Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=1).exact == 10_000
    assert Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=1, start=9_000).exact == 9_000


def test_value_is_the_exact_value_rounded():
    f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=6)
    for _ in range(2000):
        f.step()
        assert f.value == round(f.exact)


def test_small_shocks_are_not_lost():
    f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=7)
    exact = [f.exact]
    for _ in range(10_000):
        f.step()
        exact.append(f.exact)
    changes = [b - a for a, b in itertools.pairwise(exact)]
    assert 0.38 < statistics.stdev(changes) < 0.42


def test_pull_uses_the_exact_value():
    f = Fundamental(mean=1000, kappa=0.5, sigma=0, seed=1, start=1001)
    f.step()
    assert f.exact == 1000.5
    f.step()
    assert f.exact == 1000.25


def test_exact_never_below_one():
    f = Fundamental(mean=5, kappa=0, sigma=50, seed=3)
    for _ in range(2000):
        f.step()
        assert f.exact >= 1
