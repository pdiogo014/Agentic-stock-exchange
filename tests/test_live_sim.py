"""The simulated market, live: run at the speed of the clock, turned into frames, saved.

The market runs in steps of 100 ms of real time. advance(now) runs the steps up to now.
Only trades with one of our four agents are kept; every trade counts in the price,
the candles, the volume and the tape. Times are real epoch milliseconds.
"""
import json

import pytest

from src.agents.base import Submit
from src.exchange.order import Side
from src.market.live_sim import (
    INTERVALS,
    KEEP_BARS,
    KEEP_TRADES,
    OURS,
    PROFIT_FINE_MS,
    TAPE,
    Book,
    LiveMarket,
    bot_of,
    build_market,
    dollars,
)
from src.market.scenario import CASH, CROWD_CASH, POSITION

START = 1_800_000_000_000  # an epoch time in ms, a multiple of 100


def run(market, seconds):
    """Advance like the server does: a frame every 200 ms."""
    t = market.sim.time_ms
    for i in range(1, seconds * 5 + 1):
        market.advance(t + i * 200)


@pytest.fixture(scope="module")
def busy():
    """A market after one minute, shared by the tests that only read it."""
    m = LiveMarket(seed=1, start_ms=START)
    run(m, 60)
    return m


# The market


def test_our_agents_start_with_cash_only():
    sim = build_market(1, START)
    for name in OURS:
        account = sim.exchange.accounts.get(name)
        assert account.cash == CASH
        assert account.position == 0


def test_the_crowd_starts_with_more_cash_and_shares():
    sim = build_market(1, START)
    crowd = [a.agent_id for a in sim.agents if a.agent_id not in OURS]
    assert len(crowd) == 35
    for agent_id in crowd:
        account = sim.exchange.accounts.get(agent_id)
        assert account.cash == CROWD_CASH
        assert account.position == POSITION


def test_value_agents_can_buy_after_spending_what_used_to_be_all_their_cash():
    # with CASH each, they had spent it all on shares and had nothing left after about 8
    # hours: every buy was refused and the price fell away from the fundamental
    sim = build_market(1, START)
    for i in range(5):
        account = sim.exchange.accounts.get(f"value{i}")
        account.cash -= CASH
        account.position += 10_000
    buys = []
    for _ in range(1_000):
        sim.step()
        for e in sim.events:
            if e.agent_id.startswith("value") and isinstance(e.action, Submit) and e.action.side == Side.BUY:
                buys.append(e.accepted)
        sim.events.clear()
    assert len(buys) > 100
    assert all(buys)


def test_clock_starts_at_start_ms():
    assert build_market(1, START).time_ms == START


def test_advance_runs_until_the_clock_passes_now():
    m = LiveMarket(seed=1, start_ms=START)
    m.advance(START + 1000)
    assert m.sim.time_ms == START + 1100  # steps at START, START + 100, ... START + 1000


def test_a_long_gap_jumps_the_clock():
    m = LiveMarket(seed=1, start_ms=START)
    m.advance(START + 3_600_000)
    assert m.sim.time_ms == START + 3_600_100


def test_events_are_forgotten_after_each_step(busy):
    assert busy.sim.events == []
    assert busy.sim.exchange.liquidations == []


# Book keeping of one agent


def test_bot_of_is_the_aggressor_when_both_are_ours():
    assert bot_of({"buyer": "momentum", "seller": "noise_1", "side": "sell"}) == "noise_1"
    assert bot_of({"buyer": None, "seller": "noise_1", "side": "buy"}) == "noise_1"


def test_fill_opens_and_adds_at_the_average_price():
    b = Book()
    assert b.fill("buy", 10, 100.0, 1, 1) is None
    assert b.fill("buy", 30, 104.0, 2, 2) is None
    assert b.qty == 40
    assert b.entry == pytest.approx(103.0)
    assert b.open_ids == {1, 2}


def test_partial_close_closes_no_trade():
    b = Book()
    b.fill("buy", 10, 100.0, 1, 1)
    assert b.fill("sell", 4, 101.0, 2, 2) is None
    assert b.qty == 6


