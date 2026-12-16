"""The fundamental value: the hidden true value of the asset."""
import random


class Fundamental:
    """A random walk pulled back to its mean, in integer ticks.

    Each step: value + kappa * (mean - value) + a normal shock with deviation sigma,
    rounded and never below 1. It has its own random generator, so the same seed
    gives the same path whatever the agents do.
    """

    def __init__(self, mean, kappa, sigma, seed, start=None):
        """start: first value, the mean if None."""
        self.mean = mean
        self.kappa = kappa
        self.sigma = sigma
        self.rng = random.Random(seed)
        if start is None:
            self.value = mean
        else:
            self.value = start

    def step(self):
        """Move one step. Returns the new value."""
        pull = self.kappa * (self.mean - self.value)
        shock = self.rng.gauss(0, self.sigma)
        new_value = round(self.value + pull + shock)
        new_value = max(1, new_value)
        self.value = new_value
        return self.value