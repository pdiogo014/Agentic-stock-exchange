"""The noise agent: buys or sells at random, close to the current price."""
import random

from src.agents.base import Action, Agent, Cancel, MarketView, Submit, draw_quantity
from src.exchange.order import Side


class NoiseAgent(Agent):
    """Trades at random. It brings orders to the book and moves the price.

    It knows nothing about the fundamental value. One class, many instances with
    different ids.
    """

    tail = None  # for agents saved to disk before sizes could be uneven

    def __init__(self, agent_id, p_act=0.5, p_market=0.1, max_offset=5, max_quantity=5, max_open=5, tail=None) -> None:
        """p_act: chance of acting at each step.
        p_market: chance that an order is a market order, when the other side has orders.
        max_offset: a limit price is the reference plus or minus up to this many ticks.
        max_quantity: quantity is drawn from 1 to this.
        tail: None for sizes all as likely, a number for a few very large ones (see
        draw_quantity).
        max_open: with this many resting orders, the oldest is cancelled first.
        """
        super().__init__(agent_id)
        self.p_act = p_act
        self.p_market = p_market
        self.max_offset = max_offset
        self.max_quantity = max_quantity
        self.max_open = max_open
        self.tail = tail

    def _reference(self, view: MarketView) -> int:
        """The mid if both sides have orders, else the last price."""
        mid = view.mid()
        if mid is not None:
            return mid
        return view.last_price

    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Maybe cancel the oldest order, then send one random order.

        A market order only goes out if the other side of the book has orders, so on an
        empty book every order is a limit order.
        """
        if rng.random() >= self.p_act:
            return []
        actions = []
        if len(view.open_orders) >= self.max_open:
            actions.append(Cancel(view.open_orders[0]))
        side = rng.choice([Side.BUY, Side.SELL])
        quantity = draw_quantity(rng, self.max_quantity, self.tail)

        if side == Side.BUY:
            other = view.best_ask
        else:
            other = view.best_bid
        if other is not None and rng.random() < self.p_market:
            price = None
        else:
            ref = self._reference(view)
            price = ref + rng.randint(-self.max_offset, self.max_offset)
            price = max(1, price)
        actions.append(Submit(side, price, quantity))
        return actions
    