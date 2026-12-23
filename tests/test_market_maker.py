"""Step 3 of phase 3: the market maker.

Rules:
- It acts every step, with no chance involved.
- It first cancels all its open orders, since they were set for an old price.
- Centre = the mid, or the last price if a side of the book is empty, moved against its
  inventory: centre = reference - round(skew * position). Long, it quotes lower to sell
  more easily; short, it quotes higher.
- It quotes a buy at centre - half_spread and a sell at centre + half_spread,
  `quantity` units each, never at a price below 1.
- Its position never goes past max_position: the buy is cut to max_position - position,
  the sell to max_position + position, and a side with no room is not quoted.
- Actions come in this order: the cancels, the buy, the sell.
"""
import random

from src.agents.base import Agent, Cancel, MarketView, Submit
from src.agents.market_maker import MarketMakerAgent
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


def quotes(agent, v):
    return agent.act(v, random.Random(1))


def mm(**params):
    defaults = {"half_spread": 2, "skew": 0.05, "quantity": 10, "max_position": 200}
    defaults.update(params)
    return MarketMakerAgent("mm", **defaults)


# Setup


def test_is_an_agent():
    a = MarketMakerAgent("mm1")
    assert isinstance(a, Agent)
    assert a.agent_id == "mm1"


def test_keeps_its_parameters():
    a = MarketMakerAgent("mm", half_spread=3, skew=0.1, quantity=7, max_position=50)
    assert a.half_spread == 3
    assert a.skew == 0.1
    assert a.quantity == 7
    assert a.max_position == 50


def test_defaults():
    a = MarketMakerAgent("mm")
    assert a.half_spread == 2
    assert a.skew == 0.05
    assert a.quantity == 10
    assert a.max_position == 200


# Quotes


def test_quotes_both_sides_around_the_mid_when_flat():
    assert quotes(mm(), view(1000)) == [Submit(Side.BUY, 998, 10), Submit(Side.SELL, 1002, 10)]


def test_half_spread_sets_the_distance():
    assert quotes(mm(half_spread=5), view(1000)) == [
        Submit(Side.BUY, 995, 10),
        Submit(Side.SELL, 1005, 10),
    ]


def test_quotes_every_step():
    a = mm()
    rng = random.Random(1)
    for m in [1000, 1003, 997, 1010]:
        assert a.act(view(m), rng) == [Submit(Side.BUY, m - 2, 10), Submit(Side.SELL, m + 2, 10)]


def test_cancels_its_open_orders_first():
    assert quotes(mm(), view(1000, open_orders=(3, 4))) == [
        Cancel(3),
        Cancel(4),
        Submit(Side.BUY, 998, 10),
        Submit(Side.SELL, 1002, 10),
    ]


def test_uses_last_price_when_a_side_is_empty():
    v = view(1000, best_ask=None, last_price=1010)
    assert quotes(mm(), v) == [Submit(Side.BUY, 1008, 10), Submit(Side.SELL, 1012, 10)]


def test_quotes_on_an_empty_book():
    v = view(1000, best_bid=None, best_ask=None, last_price=1010)
    assert quotes(mm(), v) == [Submit(Side.BUY, 1008, 10), Submit(Side.SELL, 1012, 10)]


def test_buy_price_never_below_one():
    assert quotes(mm(), view(2)) == [Submit(Side.BUY, 1, 10), Submit(Side.SELL, 4, 10)]


# Skew


def test_quotes_lower_when_long():
    # 0.05 * 40 = 2 ticks down: centre 998
    assert quotes(mm(), view(1000, position=40)) == [
        Submit(Side.BUY, 996, 10),
        Submit(Side.SELL, 1000, 10),
    ]


def test_quotes_higher_when_short():
    assert quotes(mm(), view(1000, position=-40)) == [
        Submit(Side.BUY, 1000, 10),
        Submit(Side.SELL, 1004, 10),
    ]


def test_skew_is_rounded_to_a_tick():
    # 0.05 * 30 = 1.5, rounds to 2 (half to even)
    assert quotes(mm(), view(1000, position=30)) == [
        Submit(Side.BUY, 996, 10),
        Submit(Side.SELL, 1000, 10),
    ]


def test_no_skew_with_skew_zero():
    assert quotes(mm(skew=0), view(1000, position=150)) == [
        Submit(Side.BUY, 998, 10),
        Submit(Side.SELL, 1002, 10),
    ]


# Limits


def test_buy_is_cut_to_the_position_limit():
    actions = quotes(mm(skew=0), view(1000, position=195))
    assert actions == [Submit(Side.BUY, 998, 5), Submit(Side.SELL, 1002, 10)]


def test_no_buy_at_the_position_limit():
    assert quotes(mm(skew=0), view(1000, position=200)) == [Submit(Side.SELL, 1002, 10)]


def test_sell_is_cut_to_the_position_limit():
    actions = quotes(mm(skew=0), view(1000, position=-195))
    assert actions == [Submit(Side.BUY, 998, 10), Submit(Side.SELL, 1002, 5)]


def test_no_sell_at_the_position_limit():
    assert quotes(mm(skew=0), view(1000, position=-200)) == [Submit(Side.BUY, 998, 10)]


def test_still_cancels_at_the_limit():
    v = view(1000, position=200, open_orders=(9,))
    assert quotes(mm(skew=0), v) == [Cancel(9), Submit(Side.SELL, 1002, 10)]


# In the market


def test_market_maker_trades_in_the_default_market():
    sim = default_market(seed=1)
    sim.add_agent(MarketMakerAgent("mm"), cash=CASH)
    sim.run(3000)
    account = sim.exchange.accounts.get("mm")
    assert account.cash != CASH
    assert abs(account.position) <= 200
    accounts = sim.exchange.accounts.by_agent.values()
    assert sum(acc.cash for acc in accounts) + sim.exchange.fees == 25 * CROWD_CASH + CASH
