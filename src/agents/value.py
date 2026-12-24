"""The value agent: trades towards its estimate of the fundamental value."""
import random

from src.agents.base import Action, Agent, Cancel, MarketView, Submit, draw_quantity
from src.exchange.order import Side
from src.market.fundamental import Fundamental


class ValueAgent(Agent):
    """Sees the fundamental value with an error. Buys when the price is below its
    estimate and sells when it is above, so it pulls the price towards the fundamental.

    It has information the noise agents do not have. Keep that in mind when comparing
    who makes money.
    """

    tail = None  # for agents saved to disk before sizes could be uneven

    def __init__(self, agent_id, fundamental: Fundamental, p_act=0.2, obs_sigma=10, max_quantity=5, tail=None):
        """p_act: chance of acting at each step.
        obs_sigma: deviation of the error on the fundamental, in ticks.
        max_quantity: quantity is drawn from 1 to this.
        tail: None for sizes all as likely, a number for a few very large ones (see
        draw_quantity).
        """
        super().__init__(agent_id)
        self.p_act = p_act
        self.obs_sigma = obs_sigma
        self.max_quantity = max_quantity
        self.tail = tail
        self.fundamental = fundamental

    def _reference(self, view: MarketView) -> int:
        """The mid if both sides have orders, else the last price."""
        mid = view.mid()
        if mid is not None:
            return mid
        return view.last_price

    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Estimate the value, then buy or sell at that estimate.

        Old orders were made with old estimates, so all of them are cancelled first.
        If the estimate equals the price, it does nothing and keeps its orders.
        """
        if rng.random() >= self.p_act:
            return []
        error = round(rng.gauss(0, self.obs_sigma))
        estimate = self.fundamental.value + error
        estimate = max(1, estimate)
        ref = self._reference(view)
        if estimate > ref:
            side = Side.BUY
        elif estimate < ref:
            side = Side.SELL
        else:
            return []
        actions = []
        for order_id in view.open_orders:
            actions.append(Cancel(order_id))
        quantity = draw_quantity(rng, self.max_quantity, self.tail)
        actions.append(Submit(side, estimate, quantity))
        return actions