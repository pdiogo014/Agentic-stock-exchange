"""The mean reversion agent: sells when the price is far above its recent average,
buys when it is far below."""
import random

import numpy as np

from src.agents.base import Action, Agent, Cancel, MarketView, Submit
from src.exchange.order import Side


class MeanReversionAgent(Agent):
    """Bets that the price comes back to its recent average.

    It only sees past prices, unlike the value agent, which sees the fundamental. If
    the fundamental really moves, it trades against the move and loses. max_position
    counts from zero, so it should start with no shares.
    """

    def __init__(self, agent_id, window=300, entry=2.0, exit=0.5, p_act=0.1, quantity=5, max_position=100):
        """window: prices in the average.
        entry: z score that opens a position.
        exit: z score under which it closes its position.
        p_act, quantity, max_position: as in the momentum agent.
        self.history starts empty.
        """
        super().__init__(agent_id)
        self.window = window
        self.entry = entry
        self.exit = exit
        self.p_act = p_act
        self.quantity = quantity
        self.max_position = max_position
        self.history = []

    def _reference(self, view: MarketView) -> int:
        """The mid if both sides have orders, else the last price."""
        mid = view.mid()
        if mid is not None:
            return mid
        return view.last_price

    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Remember the price, then trade against a price far from its average.

        The price is kept every step, even when the agent does not act. z = (newest
        price - mean) / deviation of the history. Above entry it sells, below -entry it
        buys, and under exit it closes its position towards zero. Orders are limits one
        tick inside the spread, so it never crosses a spread wider than one tick. A new
        order cancels its open orders first. Nothing is sent if a side of the book is
        empty, the price has not moved (deviation 0), or the result of an earlier order is
        still on its way.
        """
        self.history.append(self._reference(view))
        if len(self.history) > self.window:
            self.history.pop(0)
        if len(self.history) < self.window:
            return []
        if view.pending:
            return []
        if rng.random() >= self.p_act:
            return []
        if view.best_bid is None or view.best_ask is None:
            return []
        history = np.array(self.history)
        deviation = history.std()
        if deviation == 0:
            return []
        z = (self.history[-1] - history.mean()) / deviation

        if z > self.entry:
            side = Side.SELL
            room = self.max_position + view.position
        elif z < -self.entry:
            side = Side.BUY
            room = self.max_position - view.position
        elif abs(z) < self.exit and view.position != 0:
            if view.position > 0:
                side = Side.SELL
            else:
                side = Side.BUY
            room = abs(view.position)
        else:
            return []

        quantity = min(self.quantity, room)
        if quantity <= 0:
            return []

        if side == Side.SELL:
            price = max(view.best_ask - 1, view.best_bid + 1)
        else:
            price = min(view.best_ask - 1, view.best_bid + 1)

        actions = []
        for order_id in view.open_orders:
            actions.append(Cancel(order_id))
        actions.append(Submit(side, price, quantity))
        return actions