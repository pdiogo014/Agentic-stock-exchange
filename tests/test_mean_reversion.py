"""Step 2 of phase 3: the mean reversion agent.

Rules:
- Every step, before anything else, it appends the reference price (the mid, or the
  last price if a side of the book is empty) to self.history, keeping the last
  `window` prices.
- Until the history is full it does nothing.
- Then, with chance p_act, it acts. z = (newest price - mean) / deviation of the
  history (population deviation, statistics.pstdev). A deviation of 0 means do nothing.
- z above +entry: sell. z below -entry: buy.
- Otherwise, if |z| is below exit and it holds a position: close it towards zero,
  at most `quantity` units at a time.
- Otherwise (between exit and entry, or flat): nothing.
- It only trades when both sides of the book have orders. Orders are limit orders one
  tick inside the spread: a sell at max(best_ask - 1, best_bid + 1), a buy at
  min(best_bid + 1, best_ask - 1). So it never crosses the spread when it is wider
  than one tick.
- When it sends an order it first cancels all its open orders. When it sends nothing,
  it keeps them.
- Its position never goes past max_position, long or short.
"""
import random

from src.agents.base import Agent, Cancel, MarketView, Submit
from src.agents.mean_reversion import MeanReversionAgent
from src.exchange.order import Side
from src.market.scenario import CASH, CROWD_CASH, default_market

HIGH = [100, 101, 100, 99, 106]  # mean 101.2, deviation 2.48, z of 106 = +1.93
LOW = [102, 101, 102, 103, 96]  # mean 100.8, deviation 2.48, z of 96 = -1.93
CALM = [100, 102, 100, 102, 101]  # mean 101, z of 101 = 0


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
    """A mean reversion agent that always acts, with a short window, unless told otherwise."""
    defaults = {"window": 5, "entry": 1.5, "exit": 0.5, "p_act": 1, "quantity": 5, "max_position": 100}
    defaults.update(params)
    return MeanReversionAgent("r", **defaults)


# Setup


def test_is_an_agent():
    a = MeanReversionAgent("rev1")
    assert isinstance(a, Agent)
    assert a.agent_id == "rev1"


def test_keeps_its_parameters():
    a = MeanReversionAgent("r", window=40, entry=2.5, exit=0.2, p_act=0.3, quantity=7, max_position=50)
    assert a.window == 40
    assert a.entry == 2.5
    assert a.exit == 0.2
    assert a.p_act == 0.3
    assert a.quantity == 7
    assert a.max_position == 50


def test_defaults():
    a = MeanReversionAgent("r")
    assert a.window == 300
    assert a.entry == 2.0
    assert a.exit == 0.5
    assert a.p_act == 0.1
    assert a.quantity == 5
    assert a.max_position == 100


def test_starts_with_no_history():
    assert MeanReversionAgent("r").history == []


# The history


def test_history_keeps_window_prices():
    a = agent(window=3)
    feed(a, [100, 101, 102, 103, 104])
    assert a.history == [102, 103, 104]


def test_history_grows_even_when_not_acting():
    a = agent(window=5, p_act=0)
    feed(a, [100, 101, 102])
    assert a.history == [100, 101, 102]


def test_history_uses_last_price_when_a_side_is_empty():
    a = agent()
    a.act(view(1000, best_ask=None, last_price=1010), random.Random(1))
    assert a.history == [1010]


def test_does_nothing_until_the_history_is_full():
    a = agent(window=5)
    rng = random.Random(1)
    for m in HIGH[:-1]:
        assert a.act(view(m), rng) == []
    assert a.act(view(HIGH[-1]), rng) != []


# Entry


def test_sells_when_the_price_is_high():
    assert feed(agent(), HIGH) == [Submit(Side.SELL, 106, 5)]


def test_buys_when_the_price_is_low():
    assert feed(agent(), LOW) == [Submit(Side.BUY, 96, 5)]


def test_nothing_between_exit_and_entry():
    # z = 1.93 is below an entry of 2.5 and above the exit: hold, even with a position
    assert feed(agent(entry=2.5), HIGH) == []
    assert feed(agent(entry=2.5), HIGH, position=10) == []


