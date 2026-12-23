"""The paper exchange: our orders against the real book and the real trades."""
import pytest

from src.agents.noise import NoiseAgent
from src.exchange.order import Side
from src.feed.binance import BookTop
from src.market.simulation import Simulation
from src.paper.exchange import MARKET, PaperExchange

CASH = 1_000_000


def book(bids=((100, 5), (99, 10)), asks=((101, 5), (102, 10))):
    return BookTop(update_id=1, bids=list(bids), asks=list(asks))


def exchange(cash=CASH, position=0, fees=0):
    ex = PaperExchange(taker_fee_bps=fees, maker_fee_bps=fees)
    ex.open_account("a", cash, position)
    ex.open_account("b", cash, position)
    ex.on_book(book())
    return ex


def account(ex, agent_id="a"):
    return ex.accounts.get(agent_id)


# Orders that cross take the real levels


def test_market_buy_walks_the_real_asks():
    ex = exchange()
    _, trades = ex.submit("a", Side.BUY, None, 8)
    assert [(t.price, t.quantity) for t in trades] == [(101, 5), (102, 3)]
    assert account(ex).position == 8
    assert account(ex).cash == CASH - 5 * 101 - 3 * 102


def test_market_sell_walks_the_real_bids():
    ex = exchange(position=10)
    _, trades = ex.submit("a", Side.SELL, None, 7)
    assert [(t.price, t.quantity) for t in trades] == [(100, 5), (99, 2)]
    assert account(ex).position == 3


def test_the_real_book_does_not_change():
    ex = exchange()
    ex.submit("a", Side.BUY, None, 8)
    assert ex.book.real.asks == [(101, 5), (102, 10)]
    _, trades = ex.submit("b", Side.BUY, None, 5)
    assert [(t.price, t.quantity) for t in trades] == [(101, 5)]


def test_market_order_drops_what_the_levels_cannot_fill():
    ex = exchange()
    _, trades = ex.submit("a", Side.BUY, None, 40)
    assert sum(t.quantity for t in trades) == 15
    assert ex.book.orders == {}


def test_market_order_before_the_first_book_does_nothing():
    ex = PaperExchange()
    ex.open_account("a", CASH)
    _, trades = ex.submit("a", Side.BUY, None, 5)
    assert trades == []
    assert account(ex).cash == CASH


def test_crossing_limit_takes_the_levels_then_rests():
    ex = exchange()
    order_id, trades = ex.submit("a", Side.BUY, 101, 8)
    assert [(t.price, t.quantity) for t in trades] == [(101, 5)]
    assert ex.book.orders[order_id].quantity == 3


def test_the_other_side_of_a_fill_is_the_market():
    ex = exchange()
    _, trades = ex.submit("a", Side.BUY, None, 2)
    assert trades[0].seller_id == MARKET
    assert account(ex, MARKET).position == -2


# Resting orders fill on real trades that beat them


def test_resting_buy_fills_on_a_real_trade_below_it():
    ex = exchange()
    order_id, _ = ex.submit("a", Side.BUY, 100, 3)
    assert ex.on_trade(100, 10) == []  # at our price: the queue ahead may not be done
    trades = ex.on_trade(99, 10)
    assert [(t.price, t.quantity) for t in trades] == [(100, 3)]
    assert order_id not in ex.book.orders
    assert account(ex).position == 3


def test_resting_sell_fills_on_a_real_trade_above_it():
    ex = exchange(position=5)
    ex.submit("a", Side.SELL, 102, 4)
    assert ex.on_trade(102, 10) == []
    trades = ex.on_trade(103, 10)
    assert [(t.price, t.quantity) for t in trades] == [(102, 4)]
    assert account(ex).position == 1


def test_a_real_trade_fills_no_more_than_its_quantity():
    ex = exchange()
    order_id, _ = ex.submit("a", Side.BUY, 100, 8)
    trades = ex.on_trade(99, 3)
    assert sum(t.quantity for t in trades) == 3
    assert ex.book.orders[order_id].quantity == 5


def test_best_price_first_then_oldest():
    ex = exchange()
    first, _ = ex.submit("a", Side.BUY, 99, 2)
    better, _ = ex.submit("b", Side.BUY, 100, 2)
    second, _ = ex.submit("b", Side.BUY, 99, 2)
    trades = ex.on_trade(98, 5)
    assert [(t.buy_order_id, t.quantity) for t in trades] == [(better, 2), (first, 2), (second, 1)]


