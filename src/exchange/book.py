"""The order book: resting limit orders, by side and price."""
from collections import deque

from src.exchange.order import Order, Side
from src.exchange.trade import Trade


class OrderBook:
    """Resting orders for one asset.

    Each side is a dict from price to a deque of orders at that price, oldest first.
    A price level with no orders is removed from its dict.
    """
    def __init__(self) -> None:
        """Start with an empty book: no bids, no asks."""
        self.bids = {}
        self.asks = {}
        self.orders = {}    # order_id -> Order, only orders resting in the book

    def add(self, order: Order) -> list[Trade]:
        """Match an incoming order and rest what is left.

        Match the order against the other side, best price first, then oldest first.
        Whatever is left rests in the book, unless it is a market order: then it is
        dropped. Returns the trades, at the resting order's price.
        """
        if order.side == Side.BUY:
            levels = self.bids
            opposite = self.asks
        else:
            levels = self.asks
            opposite = self.bids
        trades = []
        while order.quantity > 0 and self._crosses(order):
            price = self._best_against(order)
            assert price is not None
            queue = opposite[price]
            resting = queue[0]
            quantity = min(order.quantity, resting.quantity)
            if order.side == Side.BUY:
                buyer = order
                seller = resting 
            else:
                buyer = resting
                seller = order
            trade = Trade(buyer.order_id, seller.order_id, buyer.agent_id,seller.agent_id, price, quantity)
            trades.append(trade)
            order.quantity -= quantity
            resting.quantity -= quantity
            if resting.quantity == 0:
                queue.popleft()
                del self.orders[resting.order_id]
                if not queue:
                    del opposite[price]
        if order.quantity > 0 and order.price is not None:
            if order.price not in levels:
                levels[order.price] = deque()
            levels[order.price].append(order)
            self.orders[order.order_id] = order
        return trades

    def _best_against(self, order: Order) -> int | None:
        """Best price on the other side: the best ask for a buy, the best bid for a sell.

        None if the other side is empty.
        """
        if order.side == Side.BUY:
            return self.best_ask()
        else: 
            return self.best_bid()

    def _crosses(self, order: Order) -> bool:
        """True if the best price on the other side is good enough for the order.

        A buy crosses if the best ask exists and is <= its price.
        A sell crosses if the best bid exists and is >= its price.
        """
        price = self._best_against(order)
        if price is None:
            return False
        if order.price is None:
            return True
        if order.side == Side.BUY:
            return price <= order.price
        else: 
            return price >= order.price
    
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

    def cancel(self, order_id: int) -> bool:
        """Remove a resting order from the book.

        Returns True if the order was found and removed, False if it is not in the book
        (unknown id, already filled or already cancelled).
        """
        if order_id not in self.orders: 
            return False
        order = self.orders[order_id]
        if order.side == Side.BUY:
            levels = self.bids
        else: 
            levels = self.asks
        queue = levels[order.price]
        queue.remove(order)
        if not queue:
            del levels[order.price]
        del self.orders[order_id]
        return True

    def cost_to_fill(self, side: Side, quantity: int) -> tuple[int, int]:
        """What a market order of this side and quantity would get from the book now.

        Walks the other side, best price first. Returns (units, cost): how many units
        would trade, up to quantity, and their total price. Changes nothing.
        """
        if side == Side.BUY:
            levels = self.asks
            prices = sorted(self.asks)
        else:
            levels = self.bids
            prices = sorted(self.bids, reverse=True)
        units = 0
        cost = 0
        for price in prices:
            for order in levels[price]:
                take = min(quantity - units, order.quantity)
                units += take
                cost += take * price
                if units == quantity:
                    return units, cost
        return units, cost