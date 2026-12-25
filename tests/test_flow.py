"""The flow agent: large orders in many small pieces of the same side, in a hurry after news."""
import itertools
import random
import statistics

from src.agents.base import Agent, Cancel, MarketView, Submit
from src.agents.flow import FlowAgent
from src.exchange.order import Side
from src.market.news import News


def news(attention=0, direction=0):
    n = News(mean=1000, sigma=1, seed=1)
    n.attention = attention
    n.direction = direction
    return n


def view(**changes):
    fields = {
        "time_ms": 0, "best_bid": 998, "best_ask": 1002, "last_price": 1010,
        "cash": 1_000_000, "position": 100, "open_orders": (),
    }
    fields.update(changes)
    return MarketView(**fields)


def orders(agent, v=None, draws=5_000):
    rng = random.Random(1)
    out = []
    for _ in range(draws):
        out += [a for a in agent.act(v or view(), rng) if isinstance(a, Submit)]
    return out


def test_is_an_agent():
    assert isinstance(FlowAgent("f", news()), Agent)


def test_pays_up_to_reach_past_the_best_price():
    for o in orders(FlowAgent("f", news(), p_act=1, reach=1), draws=200):
        assert o.price == (1003 if o.side == Side.BUY else 997)


def test_a_buy_is_usually_followed_by_a_buy():
    sides = [o.side for o in orders(FlowAgent("f", news(), p_act=1))]
    same = [a == b for a, b in itertools.pairwise(sides)]
    assert statistics.fmean(same) > 0.6
    assert 0.3 < sides.count(Side.BUY) / len(sides) < 0.7


def test_all_pieces_of_a_large_order_have_the_same_side():
    agent = FlowAgent("f", news(), p_act=1)
    agent.side = Side.SELL
    agent.pieces = 50
    assert {o.side for o in orders(agent, draws=50)} == {Side.SELL}
    assert agent.pieces == 0


def test_one_piece_each_time():
    sent = orders(FlowAgent("f", news(), p_act=1), draws=100)
    assert len(sent) == 100


def test_p_act_is_how_often_it_acts_without_news():
    assert 30 < len(orders(FlowAgent("f", news(), p_act=0.01))) < 70


def test_it_acts_more_after_news():
    quiet = len(orders(FlowAgent("f", news(), p_act=0.01, rush=20)))
    busy = len(orders(FlowAgent("f", news(attention=1), p_act=0.01, rush=20)))
    assert busy > 10 * quiet


def test_orders_are_larger_after_news():
    quiet = orders(FlowAgent("f", news(), p_act=1, scale=100, growth=4))
    busy = orders(FlowAgent("f", news(attention=1), p_act=1, scale=100, growth=4))
    assert min(o.quantity for o in quiet) == 100
    assert min(o.quantity for o in busy) == 500


def test_after_news_most_orders_go_the_way_of_the_news():
    for direction, side in ((1, Side.BUY), (-1, Side.SELL)):
        agent = FlowAgent("f", news(attention=1, direction=direction), p_act=1, p_follow=0.4, max_pieces=1)
        sides = [o.side for o in orders(agent)]
        assert 0.65 < sides.count(side) / len(sides) < 0.75  # 0.4, and half of the other 0.6


def test_old_news_is_not_followed():
    agent = FlowAgent("f", news(attention=0.001, direction=1), p_act=1, p_follow=1, max_pieces=1)
    sides = [o.side for o in orders(agent)]
    assert 0.45 < sides.count(Side.BUY) / len(sides) < 0.55


def test_what_is_left_of_the_last_piece_is_cancelled():
    actions = FlowAgent("f", news(), p_act=1).act(view(open_orders=(3, 9)), random.Random(1))
    assert actions[:2] == [Cancel(3), Cancel(9)]
    assert isinstance(actions[2], Submit)


def test_nothing_to_take_sends_nothing():
    assert orders(FlowAgent("f", news(), p_act=1), view(best_bid=None, best_ask=None), 100) == []


def test_a_sell_never_goes_below_one():
    assert min(o.price for o in orders(FlowAgent("f", news(), p_act=1, reach=5), view(best_bid=2, best_ask=3), 100)) == 1