def test_a_real_trade_sets_the_last_price():
    ex = exchange()
    ex.on_trade(100, 1)
    assert ex.last_price == 100


def test_our_agents_never_trade_with_each_other():
    ex = exchange(position=5)
    ex.submit("a", Side.BUY, 100, 3)
    _, trades = ex.submit("b", Side.SELL, None, 3)
    assert all(t.buyer_id == MARKET for t in trades)
    assert account(ex).position == 5


# Fees: only our agents pay, taker or maker


def test_taker_fee_on_a_crossing_order():
    ex = exchange(fees=10)
    ex.submit("a", Side.BUY, None, 5)
    fee = 5 * 101 * 10 // 10000
    assert account(ex).cash == CASH - 5 * 101 - fee
    assert ex.fees == fee


def test_maker_fee_on_a_resting_fill():
    ex = PaperExchange(taker_fee_bps=0, maker_fee_bps=10)
    ex.open_account("a", 10_000_000)
    ex.on_book(book(bids=((100_000, 5),), asks=((100_100, 5),)))
    ex.submit("a", Side.BUY, 100_000, 3)
    ex.on_trade(99_900, 5)
    assert account(ex).cash == 10_000_000 - 300_000 - 300


def test_the_market_pays_no_fees():
    ex = exchange(fees=10)
    ex.submit("a", Side.BUY, None, 5)
    assert account(ex, MARKET).cash == 5 * 101


def test_cash_and_units_add_up():
    ex = exchange(fees=10, position=20)
    ex.submit("a", Side.BUY, None, 8)
    ex.submit("b", Side.SELL, 102, 4)
    ex.on_trade(103, 10)
    cash = sum(a.cash for a in ex.accounts.by_agent.values())
    units = sum(a.position for a in ex.accounts.by_agent.values())
    assert cash + ex.fees == 2 * CASH
    assert units == 40


# The checks of Exchange still hold


def test_buy_needs_cash_for_the_cost_and_the_fee():
    ex = exchange(cash=505, fees=100)  # 5 at 101 is 505, plus a fee of 5
    with pytest.raises(ValueError):
        ex.submit("a", Side.BUY, None, 5)


def test_resting_buys_count_against_cash():
    ex = exchange(cash=1000)
    ex.submit("a", Side.BUY, 90, 10)
    with pytest.raises(ValueError):
        ex.submit("a", Side.BUY, 90, 2)


def test_short_needs_the_initial_margin():
    ex = exchange(cash=500)
    ex.submit("a", Side.SELL, 110, 9)  # short 9 at 110: needs 495 of 500
    with pytest.raises(ValueError):
        ex.submit("a", Side.SELL, 110, 1)


def test_cancel_only_own_orders():
    ex = exchange()
    order_id, _ = ex.submit("a", Side.BUY, 90, 1)
    assert not ex.cancel("b", order_id)
    assert ex.cancel("a", order_id)
    assert ex.book.orders == {}


def test_a_short_is_bought_back_when_the_real_price_rises():
    ex = exchange(cash=500)
    ex.submit("a", Side.SELL, None, 9)  # short 9 at the bids, cash 500 + 896
    ex.on_book(book(bids=((180, 5),), asks=((181, 50),)))
    trades = ex.on_trade(181, 1)
    assert trades == []
    assert account(ex).position == 0
    assert ex.liquidations and ex.liquidations[0].price == 181


def test_the_market_account_is_never_liquidated():
    ex = exchange(position=10)
    ex.submit("a", Side.SELL, None, 10)
    ex.submit("b", Side.BUY, None, 10)
    ex.on_trade(10_000, 1)
    assert ex.liquidations == []


# The agents run on it unchanged


def test_a_simulation_runs_on_the_paper_exchange():
    ex = PaperExchange()
    sim = Simulation(ex, initial_price=100, seed=1)
    sim.add_agent(NoiseAgent("noise"), CASH, 50)
    for step in range(200):
        ex.on_book(book())
        if step % 10 == 0:
            ex.on_trade(98, 5)
            ex.on_trade(103, 5)
        sim.step()
    accepted = [e for e in sim.events if e.accepted and e.trades]
    assert accepted, "the noise agent traded with the real book"
    assert all(o.agent_id == "noise" for o in ex.book.orders.values())