def test_close_returns_the_round_trip():
    b = Book()
    b.fill("sell", 10, 100.0, 1, 1)
    b.fill("sell", 10, 102.0, 2, 2)
    done = b.fill("buy", 20, 99.0, 5, 3)
    assert done == {"side": "short", "qty": 20, "entry_t": 1, "entry_price": 101.0, "exit_t": 5, "exit_price": 99.0, "pnl": 40.0}
    assert b.qty == 0
    assert b.closed == 1
    assert b.open_ids == set()


def test_flip_closes_and_opens_the_rest():
    b = Book()
    b.fill("buy", 10, 100.0, 1, 1)
    done = b.fill("sell", 15, 103.0, 2, 2)
    assert done["pnl"] == 30.0
    assert b.qty == -5
    assert b.entry == 103.0
    assert b.open_ids == {2}


# Frames


def test_asset_has_the_page_format(busy):
    a = busy.asset()
    assert set(a) == {"last", "best_bid", "best_ask", "volume_total", "volume_window", "book", "tape"}
    assert a["best_bid"] < a["best_ask"]
    assert a["book"]["bids"][0][0] == a["best_bid"]
    assert a["book"]["asks"][0][0] == a["best_ask"]


def test_tape_is_newest_first_and_short(busy):
    tape = busy.asset()["tape"]
    assert len(tape) == TAPE
    assert [row[0] for row in tape] == sorted((row[0] for row in tape), reverse=True)
    assert {row[3] for row in tape} <= {"buy", "sell"}


def test_profit_is_equity_less_the_starting_cash_and_adds_up(busy):
    for name, ag in busy.agents().items():
        assert ag["initial_capital"] == 100_000
        assert ag["profit"] == pytest.approx(ag["equity"] - ag["initial_capital"], abs=0.01)
        p = ag["positions"]["SIM"]
        assert p["realized_pnl"] + p["unrealized_pnl"] == pytest.approx(ag["profit"], abs=0.02), name


def test_position_matches_the_exchange(busy):
    for name, ag in busy.agents().items():
        p = ag["positions"]["SIM"]
        signed = p["qty"] if p["side"] == "long" else -p["qty"]
        assert signed == busy.sim.exchange.accounts.get(name).position


def test_frame_parts_only_once():
    m = LiveMarket(seed=1, start_ms=START)
    run(m, 20)
    first = m.frame_parts()
    assert first["trades"], "no trades with our agents in 20 s"
    assert all(t["buyer"] in OURS or t["seller"] in OURS for t in first["trades"])
    second = m.frame_parts()
    assert second["trades"] == []
    assert second["closed_ids"] == []
    assert second["closed_trades"] == []


def test_frames_are_json(busy):
    json.dumps(busy.frame_parts())
    json.dumps(busy.init_message())


# Candles


def test_candles_follow_the_trades(busy):
    for key, size in INTERVALS.items():
        for t, o, h, low, c, v in busy.candles[key]:
            assert t % size == 0
            assert low <= min(o, c) <= max(o, c) <= h
            assert v >= 0
    assert sum(bar[5] for bar in busy.candles["1m"]) == busy.volume


def test_candles_keep_only_the_last_bars():
    m = LiveMarket(seed=1, start_ms=START)
    for i in range(KEEP_BARS + 5):
        m._candle(START + i * 60_000, 100.0, 1)
    assert len(m.candles["1m"]) == KEEP_BARS
    assert m.candles["1m"][-1][0] == START + (KEEP_BARS + 4) * 60_000


# Profit curves


def test_profit_points_are_thinned_after_a_week():
    m = LiveMarket(seed=1, start_ms=START)
    days = 9
    for i in range(days * 24 * 60):
        m._profit_point(START + i * 60_000)
    points = m.profit_points("momentum")
    now = START + (days * 24 * 60 - 1) * 60_000
    old = [p for p in points if p[0] < now - PROFIT_FINE_MS]
    assert len(old) == 2 * 24  # two days, one point an hour
    assert len(points) - len(old) == 7 * 24 * 60 + 1


