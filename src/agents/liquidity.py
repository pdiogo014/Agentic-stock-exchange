"""The liquidity agent: keeps limit orders in the book for the others to trade with."""
import math
import random

from src.agents.base import Action, Agent, Cancel, MarketView, Submit, draw_quantity
from src.exchange.order import Side
from src.market.fundamental import Fundamental


class LiquidityAgent(Agent):
    """Rests orders at the best price or behind it, and moves them when the value moves.

    It stands for the many firms that quote in a real book. They follow the news closely:
    if one has a buy at 100 and the value falls to 98, whoever sells to it at 100 wins 2,
    so it cancels that buy and places another at 98 or lower. That is why real prices
    move at once after news, often with little traded.
    """

    def __init__(self, agent_id, fundamental: Fundamental, p_act=0.25, p_look=0.7, obs_sigma=1, scale=500, max_quantity=20_000, tail=1.3, depth_tail=0.8, max_depth=300, max_open=10):
        """p_act: chance of placing a new order at each step.
        p_look: chance of checking the value at each step.
        obs_sigma: deviation of the error on the value, in ticks.
        scale, max_quantity, tail: the order sizes (see draw_quantity).
        depth_tail, max_depth: how far behind the best price orders go (see _depth).
        max_open: with this many resting orders, one of them is cancelled first.
        """
        super().__init__(agent_id)
        self.fundamental = fundamental
        self.p_act = p_act
        self.p_look = p_look
        self.obs_sigma = obs_sigma
        self.scale = scale
        self.max_quantity = max_quantity
        self.tail = tail
        self.depth_tail = depth_tail
        self.max_depth = max_depth
        self.max_open = max_open
        self.quotes = {}  # order id -> (side, price) of its resting orders
        self.sent = None  # (side, price) of the order sent last, until its id is known

    def _learn_id(self, view: MarketView):
        """Match the order sent last with its id. The view gives ids but no prices, and a
        new id is always the largest. An order that traded at once never shows up."""
        if self.sent is not None and view.open_orders:
            newest = view.open_orders[-1]
            if newest not in self.quotes:
                self.quotes[newest] = self.sent
        self.sent = None

    def _depth(self, rng: random.Random) -> int:
        """Ticks behind the best price: 0 for almost half of the orders, a few far away."""
        return min(self.max_depth, int(rng.paretovariate(self.depth_tail)) - 1)

    def _send(self, side: Side, price: int, rng: random.Random) -> Submit:
        """A limit order, remembered until its id is known."""
        price = max(1, price)
        self.sent = (side, price)
        return Submit(side, price, draw_quantity(rng, self.max_quantity, self.tail, self.scale))

    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Move the orders that the value has passed, or else maybe place a new one.

        At most one new order per step, so its id can be told apart in the next view.
        A new buy goes one tick under the best sell or lower, so an open spread closes.
        """
        self._learn_id(view)
        actions = []
        resting = list(view.open_orders)
        moved = None
        if rng.random() < self.p_look:
            estimate = self.fundamental.value + rng.gauss(0, self.obs_sigma)
            for order_id in view.open_orders:
                side, price = self.quotes[order_id]
                if (side == Side.BUY and price > estimate) or (side == Side.SELL and price < estimate):
                    actions.append(Cancel(order_id))
                    resting.remove(order_id)
                    moved = side

        if moved == Side.BUY:
            actions.append(self._send(Side.BUY, math.floor(estimate) - self._depth(rng), rng))
        elif moved == Side.SELL:
            actions.append(self._send(Side.SELL, math.ceil(estimate) + self._depth(rng), rng))
        elif rng.random() < self.p_act:
            if len(resting) >= self.max_open:
                dropped = rng.choice(resting)
                actions.append(Cancel(dropped))
                resting.remove(dropped)
            if rng.choice((Side.BUY, Side.SELL)) == Side.BUY:
                best = view.best_ask if view.best_ask is not None else view.last_price + 1
                actions.append(self._send(Side.BUY, best - 1 - self._depth(rng), rng))
            else:
                best = view.best_bid if view.best_bid is not None else view.last_price - 1
                actions.append(self._send(Side.SELL, best + 1 + self._depth(rng), rng))
        self.quotes = {order_id: self.quotes[order_id] for order_id in resting}
        return actions
