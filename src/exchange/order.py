"""Orders sent to the exchange.

Prices and quantities are integers. A price is a number of ticks: with a tick of 0.05,
the price 100.00 is stored as 2000. Turning ticks into a decimal price is done by
whoever shows the data (the site), never by the engine.
"""
from dataclasses import dataclass
from enum import Enum


class Side(Enum):
    """Whether an order buys or sells."""
    BUY = "buy"
    SELL = "sell"


@dataclass
class Order:
    """A limit order, or a market order if price is None.

    order_id: unique number given by the exchange.
    agent_id: the agent that sent the order.
    side: BUY or SELL.
    price: limit price in ticks, greater than zero. None for a market order.
    quantity: units still open, greater than zero. Goes down as the order fills.
    """
    order_id: int
    agent_id: str
    side: Side
    price: int | None
    quantity: int

    def __post_init__(self) -> None:
        """Reject an order with a price or quantity that is not greater than zero."""
        if self.price is not None and self.price <= 0:
            raise ValueError(f"price must be > 0, got {self.price}")
        if self.quantity <= 0:
            raise ValueError(f"quantity must be > 0, got {self.quantity}")
