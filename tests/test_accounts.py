"""Tests for Accounts, step 4: cash and position, changed by trades.

Rules:
- An account starts with the cash given and no position.
- In a trade the buyer pays price * quantity and gets the units; the seller gets the
  cash and gives the units.
- Accounts only record: cash and position can go negative. Limits are checked before
  an order reaches the book (step 5), not here.
- Total cash and total position over all accounts never change.
"""
import pytest

from src.exchange.account import Account, Accounts
from src.exchange.book import OrderBook
from src.exchange.order import Order, Side
from src.exchange.trade import Trade


def trade(buyer, seller, price, quantity):
    return Trade(buy_order_id=1, sell_order_id=2, buyer_id=buyer, seller_id=seller,
                 price=price, quantity=quantity)


@pytest.fixture
def accounts():
    """Rui and Ana, 1000 each."""
    a = Accounts()
    a.open("rui", 1000)
    a.open("ana", 1000)
    return a


def state(accounts, agent):
    acc = accounts.get(agent)
    return (acc.cash, acc.position)


# Opening and finding accounts


def test_open_gives_the_cash_and_no_position():
    a = Accounts()
    acc = a.open("rui", 1000)
    assert acc == Account(agent_id="rui", cash=1000, position=0)


def test_get_returns_the_same_account_that_open_made():
    a = Accounts()
    acc = a.open("rui", 1000)
    assert a.get("rui") is acc


def test_opening_the_same_agent_twice_is_refused():
    a = Accounts()
    a.open("rui", 1000)
    with pytest.raises(ValueError):
        a.open("rui", 500)
    assert a.get("rui").cash == 1000


def test_get_unknown_agent_raises_key_error():
    with pytest.raises(KeyError):
        Accounts().get("nobody")


# Applying trades


def test_buyer_pays_and_gets_units_seller_the_opposite(accounts):
    """Rui buys 5 from Ana at 20."""
    accounts.apply(trade("rui", "ana", 20, 5))
    assert state(accounts, "rui") == (900, 5)
    assert state(accounts, "ana") == (1100, -5)


def test_trades_add_up(accounts):
    """The paper example: Rui buys 5 at 20, then Ana buys 2 at 22."""
    accounts.apply(trade("rui", "ana", 20, 5))
    accounts.apply(trade("ana", "rui", 22, 2))
    assert state(accounts, "rui") == (944, 3)
    assert state(accounts, "ana") == (1056, -3)


def test_cash_and_position_can_go_negative(accounts):
    accounts.apply(trade("rui", "ana", 300, 5))
    assert state(accounts, "rui") == (-500, 5)
    assert state(accounts, "ana") == (2500, -5)


def test_trade_with_yourself_changes_nothing(accounts):
    accounts.apply(trade("rui", "rui", 20, 5))
    assert state(accounts, "rui") == (1000, 0)


def test_totals_never_change(accounts):
    accounts.open("eva", 500)
    agents = ["rui", "ana", "eva"]
    for t in [trade("rui", "ana", 20, 5), trade("eva", "rui", 21, 3),
              trade("ana", "eva", 19, 1), trade("eva", "eva", 20, 2)]:
        accounts.apply(t)
        assert sum(accounts.get(x).cash for x in agents) == 2500
        assert sum(accounts.get(x).position for x in agents) == 0


# Unknown agents


def test_trade_with_unknown_buyer_raises_and_changes_nothing(accounts):
    with pytest.raises(KeyError):
        accounts.apply(trade("nobody", "ana", 20, 5))
    assert state(accounts, "ana") == (1000, 0)


def test_trade_with_unknown_seller_raises_and_changes_nothing(accounts):
    """The buyer exists, so a careless apply would pay before finding out."""
    with pytest.raises(KeyError):
        accounts.apply(trade("rui", "nobody", 20, 5))
    assert state(accounts, "rui") == (1000, 0)


# With the order book


def test_trades_from_the_book_update_the_accounts(accounts):
    accounts.open("eva", 1000)
    book = OrderBook()
    book.add(Order(1, "rui", Side.BUY, 20, 5))
    book.add(Order(2, "eva", Side.BUY, 19, 4))
    for t in book.add(Order(3, "ana", Side.SELL, 19, 7)):
        accounts.apply(t)
    assert state(accounts, "rui") == (900, 5)
    assert state(accounts, "eva") == (962, 2)
    assert state(accounts, "ana") == (1138, -7)
