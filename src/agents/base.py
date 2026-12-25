"""What an agent sees, what it can do, and the class every agent extends."""
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass

from src.exchange.order import Side


@dataclass(frozen=True)
class Submit:
    """Send a new order. A price of None means a market order."""

    side: Side
    price: int | None
    quantity: int


@dataclass(frozen=True)
class Cancel:
    """Cancel one of the agent's own resting orders."""

    order_id: int


Action = Submit | Cancel


@dataclass(frozen=True)
class MarketView:
    """What one agent sees at one moment. Built by the simulation, read only.

    time_ms: the time now, in milliseconds. An agent with a delay sees older data.
    last_price: last trade price, or the initial price before the first trade.
    open_orders: ids of this agent's resting orders, oldest first.
    pending: actions this agent sent and whose result it has not seen yet, oldest first.
    Always empty for an agent with no delay.
    """

    time_ms: int
    best_bid: int | None
    best_ask: int | None
    last_price: int
    cash: int
    position: int
    open_orders: tuple[int, ...]
    pending: tuple[Action, ...] = ()

    def mid(self) -> int | None:
        """Midpoint of best bid and best ask. None if a side is empty.

        A half tick goes to the even price (Python's round), so 99.5 gives 100 and
        100.5 gives 100. Over many quotes the rounding has no bias up or down.
        """
        if self.best_bid is None or self.best_ask is None:
            return None
        return round((self.best_bid + self.best_ask)/2)

    def spread(self) -> int | None:
        """Best ask minus best bid. None if a side is empty."""
        if self.best_bid is None or self.best_ask is None:
            return None
        return self.best_ask - self.best_bid


def draw_quantity(rng: random.Random, max_quantity: int, tail: float | None = None, scale: float = 1) -> int:
    """A random order size from 1 to max_quantity.

    Without tail every size is as likely as any other. With tail, sizes follow a Pareto
    distribution: most orders are 1 or 2 units and a few are very large, as in real
    markets. The chance of an order of at least q units is about 1 / q ** tail, so the
    smaller the tail, the more large orders. scale multiplies them all: with scale 100
    the smallest order is 100 units. It counts only with a tail.
    """
    if tail is None:
        return rng.randint(1, max_quantity)
    return min(int(scale * rng.paretovariate(tail)), max_quantity)


class Agent(ABC):
    """Base class for every agent. Subclasses write act()."""

    def __init__(self, agent_id: str) -> None:
        """Keep the id, the same one used for the agent's account."""
        self.agent_id = agent_id

    @abstractmethod
    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Decide what to do now. Returns the actions, or an empty list to do nothing.

        rng is this agent's own random generator. Agents use it and nothing else
        for chance, so the same seed gives the same run.
        """
