"""The market maker: quotes a buy and a sell around the price and earns the spread."""
import random

from src.agents.base import Action, Agent, Cancel, MarketView, Submit
from src.exchange.order import Side


class MarketMakerAgent(Agent):
    """Keeps a buy and a sell on the book at all times. It does not bet on direction."""

    def __init__(self, agent_id, half_spread=2, skew=0.05, quantity=10, max_position=200):
        """half_spread: ticks from the centre to each quote.
        skew: ticks the centre moves per unit held.
        quantity: units per quote.
        max_position: largest position, long or short.
        """
        super().__init__(agent_id)
        self.half_spread = half_spread
        self.skew = skew
        self.quantity = quantity
        self.max_position = max_position

    def _reference(self, view: MarketView) -> int:
        """The mid if both sides have orders, else the last price."""
        mid = view.mid()
        if mid is not None:
            return mid
        return view.last_price

    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Cancel the old quotes and post a new buy and sell around the skewed centre.

        With a delay it waits for the result of the last quotes before sending new ones.
        Otherwise it would pile up quotes it does not know about yet.
        """
        if view.pending:
            return []
        reference = self._reference(view)
        centre = reference - round(self.skew * view.position)

        actions = []
        for order_id in view.open_orders:
            actions.append(Cancel(order_id))

        buy_room = self.max_position - view.position
        buy_quantity = min(self.quantity, buy_room)
        if buy_quantity > 0:
            buy_price = max(1, centre - self.half_spread)
            actions.append(Submit(Side.BUY, buy_price, buy_quantity))

        sell_room = self.max_position + view.position
        sell_quantity = min(self.quantity, sell_room)
        if sell_quantity > 0:
            actions.append(Submit(Side.SELL, centre + self.half_spread, sell_quantity))

        return actions