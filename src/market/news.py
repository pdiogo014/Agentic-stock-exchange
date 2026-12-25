"""A fundamental value that moves with news instead of a little at every step."""
import math

from src.market.fundamental import Fundamental


class News(Fundamental):
    """The value stands still until news arrives, and news makes more news likely.

    In a real market the price does not move in most seconds, and then moves several
    times in a few. Here each step has a small chance of news. When it comes, the value
    jumps, and for a while more news is likely: the echoes. Example with quick = (0.5, 60):
    each piece of news brings on average half a piece more, most of it in the next
    60 steps (6 seconds).

    attention says how much the market is looking: it jumps with each piece of news, much
    more for a large one, and is gone in under 2 seconds. The flow agents read it.
    direction is 1 after good news, -1 after bad news and 0 before the first.
    """

    def __init__(self, mean, sigma, seed, rate=0.05, quick=(0.5, 60), slow=(0.35, 3_000), same=0.5, focus=4, regimes=()):
        """sigma: the average move of one step, in ticks, news or not (as in Fundamental).
        rate: pieces of news per step on average, echoes included.
        quick, slow: the two echoes, as (news brought by each piece, steps they last).
        The two shares must add up to less than 1, or the news would never stop.
        same: chance that news goes the same way as the one before. At 0.5 the last news
        says nothing about the next, so the value has no trend to follow.
        focus: steps that attention lasts.
        regimes: as in Fundamental. Agitated periods have more news, and larger news.
        """
        if quick[0] + slow[0] >= 1:
            raise ValueError("each piece of news must bring less than one more")
        super().__init__(mean=mean, kappa=0, sigma=sigma, seed=seed, regimes=regimes)
        self.rate = rate
        self.quick = quick
        self.slow = slow
        self.same = same
        self.focus = focus
        self.quick_echo = 0
        self.slow_echo = 0
        self.attention = 0
        self.direction = 0

    def step(self):
        """Move one step, with news or without. Returns the new value.

        mood is around 1: 2 in agitated periods, 0.5 in calm ones. It multiplies the
        chance of news, and its square root multiplies the size, so the variance grows
        with mood squared, as in Fundamental.
        """
        mood = self._shock_size() / self.sigma
        first = self.rate * (1 - self.quick[0] - self.slow[0])  # news that is not an echo
        chance = min(0.9, first * mood + self.quick_echo + self.slow_echo)
        self.quick_echo *= math.exp(-1 / self.quick[1])
        self.slow_echo *= math.exp(-1 / self.slow[1])
        self.attention *= math.exp(-1 / self.focus)
        if self.rng.random() < chance:
            self._news(mood)
        return self.value

    def _news(self, mood):
        """One piece of news: move the value, raise the echoes and the attention.

        News comes once in 1 / rate steps, so each piece has to be 1 / sqrt(rate) times
        larger than sigma for the market to move as much as with a shock at every step.
        The size is exponential: many small ones and a few several times the usual.
        """
        self.quick_echo += self.quick[0] / self.quick[1]
        self.slow_echo += self.slow[0] / self.slow[1]
        usual = self.sigma / math.sqrt(self.rate) * math.sqrt(mood)
        size = self.rng.expovariate(math.sqrt(2) / usual)
        if self.direction == 0:
            self.direction = self.rng.choice((1, -1))
        elif self.rng.random() >= self.same:
            self.direction = -self.direction
        self.attention += (size / usual) ** 2
        self.exact = max(1, self.exact + self.direction * size)
        self.value = round(self.exact)
