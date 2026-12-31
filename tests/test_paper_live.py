"""The live paper market: our agents on the real book and trades, step by step, saved."""
from src.exchange.order import Side
from src.feed.binance import BookTop, FeedTrade
from src.paper.exchange import MARKET
from src.paper.live import (
    ASSET,
    CASH_PER_USD,
    CASH_USD,
    PROFIT_EVERY_MS,
    RESCALE_MS,
    PaperMarket,
    add_to_frame,
    add_to_init,
    mid,
)

PRICE = 9_000_000  # $90,000.00 in cents
START = 1_800_000_000_000
IDS = ["market_maker", "momentum", "mean_reversion", "noise_1"]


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
    m.exchange.accounts.get("noise_1").position = 100_000  # 1 BTC
    assert m.equity("noise_1") == CASH_USD + 90_000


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


def test_a_file_saved_before_the_trade_bars_gets_them_from_the_trades_kept(tmp_path):
    m = filled_market_maker()
    rows = m.trade_bars.message()
    del m.trade_bars
    m.save(tmp_path / "state.pkl")
    assert PaperMarket.load(tmp_path / "state.pkl").trade_bars.message() == rows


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


# What the site gets


def filled_market_maker():
    """A market whose market maker bought 0.01 BTC at $89,982 (a trade at $89,980 went
    through its buy), then sold it at $90,013.95 (a trade at $90,020 went through its
    sell, which the skew had moved $4.05 lower because it was long)."""
    m = market()
    m.tick(book(), [trade(1, PRICE)], START + 100)
    m.tick(book(), [trade(2, PRICE - 2_000, 1_000)], START + 200)
    m.tick(book(), [trade(3, PRICE + 2_000, 1_000)], START + 300)
    return m


def maker_rows(m):
    return [r for r in m.trades if "market_maker" in (r["buyer"], r["seller"])]


def test_fills_become_rows_in_dollars_and_btc():
    rows = maker_rows(filled_market_maker())
    assert [(r["price"], r["qty"], r["buyer"], r["seller"]) for r in rows] == [
        (89_982.0, 0.01, "market_maker", None),
        (90_013.95, 0.01, None, "market_maker"),
    ]
    assert all(r["asset"] == ASSET and r["id"].startswith("P") for r in rows)


def test_a_resting_fill_has_the_side_of_the_real_order():
    rows = maker_rows(filled_market_maker())
    assert [r["side"] for r in rows] == ["sell", "buy"]  # a real seller took our buy, a real buyer our sell


def test_a_round_trip_is_closed_with_its_profit_before_fees():
    m = filled_market_maker()
    (done,) = m.closed["market_maker"]
    assert done["asset"] == ASSET
    assert (done["side"], done["qty"], done["entry_price"], done["exit_price"]) == ("long", 0.01, 89_982.0, 90_013.95)
    assert done["pnl"] == 0.32  # 0.01 BTC times $31.95
    assert all(r["status"] == "closed" for r in maker_rows(m))


def test_positions_for_the_frame():
    m = market()
    m.tick(book(), [trade(1, PRICE)], START + 100)
    m.tick(book(), [trade(2, PRICE - 2_000, 1_000)], START + 200)
    p = m.positions()["market_maker"]
    assert (p["side"], p["qty"], p["entry"]) == ("long", 0.01, 89_982.0)
    assert p["unrealized_pnl"] == 0.18  # marked at the mid, $90,000
    fee = round(89_982 * 0.01 * 0.001, 2)
    assert p["realized_pnl"] == -fee
    assert m.positions()["momentum"]["side"] == "flat"


def test_frame_parts_are_given_once():
    m = filled_market_maker()
    parts = m.frame_parts()
    assert len(parts["trades"]) == m.fills
    assert len(parts["closed_trades"]) == 1 and parts["closed_trades"][0]["agent"] == "market_maker"
    again = m.frame_parts()
    assert (again["trades"], again["closed_ids"], again["closed_trades"]) == ([], [], [])


def test_a_profit_point_a_minute():
    m = market()
    for i in range(1, 1300):
        m.tick(book(), [], START + 100 * i)
    points = m.profit()["agents"]["noise_1"]["points"]
    assert [t for t, _ in points] == [START + 100, START + 100 + PROFIT_EVERY_MS, START + 100 + 2 * PROFIT_EVERY_MS]
    assert m.profit()["now"] == START + 129_900


def sim_frame():
    return {"agents": {name: {"positions": {"SIM": {"side": "flat"}}} for name in IDS}, "trades": [{"id": 1}]}


def test_add_to_frame():
    m = filled_market_maker()
    frame = sim_frame()
    add_to_frame(frame, m.frame_parts())
    assert set(frame["agents"]["market_maker"]["positions"]) == {"SIM", ASSET}
    assert frame["trades"][0] == {"id": 1} and len(frame["trades"]) == 1 + m.fills
    assert len(frame["closed_trades"]) == 1


def test_add_to_frame_with_nothing_new():
    m = market()
    frame = sim_frame()
    add_to_frame(frame, m.frame_parts())
    assert "closed_ids" not in frame and "closed_trades" not in frame


def init():
    done = {"side": "long", "qty": 5, "entry_t": START - 10, "exit_t": START - 5, "pnl": 1.0}
    return {"asset": "SIM", "recent_trades": [{"id": 1, "t": START - 5}], "trade_bars": {"SIM": {}},
            "info": {name: {"closed_trades": [dict(done)]} for name in IDS},
            "profit": {"SIM": {"started": START - 10}}}


def test_add_to_init_without_paper_market():
    message = add_to_init(init(), None)
    assert message["info"]["momentum"]["closed_trades"][0]["asset"] == "SIM"
    assert list(message["profit"]) == ["SIM"]


def test_add_to_init_with_paper_market():
    m = filled_market_maker()
    message = add_to_init(init(), m)
    assert message["recent_trades"][0]["id"] == 1  # the oldest first
    assert len(message["recent_trades"]) == 1 + m.fills
    assets = [t["asset"] for t in message["info"]["market_maker"]["closed_trades"]]
    assert assets == ["SIM", ASSET]
    assert set(message["profit"]) == {"SIM", ASSET}
    assert set(message["profit"][ASSET]["agents"]) == set(IDS)
    rows = message["trade_bars"][ASSET]["1m"]["market_maker"]
    assert sum(row[1] + row[4] for row in rows) == m.fills
