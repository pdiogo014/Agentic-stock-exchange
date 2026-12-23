"""Step 1 of phase 3: the momentum agent.

Rules:
- Every step, before anything else, it appends the reference price (the mid, or the
  last price if a side of the book is empty) to self.history, and keeps only the last
  lookback + 1 prices.
- Until the history is full it does nothing.
- Then, with chance p_act, it acts. Signal = newest price minus oldest price in the
  history (the price lookback steps ago).
- Signal above +threshold: market buy. Below -threshold: market sell. Otherwise nothing.
- A market order goes out only if the other side of the book has orders.
- Its position never goes past max_position, long or short: the quantity is cut to fit,
  and nothing is sent if there is no room.
"""
import random

from src.agents.base import Agent, MarketView, Submit
from src.agents.momentum import MomentumAgent
from src.exchange.order import Side
from src.market.scenario import CASH, CROWD_CASH, default_market


def view(mid=1000, **changes):
    """A book one tick either side of mid, so the mid is exactly mid."""
    fields = {
        "time_ms": 0,
        "best_bid": mid - 1,
        "best_ask": mid + 1,
        "last_price": mid,
        "cash": 1_000_000,
        "position": 0,
        "open_orders": (),
    }
    fields.update(changes)
    return MarketView(**fields)


def feed(agent, mids, rng=None, **changes):
    """Call act once per mid, in order. Returns the actions of the last call."""
    rng = rng or random.Random(1)
    actions = []
    for m in mids:
        actions = agent.act(view(m, **changes), rng)
    return actions


def agent(**params):
    """A momentum agent that always acts, with a short lookback, unless told otherwise."""
    defaults = {"lookback": 3, "threshold": 2, "p_act": 1, "quantity": 5, "max_position": 100}
    defaults.update(params)
    return MomentumAgent("m", **defaults)


# Setup


def test_is_an_agent():
    a = MomentumAgent("mom1")
    assert isinstance(a, Agent)
    assert a.agent_id == "mom1"


def test_keeps_its_parameters():
    a = MomentumAgent("m", lookback=20, threshold=4, p_act=0.3, quantity=7, max_position=50)
    assert a.lookback == 20
    assert a.threshold == 4
    assert a.p_act == 0.3
    assert a.quantity == 7
    assert a.max_position == 50


def test_defaults():
    a = MomentumAgent("m")
    assert a.lookback == 50
    assert a.threshold == 3
    assert a.p_act == 0.1
    assert a.quantity == 5
    assert a.max_position == 100


def test_starts_with_no_history():
    assert MomentumAgent("m").history == []


# The history


def test_history_keeps_lookback_plus_one_prices():
    a = agent(lookback=3)
    feed(a, [100, 101, 102, 103, 104, 105, 106])
    assert a.history == [103, 104, 105, 106]


def test_history_grows_even_when_not_acting():
    a = agent(lookback=3, p_act=0)
    feed(a, [100, 101, 102])
    assert a.history == [100, 101, 102]


def test_history_uses_last_price_when_a_side_is_empty():
    a = agent()
    a.act(view(1000, best_ask=None, last_price=1010), random.Random(1))
    assert a.history == [1010]


# When it acts


def test_does_nothing_until_the_history_is_full():
    a = agent(lookback=3)
    rng = random.Random(1)
    for m in [100, 110, 120]:
        assert a.act(view(m), rng) == []
    assert a.act(view(130), rng) != []


def test_buys_at_market_on_a_rise():
    a = agent(lookback=3, threshold=2, quantity=5)
    assert feed(a, [100, 101, 103, 104]) == [Submit(Side.BUY, None, 5)]


def test_sells_at_market_on_a_fall():
    a = agent(lookback=3, threshold=2, quantity=5)
    assert feed(a, [104, 103, 101, 100]) == [Submit(Side.SELL, None, 5)]


def test_nothing_when_the_move_equals_the_threshold():
    a = agent(lookback=3, threshold=2)
    assert feed(a, [100, 101, 101, 102]) == []
    assert feed(agent(lookback=3, threshold=2), [102, 101, 101, 100]) == []


def test_compares_with_the_price_lookback_steps_ago():
    # 99 - 100 = -1: inside the threshold, whatever happened in between
    a = agent(lookback=3, threshold=2)
    assert feed(a, [100, 200, 90, 99]) == []


def test_never_acts_with_p_act_zero():
    a = agent(p_act=0)
    assert feed(a, list(range(100, 200))) == []
    assert a.history == [196, 197, 198, 199]


def test_acts_about_p_act_of_the_time():
    a = agent(lookback=3, threshold=2, p_act=0.3)
    rng = random.Random(1)
    acted = 0
    for m in range(1000, 3000):
        if a.act(view(m), rng):
            acted += 1
    assert 0.27 < acted / 2000 < 0.33


# Limits


def test_buy_is_cut_to_the_position_limit():
    a = agent(quantity=5, max_position=100)
    assert feed(a, [100, 101, 103, 104], position=98) == [Submit(Side.BUY, None, 2)]


def test_no_buy_at_the_position_limit():
    a = agent(quantity=5, max_position=100)
    assert feed(a, [100, 101, 103, 104], position=100) == []


def test_sell_is_cut_to_the_position_limit():
    a = agent(quantity=5, max_position=100)
    assert feed(a, [104, 103, 101, 100], position=-98) == [Submit(Side.SELL, None, 2)]


def test_no_sell_at_the_position_limit():
    a = agent(quantity=5, max_position=100)
    assert feed(a, [104, 103, 101, 100], position=-100) == []


def test_no_market_buy_without_asks():
    a = agent(lookback=3, threshold=2)
    rng = random.Random(1)
    feed(a, [100, 101, 103], rng)
    assert a.act(view(103, best_ask=None, last_price=110), rng) == []


def test_no_market_sell_without_bids():
    a = agent(lookback=3, threshold=2)
    rng = random.Random(1)
    feed(a, [110, 109, 107], rng)
    assert a.act(view(107, best_bid=None, last_price=100), rng) == []


# Same seed, same actions


def test_same_seed_same_actions():
    prices = [1000 + (i % 7) * 3 - (i % 5) * 2 for i in range(500)]
    out = []
    for _ in range(2):
        a = agent(lookback=4, threshold=1, p_act=0.5)
        rng = random.Random(9)
        out.append([a.act(view(m), rng) for m in prices])
    assert out[0] == out[1]


# In the market


def test_momentum_agents_trade_in_the_default_market():
    sim = default_market(seed=1)
    for i in range(5):
        sim.add_agent(MomentumAgent(f"mom{i}", lookback=20, threshold=2, p_act=0.2), cash=CASH)
    sim.run(3000)
    accounts = sim.exchange.accounts.by_agent
    moved = [accounts[f"mom{i}"].position != 0 for i in range(5)]
    assert any(moved)
    for i in range(5):
        assert abs(accounts[f"mom{i}"].position) <= 100
    total = sum(acc.cash for acc in accounts.values()) + sim.exchange.fees
    assert total == 25 * CROWD_CASH + 5 * CASH
