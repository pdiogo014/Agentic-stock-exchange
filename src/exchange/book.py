"""The order book: resting limit orders, by side and price."""
from collections import deque

from src.exchange.order import Order, Side


class OrderBook:
    """Resting orders for one asset.

    Each side is a dict from price to a deque of orders at that price, oldest first.
    A price level with no orders is removed from its dict.
    """
    def __init__(self) -> None:
        """Start with an empty book: no bids, no asks."""
        self.bids = {}
        self.asks = {}

    def add(self, order: Order) -> None:
        """Put the order at the back of the queue for its side and price.

        For now the order is assumed not to cross the book (no matching yet).
        """
        if order.side == Side.BUY:
            levels = self.bids
        else:
            levels = self.asks

        if order.price not in levels:
            levels[order.price] = deque()
        levels[order.price].append(order)
    
    def best_bid(self) -> int | None:
        """Highest buy price, or None if there are no bids."""
        if not self.bids:
            return None
        return max(self.bids)

    def best_ask(self) -> int | None:
        """Lowest sell price, or None if there are no asks."""
        if not self.asks:
            return None
        return min(self.asks)

    def volume_at(self, side: Side, price: int) -> int:
        """Total open quantity on one side at one price. 0 if the level is empty."""
        if side == Side.BUY:
            levels = self.bids
        else: 
            levels = self.asks
        if price not in levels:
            return 0 
        total = 0
        for order in levels[price]:
            total += order.quantity
        return total