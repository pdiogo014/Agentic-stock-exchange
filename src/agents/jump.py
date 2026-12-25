"""The jump agent: follows a sudden move of the price for a few seconds."""
import random

from src.agents.base import Action, Agent, MarketView, Submit
from src.exchange.order import Side


class JumpAgent(Agent):
    """After a large move in about a second, the price of BTC tends to go on a little for some
    seconds. This agent enters with the move and leaves a fixed time later.

    What is left of the move shrinks within a second, so a delay should hurt it more than
    any other agent. It should start with no units.
    """

    def __init__(self, agent_id, lookback=10, threshold_bps=1, hold=100, quantity=5):
        """lookback: steps between the two prices compared.
        threshold_bps: smallest move that counts as a jump, in basis points.
        hold: steps from sending the entry to sending the exit.
        quantity: units per entry.
        self.history holds the last lookback + 1 prices, and self.held the steps since the
        entry was sent.
        """
        super().__init__(agent_id)
        self.lookback = lookback
        self.threshold_bps = threshold_bps
        self.hold = hold
        self.quantity = quantity
        self.history = []
        self.held = 0

    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Remember the price, then leave if it is time, or enter if the price jumped.

        It holds one position at a time and ignores the jumps in between. While the result of
        an earlier order is still on its way, it waits. If a market order fills only in
        part, it keeps what it got, and it tries the rest of an exit again at the next step.
        """
        mid = view.mid()
        self.history.append(view.last_price if mid is None else mid)
        if len(self.history) > self.lookback + 1:
            self.history.pop(0)
        self.held += 1
        if view.pending:
            return []
        if view.position != 0:
            if self.held < self.hold:
                return []
            return self._market(view, Side.SELL if view.position > 0 else Side.BUY, abs(view.position))
        if len(self.history) < self.lookback + 1:
            return []
        old, new = self.history[0], self.history[-1]
        if abs(new - old) * 10_000 < self.threshold_bps * old:
            return []
        self.held = 0
        return self._market(view, Side.BUY if new > old else Side.SELL, self.quantity)

    def _market(self, view: MarketView, side: Side, quantity: int) -> list[Action]:
        """A market order, or nothing if the other side of the book is empty."""
        if (view.best_ask if side is Side.BUY else view.best_bid) is None:
            return []
        return [Submit(side, None, quantity)]
