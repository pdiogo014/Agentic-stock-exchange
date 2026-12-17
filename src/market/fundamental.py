"""The fundamental value: the hidden true value of the asset."""
import random


class Fundamental:
    """A random walk pulled back to its mean, in integer ticks.

    Each step: exact + kappa * (mean - exact) + a normal shock with deviation sigma,
    never below 1. exact keeps the decimals, so shocks smaller than a tick are not
    lost. value is exact rounded, in ticks. With kappa 0 there is no pull, like a
    real stock. It has its own random generator, so the same seed gives the same
    path whatever the agents do.
    """

    def __init__(self, mean, kappa, sigma, seed, start=None):
        """start: first value, the mean if None."""
        self.mean = mean
        self.kappa = kappa
        self.sigma = sigma
        self.rng = random.Random(seed)
        if start is None:
            self.exact = mean
        else:
            self.exact = start
        self.value = round(self.exact)

    def step(self):
        """Move one step. Returns the new value."""
        pull = self.kappa * (self.mean - self.exact)
        shock = self.rng.gauss(0, self.sigma)
        self.exact = self.exact + pull + shock
        self.exact = max(1, self.exact)
        self.value = round(self.exact)
        return self.value