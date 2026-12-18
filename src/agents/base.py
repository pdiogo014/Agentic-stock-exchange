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

    time_ms: simulated time of this view, in milliseconds.
    last_price: last trade price, or the initial price before the first trade.
    open_orders: ids of this agent's resting orders, oldest first.
    """

    time_ms: int
    best_bid: int | None
    best_ask: int | None
    last_price: int
    cash: int
    position: int
    open_orders: tuple[int, ...]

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


class Agent(ABC):
    """Base class for every agent. Subclasses write act()."""

    def __init__(self, agent_id: str) -> None:
        """Keep the id, the same one used for the agent's account."""
        self.agent_id = agent_id

    @abstractmethod
    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Decide what to do now. Returns the actions, or an empty list to do nothing.

        rng is the simulation's random generator. Agents use it and nothing else
        for chance, so the same seed gives the same run.
        """
