"""Tests for step 7: maintenance margin and forced buy in.

Rules:
- The reference price is the price of the last trade.
- After every submit, an account that is short and whose equity (cash + position *
  last price) is below maintenance_margin percent of the short's value is liquidated:
  its resting orders are cancelled and its short is bought back at market.
- A liquidation can move the price and push another short below the margin, so the
  check repeats while liquidations make trades.
- If the book runs out, the rest of the short stays and is tried again after the
  next submit.
- Long positions are never liquidated.
- Liquidation trades are recorded in exchange.liquidations.
"""
from src.exchange.exchange import Exchange
from src.exchange.order import Side


def state(ex, agent):
    acc = ex.accounts.get(agent)
    return (acc.cash, acc.position)


def short_setup(asks, maintenance_margin=25):
    """Ana is short 100 at 20: cash 3000, position -100. mm posts the given asks."""
    e = Exchange(maintenance_margin=maintenance_margin)
    e.open_account("rui", 100_000)
    e.open_account("ana", 1000)
    e.open_account("mm", 0, position=1000)
    e.open_account("eva", 0, position=10)
    e.open_account("to", 1000)
    e.submit("rui", Side.BUY, 20, 100)
    e.submit("ana", Side.SELL, 20, 100)
    for price, quantity in asks:
        e.submit("mm", Side.SELL, price, quantity)
    return e


def move_price(e, price):
    """Eva sells 1 unit to To at this price, so the last price becomes this price
    (until a liquidation trades at another price)."""
    e.submit("eva", Side.SELL, price, 1)
    e.submit("to", Side.BUY, price, 1)


# The reference price


def test_last_price_is_none_before_any_trade():
    assert Exchange().last_price is None


def test_last_price_follows_the_trades():
    e = short_setup([])
    assert e.last_price == 20
    move_price(e, 22)
    assert e.last_price == 22


# When a short is liquidated


def test_short_above_maintenance_is_left_alone():
    e = short_setup([(26, 200)])
    move_price(e, 22)                   # equity 800, needs 550
    assert state(e, "ana") == (3000, -100)
    assert e.liquidations == []


def test_short_exactly_at_maintenance_is_left_alone():
    e = short_setup([(26, 200)])
    move_price(e, 24)                   # equity 600, needs 600
    assert state(e, "ana") == (3000, -100)


def test_short_below_maintenance_is_bought_back():
    e = short_setup([(26, 200)])
    move_price(e, 25)                   # equity 500, needs 625
    assert state(e, "ana") == (3000 - 100 * 26, 0)
    assert [(t.buyer_id, t.seller_id, t.price) for t in e.liquidations] == [("ana", "mm", 26)]
    assert sum(t.quantity for t in e.liquidations) == 100


def test_maintenance_margin_is_a_parameter():
    e = short_setup([(26, 200)], maintenance_margin=50)
    move_price(e, 22)                   # equity 800, needs 1100
    assert state(e, "ana")[1] == 0


def test_liquidation_cancels_the_agents_resting_orders():
    e = short_setup([(26, 200)])
    e.submit("ana", Side.BUY, 15, 10)
    move_price(e, 25)
    assert all(o.agent_id != "ana" for o in e.book.orders.values())


def test_long_positions_are_never_liquidated():
    e = short_setup([(26, 200)])
    move_price(e, 1)                    # Rui holds 100 bought at 20, now worth 1 each
    assert state(e, "rui") == (100_000 - 2000, 100)
    assert all(t.buyer_id != "rui" for t in e.liquidations)


# Thin book


def test_short_is_bought_back_as_far_as_the_book_allows():
    e = short_setup([(26, 30)])
    move_price(e, 25)
    assert state(e, "ana") == (3000 - 30 * 26, -70)


def test_rest_of_the_short_is_bought_back_after_the_next_submit():
    e = short_setup([(26, 30)])
    move_price(e, 25)
    e.submit("mm", Side.SELL, 26, 100)  # no trade, but the check runs again
    assert state(e, "ana") == (3000 - 100 * 26, 0)


def test_cash_can_go_negative_only_through_a_liquidation():
    """The only asks are far above the last price, so buying back costs more than Ana has."""
    e = short_setup([(40, 200)])
    move_price(e, 25)
    assert state(e, "ana") == (3000 - 100 * 40, 0)


# Cascade


def test_one_liquidation_can_trigger_another():
    """Ana and Bea are short. At 25 only Ana is below the margin. Buying her back moves
    the price to 27, and then Bea is below the margin too."""
    e = Exchange()
    e.open_account("rui", 100_000)
    e.open_account("ana", 1000)
    e.open_account("bea", 1000)
    e.open_account("mm", 0, position=1000)
    e.open_account("eva", 0, position=10)
    e.open_account("to", 1000)
    e.submit("rui", Side.BUY, 20, 100)
    e.submit("ana", Side.SELL, 20, 100)    # Ana: cash 3000, position -100
    e.submit("rui", Side.BUY, 20, 80)
    e.submit("bea", Side.SELL, 20, 80)     # Bea: cash 2600, position -80
    e.submit("mm", Side.SELL, 26, 50)
    e.submit("mm", Side.SELL, 27, 200)
    move_price(e, 25)
    # Ana buys 50 at 26 and 50 at 27. At 27 Bea has equity 440 and needs 540.
    assert state(e, "ana") == (3000 - 50 * 26 - 50 * 27, 0)
    assert state(e, "bea") == (2600 - 80 * 27, 0)
    assert e.last_price == 27
