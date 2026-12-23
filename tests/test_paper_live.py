"""The live paper market: our agents on the real book and trades, step by step, saved."""
from src.exchange.order import Side
from src.feed.binance import BookTop, FeedTrade
from src.paper.exchange import MARKET
from src.paper.live import CASH_PER_USD, CASH_USD, RESCALE_MS, PaperMarket, mid

PRICE = 9_000_000  # $90,000.00 in cents
START = 1_800_000_000_000
IDS = ["market_maker", "momentum", "mean_reversion", "noise"]


def book(centre=PRICE):
    """A real book one cent either side of centre, 1 BTC on each level."""
    return BookTop(1, [(centre - 1, 100_000), (centre - 2, 100_000)], [(centre + 1, 100_000), (centre + 2, 100_000)])


def trade(trade_id, price, quantity=100_000):
    return FeedTrade(trade_id, START, price, quantity, Side.BUY)


def market():
    return PaperMarket(PRICE, START)


def test_mid_of_the_real_book():
    assert mid(book()) == PRICE
    assert mid(BookTop(1, [], [(PRICE, 1)])) is None


def test_four_agents_with_cash_and_no_btc():
    m = market()
    assert [a.agent_id for a in m.sim.agents] == IDS
    for agent_id in IDS:
        account = m.exchange.accounts.get(agent_id)
        assert (account.cash, account.position) == (CASH_USD * CASH_PER_USD, 0)
    assert m.summary()["equity"] == {agent_id: CASH_USD for agent_id in IDS}


def test_the_first_trades_are_only_remembered():
    m = market()
    assert m.new_trades([trade(1, PRICE), trade(2, PRICE)]) == []
    assert m.last_trade_id == 2


def test_only_newer_trades_are_used():
    m = market()
    m.new_trades([trade(1, PRICE), trade(2, PRICE)])
    new = m.new_trades([trade(1, PRICE), trade(2, PRICE), trade(3, PRICE), trade(4, PRICE)])
    assert [t.trade_id for t in new] == [3, 4]
    assert m.new_trades([trade(3, PRICE), trade(4, PRICE)]) == []


def test_a_tick_moves_the_clock_and_keeps_no_log():
    m = market()
    m.tick(book(), [], START + 100)
    assert m.sim.time_ms == START + 200  # step() moves it one step past now
    assert m.sim.events == []


def test_the_market_maker_quotes_after_a_tick():
    m = market()
    m.tick(book(), [], START + 100)
    quotes = sorted((o.price, o.side) for o in m.exchange.book.orders.values() if o.agent_id == "market_maker")
    assert quotes == [(PRICE - 1_800, Side.BUY), (PRICE + 1_800, Side.SELL)]


def test_a_real_trade_through_a_quote_fills_it():
    m = market()
    m.tick(book(), [trade(1, PRICE)], START + 100)  # first trades only remembered
    m.tick(book(), [trade(2, PRICE - 2_000, 1_000)], START + 200)
    account = m.exchange.accounts.get("market_maker")
    assert account.position > 0  # its buy at $89,982 was filled by a trade at $89,980
    assert m.fills > 0
    assert m.exchange.accounts.get(MARKET).position < 0


def test_no_book_no_step():
    m = market()
    m.tick(None, [], START + 100)
    assert m.sim.time_ms == START
    assert m.exchange.book.orders == {}


def test_settings_follow_the_price_once_an_hour():
    m = market()
    mm = m.sim.agents[0]
    m.tick(book(2 * PRICE), [], START + 100)
    assert mm.half_spread == 1_800  # not yet
    m.tick(book(2 * PRICE), [], START + RESCALE_MS)
    assert mm.half_spread == 3_600
    assert m.price == 2 * PRICE


def test_equity_counts_btc_at_the_mid():
    m = market()
    m.exchange.accounts.get("noise").position = 100_000  # 1 BTC
    assert m.equity("noise") == CASH_USD + 90_000


def test_saved_and_loaded(tmp_path):
    m = market()
    for i in range(1, 30):
        m.tick(book(PRICE + i), [trade(i, PRICE + i)], START + 100 * i)
    path = tmp_path / "paper" / "state.pkl"
    m.save(path)
    back = PaperMarket.load(path)
    assert back.summary() == m.summary()
    assert back.sim.time_ms == m.sim.time_ms
    assert back.last_trade_id == m.last_trade_id
    assert set(back.exchange.book.orders) == set(m.exchange.book.orders)


def test_load_without_a_file(tmp_path):
    assert PaperMarket.load(tmp_path / "none.pkl") is None


def test_cash_plus_fees_and_units_add_up_over_many_ticks():
    m = market()
    trade_id = 0
    for i in range(1, 2000):
        centre = PRICE + (i % 50 - 25) * 300
        trades = []
        for price in (centre - 3_000, centre + 3_000):
            trade_id += 1
            trades.append(trade(trade_id, price, 2_000))
        m.tick(book(centre), trades, START + 100 * i)
    accounts = m.exchange.accounts.by_agent.values()
    assert sum(a.cash for a in accounts) + m.exchange.fees == 4 * CASH_USD * CASH_PER_USD
    assert sum(a.position for a in accounts) == 0
    assert m.fills > 0
