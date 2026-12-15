"""Tests for Exchange, step 5: order ids, own cancels, cash for buys, margin for shorts.

Rules:
- The exchange gives order ids, 1, 2, 3, ... Only accepted orders use an id.
- A buy is accepted only if cash covers it plus the agent's resting buys, at their limit
  prices. Cash never goes negative.
- A sell that would take the position below zero (counting the agent's resting sells) is
  accepted only if equity covers initial_margin percent of the short position's value.
  equity = cash + position * price. The price used is the higher of the order's price
  and the best bid, so a low limit price cannot shrink the margin.
- An agent can only cancel its own orders.
"""
import random

import pytest

from src.exchange.exchange import Exchange
from src.exchange.order import Side


def state(ex, agent):
    acc = ex.accounts.get(agent)
    return (acc.cash, acc.position)


@pytest.fixture
def ex():
    """Rui and Ana, 1000 cash each, no units."""
    e = Exchange()
    e.open_account("rui", 1000)
    e.open_account("ana", 1000)
    return e


# Accounts


def test_open_account_with_cash_and_units():
    e = Exchange()
    e.open_account("eva", 500, position=10)
    assert state(e, "eva") == (500, 10)


# Order ids


def test_order_ids_start_at_one_and_go_up(ex):
    assert ex.submit("rui", Side.BUY, 10, 1) == (1, [])
    assert ex.submit("ana", Side.BUY, 11, 1) == (2, [])


def test_submitted_order_rests_in_the_book_under_its_agent(ex):
    order_id, _ = ex.submit("rui", Side.BUY, 20, 5)
    order = ex.book.orders[order_id]
    assert (order.agent_id, order.side, order.price, order.quantity) == ("rui", Side.BUY, 20, 5)


def test_unknown_agent_is_refused_and_uses_no_id(ex):
    with pytest.raises(KeyError):
        ex.submit("nobody", Side.BUY, 20, 5)
    assert ex.submit("rui", Side.BUY, 20, 5)[0] == 1


def test_bad_order_is_refused_and_uses_no_id(ex):
    with pytest.raises(ValueError):
        ex.submit("rui", Side.BUY, 0, 5)
    assert ex.submit("rui", Side.BUY, 20, 5)[0] == 1


# Trades reach the accounts


def test_trades_update_both_accounts(ex):
    ex.submit("rui", Side.BUY, 20, 5)
    _, trades = ex.submit("ana", Side.SELL, 20, 5)
    assert [(t.buyer_id, t.seller_id, t.price, t.quantity) for t in trades] == [
        ("rui", "ana", 20, 5)
    ]
    assert state(ex, "rui") == (900, 5)
    assert state(ex, "ana") == (1100, -5)


def test_buyer_pays_the_resting_price(ex):
    ex.submit("ana", Side.SELL, 20, 5)
    ex.submit("rui", Side.BUY, 25, 5)
    assert state(ex, "rui") == (900, 5)


# Buys need cash


def test_buy_for_exactly_all_the_cash_is_accepted(ex):
    ex.submit("rui", Side.BUY, 20, 50)
    assert ex.book.volume_at(Side.BUY, 20) == 50


def test_buy_above_cash_is_refused_and_changes_nothing(ex):
    with pytest.raises(ValueError):
        ex.submit("rui", Side.BUY, 20, 51)
    assert ex.book.best_bid() is None
    assert ex.submit("rui", Side.BUY, 20, 1)[0] == 1


def test_resting_buys_count_against_cash(ex):
    ex.submit("rui", Side.BUY, 20, 30)          # 600 promised, 400 left
    with pytest.raises(ValueError):
        ex.submit("rui", Side.BUY, 20, 25)      # 500 > 400
    ex.submit("rui", Side.BUY, 20, 20)          # 400, accepted


def test_resting_buys_count_at_their_limit_price(ex):
    """A buy at 25 might fill cheaper, but it is counted at 25."""
    ex.submit("rui", Side.BUY, 25, 40)          # 1000 promised
    with pytest.raises(ValueError):
        ex.submit("rui", Side.BUY, 1, 1)


def test_cancel_frees_the_cash(ex):
    order_id, _ = ex.submit("rui", Side.BUY, 20, 30)
    ex.cancel("rui", order_id)
    ex.submit("rui", Side.BUY, 20, 50)