def test_init_message(busy):
    msg = busy.init_message()
    assert msg["type"] == "init"
    assert set(msg["info"]) == set(OURS)
    assert set(msg["candles"]) == set(INTERVALS)
    curves = msg["profit"]["SIM"]["agents"]
    assert set(curves) == set(OURS)
    assert all(curve["points"] for curve in curves.values())
    assert set(msg["trade_bars"]["SIM"]) == set(INTERVALS)
    assert msg["trade_bars"]["SIM"]["1m"]  # some of our agents traded


# Disk


def test_save_and_load_carries_on_the_same(tmp_path):
    a = LiveMarket(seed=3, start_ms=START)
    run(a, 10)
    a.save(tmp_path / "state.pkl")
    b = LiveMarket.load(tmp_path / "state.pkl")
    run(a, 10)
    run(b, 10)
    assert a.asset() == b.asset()
    assert a.agents() == b.agents()


def test_a_file_saved_before_the_trade_bars_gets_them_from_the_trades_kept(tmp_path, busy):
    rows = busy.trade_bars.message()
    path = tmp_path / "state.pkl"
    busy.save(path)
    old = LiveMarket.load(path)
    del old.trade_bars
    old.save(path)
    back = LiveMarket.load(path)
    assert len(busy.trades) == KEEP_TRADES or back.trade_bars.message() == rows
    run(back, 1)


def test_a_file_saved_before_the_regimes_still_runs(tmp_path):
    a = LiveMarket(seed=3, start_ms=START)
    del a.sim.fundamental.regimes
    del a.sim.fundamental.moods
    a.save(tmp_path / "state.pkl")
    b = LiveMarket.load(tmp_path / "state.pkl")
    run(b, 1)
    assert b.sim.fundamental.regimes == ()


def test_load_without_a_file_is_none(tmp_path):
    assert LiveMarket.load(tmp_path / "nothing.pkl") is None


def test_a_file_saved_with_the_old_tick_is_refused_and_kept(tmp_path):
    # read with the new tick, a price of $1,000.00 would show as $10.0000
    m = LiveMarket(seed=3, start_ms=START)
    del m.ticks_per_dollar
    m.save(tmp_path / "state.pkl")
    before = (tmp_path / "state.pkl").read_bytes()
    with pytest.raises(ValueError, match="tick size"):
        LiveMarket.load(tmp_path / "state.pkl")
    assert (tmp_path / "state.pkl").read_bytes() == before


def test_prices_keep_four_decimals():
    assert dollars(100_001) == 10.0001


# A past for a new market


def test_warm_up_runs_every_step_without_jumping():
    m = LiveMarket(seed=1, start_ms=START)
    m.warm_up(START + 120_000)
    assert m.sim.time_ms == START + 120_100
    assert len(m.candles["1m"]) == 3  # the minutes starting at START, START + 1 min and START + 2 min
    assert len(m.profit_points("momentum")) == 3


def test_warm_up_sends_nothing_to_a_frame():
    m = LiveMarket(seed=1, start_ms=START)
    m.warm_up(START + 60_000)
    parts = m.frame_parts()
    assert parts["trades"] == []
    assert parts["closed_trades"] == []
    assert m.trades, "the trades are kept for a page that connects"


def test_warm_up_reports_once_per_simulated_hour():
    m = LiveMarket(seed=1, start_ms=START)
    seen = []
    m.warm_up(START + 3_600_000, report=seen.append)
    assert seen == [START, START + 3_600_000]


def test_load_turns_old_open_id_lists_into_sets(tmp_path):
    m = LiveMarket(seed=1, start_ms=START)
    m.advance(START + 30_000)
    for book in m.books.values():
        book.open_ids = sorted(book.open_ids)  # as files saved by the first version
    m.save(tmp_path / "s.pkl")
    back = LiveMarket.load(tmp_path / "s.pkl")
    assert all(isinstance(b.open_ids, set) for b in back.books.values())
