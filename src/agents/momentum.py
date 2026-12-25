"""The momentum agent: buys after the price has risen, sells after it has fallen."""
import random

from src.agents.base import Action, Agent, MarketView, Submit
from src.exchange.order import Side


class MomentumAgent(Agent):
    """A trend follower. It bets that a move goes on, and by trading with the move
    it can make it bigger.

    It only sees past prices, which it keeps in self.history. max_position counts from
    zero, so it should start with no shares.
    """

    def __init__(self, agent_id, lookback=50, threshold=3, p_act=0.1, quantity=5, max_position=100):
        """lookback: steps between the two prices compared.
        threshold: ticks of move needed to act.
        p_act: chance of acting at each step, once the history is full.
        quantity: units per order.
        max_position: largest position, long or short.
        self.history starts empty.
        """
        super().__init__(agent_id)
        self.lookback = lookback
        self.threshold = threshold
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
        """Remember the price, then buy or sell at market if it moved more than threshold.

        The price is kept every step, even when the agent does not act. Signal = newest
        price minus the price lookback steps ago. Above threshold it buys, below
        -threshold it sells, only if the other side of the book has orders. The quantity
        is cut so the position stays within max_position, long or short. While the result of
        an earlier order is still on its way, it waits.
        """
        self.history.append(self._reference(view))
        if len(self.history) > self.lookback + 1:
            self.history.pop(0)
        if len(self.history) < self.lookback + 1:
            return []
        if view.pending:
            return []
        if rng.random() >= self.p_act:
            return []
        signal = self.history[-1] - self.history[0]
        if signal > self.threshold:
            if view.best_ask is None:
                return []
            side = Side.BUY
            room = self.max_position - view.position
        elif signal < -self.threshold:
            if view.best_bid is None:
                return []
            side = Side.SELL
            room = self.max_position + view.position
        else:
            return []
        quantity = min(self.quantity, room)
        if quantity <= 0:
            return []
        return [Submit(side, None, quantity)]