def test_filled_buy_no_longer_counts_as_promised(ex):
    """Rui pays 500 and has 500 left. Nothing is promised any more, so 500 more is fine."""
    ex.submit("rui", Side.BUY, 20, 25)
    ex.submit("ana", Side.SELL, 20, 25)
    assert state(ex, "rui") == (500, 25)
    ex.submit("rui", Side.BUY, 20, 25)


# Sells: own units, or a short with margin


def test_selling_units_you_hold_needs_no_margin():
    e = Exchange()
    e.open_account("eva", 0, position=10)
    e.submit("eva", Side.SELL, 20, 10)
    assert e.book.volume_at(Side.SELL, 20) == 10


def test_short_with_no_equity_is_refused():
    e = Exchange()
    e.open_account("eva", 0)
    with pytest.raises(ValueError):
        e.submit("eva", Side.SELL, 20, 1)


def test_short_exactly_at_initial_margin_is_accepted(ex):
    """Ana, equity 1000, shorts 100 at 20: value 2000, 50% is 1000. Accepted."""
    ex.submit("ana", Side.SELL, 20, 100)
    assert ex.book.volume_at(Side.SELL, 20) == 100


def test_short_above_initial_margin_is_refused(ex):
    """101 at 20: value 2020, 50% is 1010 > 1000."""
    with pytest.raises(ValueError):
        ex.submit("ana", Side.SELL, 20, 101)
    assert ex.book.best_ask() is None


def test_resting_sells_count_towards_the_short(ex):
    ex.submit("ana", Side.SELL, 20, 60)
    with pytest.raises(ValueError):
        ex.submit("ana", Side.SELL, 20, 41)     # would be short 101
    ex.submit("ana", Side.SELL, 20, 40)         # short 100, accepted


def test_initial_margin_is_a_parameter():
    e = Exchange(initial_margin=100)
    e.open_account("ana", 1000)
    with pytest.raises(ValueError):
        e.submit("ana", Side.SELL, 20, 51)      # value 1020 > 1000
    e.submit("ana", Side.SELL, 20, 50)


def test_low_limit_price_does_not_shrink_the_margin():
    """Bids at 20: a sell at 1 fills at 20, so the short is valued at 20, not 1."""
    e = Exchange()
    e.open_account("rui", 5000)
    e.open_account("ana", 1000)
    e.submit("rui", Side.BUY, 20, 200)
    with pytest.raises(ValueError):
        e.submit("ana", Side.SELL, 1, 150)      # 150 x 20 = 3000, needs 1500
    assert state(e, "ana") == (1000, 0)


# Cancel


def test_agent_can_cancel_its_own_order(ex):
    order_id, _ = ex.submit("rui", Side.BUY, 20, 5)
    assert ex.cancel("rui", order_id) is True
    assert ex.book.best_bid() is None


def test_agent_cannot_cancel_another_agents_order(ex):
    order_id, _ = ex.submit("rui", Side.BUY, 20, 5)
    assert ex.cancel("ana", order_id) is False
    assert ex.book.volume_at(Side.BUY, 20) == 5


def test_cancel_unknown_order_returns_false(ex):
    assert ex.cancel("rui", 99) is False


# Rules that hold whatever the agents do


def test_cash_never_negative_and_totals_never_change():
    rng = random.Random(7)
    e = Exchange()
    agents = ["a", "b", "c", "d"]
    for agent in agents:
        e.open_account(agent, 1000, position=20)
    order_ids = []
    for _ in range(2000):
        agent = rng.choice(agents)
        if order_ids and rng.random() < 0.2:
            e.cancel(agent, rng.choice(order_ids))
            continue
        side = rng.choice([Side.BUY, Side.SELL])
        try:
            order_id, _ = e.submit(agent, side, rng.randint(15, 25), rng.randint(1, 30))
        except ValueError:
            continue
        order_ids.append(order_id)
        liquidated = {t.buyer_id for t in e.liquidations}
        assert all(e.accounts.get(x).cash >= 0 or x in liquidated for x in agents)
        assert sum(e.accounts.get(x).cash for x in agents) == 4000
        assert sum(e.accounts.get(x).position for x in agents) == 80
