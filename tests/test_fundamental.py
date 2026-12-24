"""Step 3 of phase 2: the fundamental value, a random walk pulled back to its mean."""
import itertools
import math
import random
import statistics

from src.analysis.stylized import autocorrelation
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


# Calm and agitated periods

REGIMES = ((0.5, 200), (0.4, 5_000))


def shocks(f, steps):
    exact = [f.exact]
    for _ in range(steps):
        f.step()
        exact.append(f.exact)
    return [b - a for a, b in itertools.pairwise(exact)]


def test_without_regimes_the_shock_size_is_always_sigma():
    f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=1)
    assert f.moods == []
    assert [f._shock_size() for _ in range(100)] == [0.4] * 100


def test_one_mood_per_regime():
    f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=1, regimes=REGIMES)
    assert len(f.moods) == 2


def test_same_seed_same_path_with_regimes():
    a = Fundamental(mean=10_000, kappa=0, sigma=5, seed=7, regimes=REGIMES)
    b = Fundamental(mean=10_000, kappa=0, sigma=5, seed=7, regimes=REGIMES)
    assert path(a, 500) == path(b, 500)


def test_shock_size_is_never_negative_and_changes():
    f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=1, regimes=REGIMES)
    sizes = [f._shock_size() for _ in range(5_000)]
    assert min(sizes) > 0
    assert max(sizes) > 2 * min(sizes)


def test_shock_size_changes_slowly():
    f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=1, regimes=REGIMES)
    sizes = [f._shock_size() for _ in range(5_000)]
    ratios = [b / a for a, b in itertools.pairwise(sizes)]
    assert 0.7 < min(ratios) and max(ratios) < 1.4


def test_moods_have_their_size():
    f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=2, regimes=((0.5, 100),))
    moods = []
    for _ in range(100_000):
        f._shock_size()
        moods.append(f.moods[0])
    assert abs(statistics.mean(moods)) < 0.1
    assert 0.45 < statistics.stdev(moods) < 0.55


def test_mean_squared_shock_is_still_sigma_squared():
    f = Fundamental(mean=1_000_000, kappa=0, sigma=10, seed=3, regimes=((0.4, 50), (0.3, 200)))
    changes = shocks(f, 200_000)
    size = math.sqrt(statistics.mean(x * x for x in changes))
    assert 9.5 < size < 10.5


def test_regimes_make_large_moves_come_together():
    def clustering(regimes):
        f = Fundamental(mean=1_000_000, kappa=0, sigma=10, seed=4, regimes=regimes)
        return autocorrelation([abs(x) for x in shocks(f, 50_000)], 20)

    assert abs(clustering(())) < 0.03
    assert clustering(((0.6, 500),)) > 0.1
