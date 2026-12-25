"""The liquidity agent: rests orders behind the best price, and moves them when the value moves."""
import random
import statistics

from src.agents.base import Agent, Cancel, MarketView, Submit
from src.agents.liquidity import LiquidityAgent
from src.exchange.exchange import Exchange
from src.exchange.order import Side
from src.market.fundamental import Fundamental
from src.market.simulation import Simulation


def fixed(value):
    """A fundamental that never moves."""
    return Fundamental(mean=value, kappa=0, sigma=0, seed=1)


def view(**changes):
    fields = {
        "time_ms": 0, "best_bid": 998, "best_ask": 1002, "last_price": 1010,
        "cash": 1_000_000, "position": 100, "open_orders": (),
    }
    fields.update(changes)
    return MarketView(**fields)


def make(value=1000, **changes):
    settings = {"p_act": 1, "p_look": 0, "obs_sigma": 0}
    settings.update(changes)
    return LiquidityAgent("l", fixed(value), **settings)


def orders(agent, v, draws=2_000):
    """The orders of many separate first steps."""
    rng = random.Random(1)
    out = []
    for _ in range(draws):
        out += [a for a in agent.act(v, rng) if isinstance(a, Submit)]
    return out


def quoting(side, price, value, **changes):
    """An agent that looks at the value at every step and has order 7 resting."""
    agent = make(value, p_look=1, p_act=0, **changes)
    agent.quotes = {7: (side, price)}
    return agent


def test_is_an_agent():
    assert isinstance(make(), Agent)


# New orders


def test_buys_rest_under_the_best_sell_and_sells_over_the_best_buy():
    for o in orders(make(), view()):
        assert o.price <= 1001 if o.side == Side.BUY else o.price >= 999


def test_both_sides_are_as_likely():
    sent = orders(make(), view())
    assert 0.45 < sum(o.side == Side.BUY for o in sent) / len(sent) < 0.55


def test_many_orders_go_right_at_the_best_price_and_a_few_far_away():
    depth = [1001 - o.price for o in orders(make(max_depth=300), view()) if o.side == Side.BUY]
    assert 0.35 < depth.count(0) / len(depth) < 0.5
    assert max(depth) == 300
    assert statistics.median(depth) <= 2


def test_an_empty_side_uses_the_last_price():
    empty = view(best_bid=None, best_ask=None)
    for o in orders(make(max_depth=0), empty, 50):
        assert o.price == 1010


def test_sizes_go_from_scale_to_the_maximum():
    sizes = [o.quantity for o in orders(make(scale=500, max_quantity=20_000), view())]
    assert min(sizes) >= 500
    assert max(sizes) == 20_000


def test_the_price_is_never_below_one():
    assert all(o.price >= 1 for o in orders(make(), view(best_bid=1, best_ask=2)))


def test_p_act_zero_never_sends():
    assert orders(make(p_act=0), view()) == []


def test_with_max_open_orders_one_is_cancelled_first():
    agent = make(max_open=3)
    agent.quotes = {i: (Side.BUY, 990) for i in (4, 5, 6)}
    actions = agent.act(view(open_orders=(4, 5, 6)), random.Random(1))
    assert isinstance(actions[0], Cancel) and actions[0].order_id in (4, 5, 6)
    assert isinstance(actions[1], Submit)
    assert len(actions) == 2
    assert len(agent.quotes) == 2


# Learning the ids


def test_learns_the_id_of_the_order_it_sent():
    agent = make()
    sent = agent.act(view(), random.Random(1))[0]
    agent.act(view(open_orders=(12,)), random.Random(1))
    assert agent.quotes[12] == (sent.side, sent.price)


def test_an_order_that_traded_at_once_is_forgotten():
    agent = make(p_act=0)
    agent.quotes = {7: (Side.BUY, 990)}
    agent.sent = (Side.SELL, 999)
    agent.act(view(open_orders=(7,)), random.Random(1))
    assert agent.quotes == {7: (Side.BUY, 990)}
    assert agent.sent is None


def test_orders_that_are_gone_are_forgotten():
    agent = make(p_act=0)
    agent.quotes = {7: (Side.BUY, 990), 8: (Side.BUY, 991)}
    agent.act(view(open_orders=(8,)), random.Random(1))
    assert agent.quotes == {8: (Side.BUY, 991)}


# After the value moves


def test_a_buy_above_the_value_is_cancelled_and_placed_again_at_or_under_it():
    actions = quoting(Side.BUY, 1000, value=990).act(view(open_orders=(7,)), random.Random(1))
    assert actions[0] == Cancel(7)
    assert actions[1].side == Side.BUY
    assert actions[1].price <= 990


def test_a_sell_under_the_value_is_cancelled_and_placed_again_at_or_over_it():
    actions = quoting(Side.SELL, 1000, value=1010).act(view(open_orders=(7,)), random.Random(1))
    assert actions[0] == Cancel(7)
    assert actions[1].side == Side.SELL
    assert actions[1].price >= 1010


def test_orders_on_the_right_side_of_the_value_stay():
    assert quoting(Side.BUY, 1000, value=1000).act(view(open_orders=(7,)), random.Random(1)) == []
    assert quoting(Side.SELL, 1000, value=1000).act(view(open_orders=(7,)), random.Random(1)) == []


def test_p_look_zero_never_moves_an_order():
    agent = quoting(Side.BUY, 1000, value=900)
    agent.p_look = 0
    assert agent.act(view(open_orders=(7,)), random.Random(1)) == []


# In a simulation


def test_what_it_remembers_is_what_is_in_the_book():
    sim = Simulation(Exchange(), initial_price=1000, seed=1, fundamental=Fundamental(mean=1000, kappa=0, sigma=2, seed=1))
    agents = [LiquidityAgent(f"l{i}", sim.fundamental, scale=1, max_quantity=5) for i in range(5)]
    for agent in agents:
        sim.add_agent(agent, cash=10_000_000, position=10_000)
    checked = 0
    for _ in range(1_000):
        sim.step()
        real = {}
        for side in (sim.exchange.book.bids, sim.exchange.book.asks):
            for price, queue in side.items():
                for o in queue:
                    real[o.order_id] = (o.side, price)
        for agent in agents:
            for order_id, quote in agent.quotes.items():
                if order_id in real:
                    assert real[order_id] == quote
                    checked += 1
    assert checked > 1_000
