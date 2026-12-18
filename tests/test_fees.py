"""Step 0 of phase 3: trading fees, maker and taker.

Rules:
- Every trade pays a fee on its value (price * quantity), in basis points:
  1 bp = 1/10,000 of the value. At a price of 10,000 ticks, 1 bp is 1 tick per unit.
- The taker is the incoming order, the one that crossed the book. It pays taker_fee_bps.
- The maker is the resting order. It pays maker_fee_bps.
- Each fee is rounded down to a whole tick, per trade.
- Fees leave the agents' cash and go to exchange.fees, so total cash plus fees never changes.
- A buy is accepted only if cash covers its value plus its fee, and the resting buys
  with their fees. The fee in this check uses the larger of the two rates, since a
  limit buy can end up as maker or taker.
- A forced buy in is a taker and pays the taker fee.
- Both rates default to 0: without fees the exchange works as in phase 1.
"""
import pytest

from src.exchange.exchange import Exchange, fee
from src.exchange.order import Side


def state(ex, agent):
    acc = ex.accounts.get(agent)
    return (acc.cash, acc.position)


def market(taker=0, maker=0):
    """Two agents with cash 1,000,000 and 100 units each."""
    e = Exchange(taker_fee_bps=taker, maker_fee_bps=maker)
    e.open_account("ana", 1_000_000, position=100)
    e.open_account("rui", 1_000_000, position=100)
    return e


def total_cash(ex):
    return sum(acc.cash for acc in ex.accounts.by_agent.values())


# fee()


def test_fee_of_zero_bps_is_zero():
    assert fee(1_000_000, 0) == 0


def test_fee_of_one_bp():
    assert fee(50_000, 1) == 5


def test_fee_of_ten_bps():
    assert fee(100_000, 10) == 100


def test_fee_rounds_down():
    assert fee(19_999, 1) == 1


def test_fee_below_one_tick_is_zero():
    assert fee(9_999, 1) == 0


# Setup


def test_default_has_no_fees():
    e = Exchange()
    assert e.taker_fee_bps == 0
    assert e.maker_fee_bps == 0
    assert e.fees == 0


def test_negative_taker_fee_is_refused():
    with pytest.raises(ValueError):
        Exchange(taker_fee_bps=-1)


def test_negative_maker_fee_is_refused():
    with pytest.raises(ValueError):
        Exchange(maker_fee_bps=-1)


# Who pays what


def test_buyer_is_taker():
    e = market(taker=10, maker=2)
    e.submit("ana", Side.SELL, 10_000, 10)  # rests: ana is the maker
    e.submit("rui", Side.BUY, 10_000, 10)  # crosses: rui is the taker
    assert state(e, "rui") == (1_000_000 - 100_000 - 100, 110)
    assert state(e, "ana") == (1_000_000 + 100_000 - 20, 90)
    assert e.fees == 120


def test_seller_is_taker():
    e = market(taker=10, maker=2)
    e.submit("rui", Side.BUY, 10_000, 10)  # rests: rui is the maker
    e.submit("ana", Side.SELL, 10_000, 10)  # crosses: ana is the taker
    assert state(e, "rui") == (1_000_000 - 100_000 - 20, 110)
    assert state(e, "ana") == (1_000_000 + 100_000 - 100, 90)
    assert e.fees == 120


def test_market_order_is_taker():
    e = market(taker=10, maker=0)
    e.submit("ana", Side.SELL, 10_000, 10)
    e.submit("rui", Side.BUY, None, 10)
    assert state(e, "rui") == (1_000_000 - 100_000 - 100, 110)
    assert state(e, "ana") == (1_000_000 + 100_000, 90)


def test_each_trade_pays_its_own_fee():
    e = market(taker=10, maker=0)
    e.submit("ana", Side.SELL, 10_000, 5)
    e.submit("ana", Side.SELL, 10_010, 5)
    e.submit("rui", Side.BUY, None, 10)
    # 50,000 * 10 bps = 50, then 50,050 * 10 bps = 50.05, rounded down to 50
    assert state(e, "rui") == (1_000_000 - 100_050 - 100, 110)
    assert e.fees == 100


def test_self_trade_pays_both_fees():
    e = market(taker=10, maker=2)
    e.submit("ana", Side.SELL, 10_000, 10)
    e.submit("ana", Side.BUY, 10_000, 10)
    assert state(e, "ana") == (1_000_000 - 120, 100)


