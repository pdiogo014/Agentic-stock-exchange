"""The flow agent: large orders worked in many small pieces."""
import random

from src.agents.base import Action, Agent, Cancel, MarketView, Submit, draw_quantity
from src.exchange.order import Side
from src.market.news import News


class FlowAgent(Agent):
    """Takes what the liquidity agents offer, several times on the same side.

    Someone who wants to buy a lot does not send it all at once, since that would push
    the price against them. They buy a little, then a little more. So in real markets a
    buy is usually followed by another buy, and here too.

    It is quiet most of the time. After news it hurries: it acts more often, with larger
    orders, and usually on the side of the news.
    """

    ALERT = 0.015  # attention above this means there was news a moment ago

    def __init__(self, agent_id, news: News, p_act=0.0015, rush=70, p_follow=0.4, pieces_tail=2, max_pieces=1_000, scale=3.5, growth=4, max_quantity=30_000, tail=0.7, reach=1):
        """p_act: chance of acting at each step when there is no news.
        rush: how much attention raises that chance: p_act * (1 + rush * attention).
        p_follow: chance that a large order started after news goes the way of the news.
        The rest pick a side at random.
        pieces_tail, max_pieces: pieces in a large order: 1 or 2 for most, many for a few.
        scale, max_quantity, tail: the size of a piece (see draw_quantity).
        growth: how much attention raises the size: scale * (1 + growth * attention).
        reach: ticks past the best price that it accepts to pay.
        """
        super().__init__(agent_id)
        self.news = news
        self.p_act = p_act
        self.rush = rush
        self.p_follow = p_follow
        self.pieces_tail = pieces_tail
        self.max_pieces = max_pieces
        self.scale = scale
        self.growth = growth
        self.max_quantity = max_quantity
        self.tail = tail
        self.reach = reach
        self.side = None
        self.pieces = 0  # left in the large order it is working

    def _start(self, rng: random.Random):
        """Start a new large order: its side and its number of pieces."""
        self.side = rng.choice((Side.BUY, Side.SELL))
        if self.news.attention > self.ALERT and rng.random() < self.p_follow:
            self.side = Side.BUY if self.news.direction > 0 else Side.SELL
        self.pieces = draw_quantity(rng, self.max_pieces, self.pieces_tail)

    def act(self, view: MarketView, rng: random.Random) -> list[Action]:
        """Maybe send the next piece. What was left resting from the last one is cancelled."""
        attention = self.news.attention
        if rng.random() >= self.p_act * (1 + self.rush * attention):
            return []
        if self.pieces == 0:
            self._start(rng)
        self.pieces -= 1
        if self.side == Side.BUY:
            if view.best_ask is None:
                return []
            price = view.best_ask + self.reach
        else:
            if view.best_bid is None:
                return []
            price = max(1, view.best_bid - self.reach)
        actions = []
        for order_id in view.open_orders:
            actions.append(Cancel(order_id))
        scale = self.scale * (1 + self.growth * attention)
        actions.append(Submit(self.side, price, draw_quantity(rng, self.max_quantity, self.tail, scale)))
        return actions
