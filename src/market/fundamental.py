"""The fundamental value: the hidden true value of the asset."""
import math
import random


class Fundamental:
    """A random walk pulled back to its mean, in integer ticks.

    Each step: exact + kappa * (mean - exact) + a normal shock with deviation sigma,
    never below 1. exact keeps the decimals, so shocks smaller than a tick are not
    lost. value is exact rounded, in ticks. With kappa 0 there is no pull, like a
    real stock. It has its own random generator, so the same seed gives the same
    path whatever the agents do.

    Real markets have calm hours and agitated hours. regimes gives the walk the same
    habit: the size of the shocks is no longer always sigma, it rises and falls slowly
    around it (see _shock_size).
    """

    def __init__(self, mean, kappa, sigma, seed, start=None, regimes=()):
        """start: first value, the mean if None.
        regimes: pairs (size, steps), one for each speed at which the market changes
        mood. size is how strong the changes are and steps is about how long a mood
        lasts. Empty means shocks always of size sigma.
        """
        self.mean = mean
        self.kappa = kappa
        self.sigma = sigma
        self.rng = random.Random(seed)
        if start is None:
            self.exact = mean
        else:
            self.exact = start
        self.value = round(self.exact)
        self.regimes = regimes
        self.moods = []
        for size, _ in regimes:
            self.moods.append(self.rng.gauss(0, size))

    def _shock_size(self):
        """Move every mood one step and return the deviation of the next shock.

        A mood is a number around 0: above 0 the market is agitated, below 0 it is calm.
        Each step it keeps almost all of its value (keep is just under 1) and gets a
        small random push. The push is chosen so the mood always has deviation size.

        The moods are added and go through exp, so the result is never negative and a
        mood of 0.7 doubles the shocks while -0.7 halves them. exp makes the large
        shocks weigh more than the small ones, so size ** 2 is taken off for each mood:
        over a long run the mean squared shock is still sigma ** 2.
        """
        total = 0
        for i, (size, steps) in enumerate(self.regimes):
            keep = math.exp(-1 / steps)
            push = size * math.sqrt(1 - keep ** 2)
            self.moods[i] = keep * self.moods[i] + self.rng.gauss(0, push)
            total += self.moods[i] - size ** 2
        return self.sigma * math.exp(total)

    def step(self):
        """Move one step. Returns the new value."""
        pull = self.kappa * (self.mean - self.exact)
        shock = self.rng.gauss(0, self._shock_size())
        self.exact = self.exact + pull + shock
        self.exact = max(1, self.exact)
        self.value = round(self.exact)
        return self.value