def test_constant_price_does_nothing():
    assert feed(agent(), [100, 100, 100, 100, 100]) == []
    assert feed(agent(), [100, 100, 100, 100, 100], position=10) == []


# Exit


def test_closes_a_long_position_near_the_mean():
    assert feed(agent(quantity=5), CALM, position=10) == [Submit(Side.SELL, 101, 5)]


def test_closes_a_short_position_near_the_mean():
    assert feed(agent(quantity=5), CALM, position=-3) == [Submit(Side.BUY, 101, 3)]


def test_nothing_near_the_mean_when_flat():
    assert feed(agent(), CALM) == []


# Prices


def test_sell_is_one_tick_inside_a_wide_spread():
    a = agent()
    rng = random.Random(1)
    feed(a, HIGH[:-1], rng)
    assert a.act(view(106, best_bid=101, best_ask=111), rng) == [Submit(Side.SELL, 110, 5)]


def test_buy_is_one_tick_inside_a_wide_spread():
    a = agent()
    rng = random.Random(1)
    feed(a, LOW[:-1], rng)
    assert a.act(view(96, best_bid=91, best_ask=101), rng) == [Submit(Side.BUY, 92, 5)]


def test_never_crosses_a_one_tick_spread():
    # bid 105, ask 106: the mid rounds to 106 (even), the sell stays at the ask
    a = agent()
    rng = random.Random(1)
    feed(a, HIGH[:-1], rng)
    assert a.act(view(106, best_bid=105, best_ask=106), rng) == [Submit(Side.SELL, 106, 5)]


def test_nothing_when_a_side_of_the_book_is_empty():
    a = agent()
    rng = random.Random(1)
    feed(a, HIGH[:-1], rng)
    assert a.act(view(106, best_bid=None, last_price=106), rng) == []


# Open orders


def test_cancels_its_open_orders_before_a_new_order():
    actions = feed(agent(), HIGH, open_orders=(7, 8))
    assert actions == [Cancel(7), Cancel(8), Submit(Side.SELL, 106, 5)]


def test_keeps_its_open_orders_when_it_sends_nothing():
    assert feed(agent(entry=2.5), HIGH, open_orders=(7, 8)) == []


# Limits


def test_sell_is_cut_to_the_position_limit():
    assert feed(agent(), HIGH, position=-98) == [Submit(Side.SELL, 106, 2)]


def test_no_sell_at_the_position_limit():
    assert feed(agent(), HIGH, position=-100) == []


def test_buy_is_cut_to_the_position_limit():
    assert feed(agent(), LOW, position=98) == [Submit(Side.BUY, 96, 2)]


def test_no_buy_at_the_position_limit():
    assert feed(agent(), LOW, position=100) == []


# Chance


def test_never_acts_with_p_act_zero():
    assert feed(agent(p_act=0), HIGH) == []


def test_acts_about_p_act_of_the_time():
    a = agent(p_act=0.3)
    rng = random.Random(1)
    feed(a, HIGH[:-1], rng)
    acted = 0
    for _ in range(2000):
        a.history = list(HIGH[:-1])  # the same high price every time
        if a.act(view(106), rng):
            acted += 1
    assert 0.27 < acted / 2000 < 0.33


def test_same_seed_same_actions():
    prices = [1000 + (i % 7) * 3 - (i % 5) * 2 for i in range(500)]
    out = []
    for _ in range(2):
        a = agent(window=10, entry=1.0, p_act=0.5)
        rng = random.Random(9)
        out.append([a.act(view(m), rng) for m in prices])
    assert out[0] == out[1]


# In the market


def test_mean_reversion_agents_trade_in_the_default_market():
    sim = default_market(seed=1)
    for i in range(5):
        a = MeanReversionAgent(f"rev{i}", window=50, entry=1.5, p_act=0.2)
        sim.add_agent(a, cash=CASH)
    sim.run(3000)
    accounts = sim.exchange.accounts.by_agent
    assert any(accounts[f"rev{i}"].position != 0 for i in range(5))
    for i in range(5):
        assert abs(accounts[f"rev{i}"].position) <= 100
    total = sum(acc.cash for acc in accounts.values()) + sim.exchange.fees
    assert total == 25 * CROWD_CASH + 5 * CASH