def test_resting_order_pays_nothing():
    e = market(taker=10, maker=2)
    e.submit("ana", Side.SELL, 10_000, 10)
    assert state(e, "ana") == (1_000_000, 100)
    assert e.fees == 0


def test_refused_order_pays_nothing():
    e = market(taker=10, maker=2)
    with pytest.raises(ValueError):
        e.submit("rui", Side.BUY, 10_000, 1_000)  # needs 10,000,000 cash
    assert state(e, "rui") == (1_000_000, 100)
    assert e.fees == 0


def test_no_fees_by_default():
    e = market()
    e.submit("ana", Side.SELL, 10_000, 10)
    e.submit("rui", Side.BUY, 10_000, 10)
    assert state(e, "rui") == (1_000_000 - 100_000, 110)
    assert e.fees == 0


# Nothing is created or lost


def test_cash_plus_fees_never_changes():
    e = market(taker=7, maker=3)
    e.open_account("eva", 500_000, position=50)
    before = total_cash(e)
    e.submit("ana", Side.SELL, 10_003, 7)
    e.submit("eva", Side.SELL, 10_001, 4)
    e.submit("rui", Side.BUY, None, 9)
    e.submit("rui", Side.BUY, 9_990, 6)
    e.submit("eva", Side.SELL, None, 6)
    assert e.fees > 0
    assert total_cash(e) + e.fees == before
    positions = sum(acc.position for acc in e.accounts.by_agent.values())
    assert positions == 250


# The cash check counts the fee


def test_buy_needs_cash_for_the_fee():
    e = Exchange(taker_fee_bps=10)
    e.open_account("ana", 0, position=100)
    e.open_account("rui", 100_000)
    e.submit("ana", Side.SELL, 10_000, 10)
    with pytest.raises(ValueError):
        e.submit("rui", Side.BUY, 10_000, 10)  # 100,000 plus a fee of 100


def test_buy_with_cash_for_the_fee_is_accepted():
    e = Exchange(taker_fee_bps=10)
    e.open_account("ana", 0, position=100)
    e.open_account("rui", 100_100)
    e.submit("ana", Side.SELL, 10_000, 10)
    e.submit("rui", Side.BUY, 10_000, 10)
    assert state(e, "rui") == (0, 10)


def test_market_buy_needs_cash_for_the_fee():
    e = Exchange(taker_fee_bps=10)
    e.open_account("ana", 0, position=100)
    e.open_account("rui", 100_099)
    e.submit("ana", Side.SELL, 10_000, 10)
    with pytest.raises(ValueError):
        e.submit("rui", Side.BUY, None, 10)


def test_check_uses_the_larger_rate():
    e = Exchange(taker_fee_bps=2, maker_fee_bps=10)
    e.open_account("rui", 100_099)
    with pytest.raises(ValueError):
        e.submit("rui", Side.BUY, 10_000, 10)  # could rest and pay 10 bps as maker


def test_resting_buys_count_their_fee():
    e = Exchange(taker_fee_bps=10)
    e.open_account("rui", 200_200)
    e.submit("rui", Side.BUY, 10_000, 10)  # promises 100,100
    e.submit("rui", Side.BUY, 10_000, 10)  # promises 100,100: all the cash
    with pytest.raises(ValueError):
        e.submit("rui", Side.BUY, 100, 1)


# Forced buy in


def test_forced_buy_in_pays_the_taker_fee():
    e = Exchange(taker_fee_bps=100, maker_fee_bps=0)  # 1 percent, to see it clearly
    e.open_account("rui", 100_000)
    e.open_account("ana", 1000)
    e.open_account("mm", 0, position=1000)
    e.open_account("eva", 0, position=10)
    e.open_account("to", 1000)
    e.submit("rui", Side.BUY, 20, 100)
    e.submit("ana", Side.SELL, 20, 100)  # taker: fee 20, cash 2980, short 100
    e.submit("mm", Side.SELL, 31, 200)
    e.submit("eva", Side.SELL, 30, 1)
    e.submit("to", Side.BUY, 30, 1)  # last price 30: ana's equity is -20, liquidated
    # buy back 100 at 31: 3100 plus a taker fee of 31
    assert state(e, "ana") == (2980 - 3100 - 31, 0)
    assert len(e.liquidations) == 1
    assert e.fees == 20 + 31
