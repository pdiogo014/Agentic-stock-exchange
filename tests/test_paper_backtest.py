"""The backtest: recorded books and Binance's trades through the live PaperMarket."""
import gzip
import json
import zipfile

import pytest

from src.exchange.order import Side
from src.feed.binance import BookTop, FeedTrade
from src.feed.book_file import book_line
from src.paper.backtest import DAY_MS, about, live_rows, rows, run, steps
from src.paper.live import CASH_USD, PROFIT_EVERY_MS
from tools.backtest import main
from tools.paper_result import main as paper_main

PRICE = 9_000_000  # $90,000.00 in cents
START = 1_800_000_000_000
IDS = ["market_maker", "momentum", "mean_reversion", "noise_1"]


def book(centre=PRICE):
    """A real book one cent either side of centre, 1 BTC on each level."""
    return BookTop(1, [(centre - 1, 100_000), (centre - 2, 100_000)], [(centre + 1, 100_000), (centre + 2, 100_000)])


def trade(trade_id, time_ms, price=PRICE):
    return FeedTrade(trade_id, time_ms, price, 100_000, Side.BUY)


# Pairing books and trades


def test_each_book_gets_the_trades_since_the_book_before():
    books = [(START, book()), (START + 100, book())]
    trades = [trade(1, START + 30), trade(2, START + 70)]
    out = list(steps(books, trades))
    assert [(t, [x.trade_id for x in batch]) for t, _, batch in out] == [(START, []), (START + 100, [1, 2])]


def test_a_trade_at_the_time_of_a_book_goes_with_that_book():
    books = [(START, book()), (START + 100, book())]
    out = list(steps(books, [trade(1, START + 100)]))
    assert [len(batch) for _, _, batch in out] == [0, 1]


def test_trades_before_the_first_book_go_with_it():
    out = list(steps([(START, book())], [trade(1, START - 500)]))
    assert [x.trade_id for x in out[0][2]] == [1]


def test_trades_after_the_last_book_are_left_out():
    out = list(steps([(START, book())], [trade(1, START + 1)]))
    assert out[0][2] == []


def test_a_gap_in_the_books_brings_its_trades_with_the_next_book():
    books = [(START, book()), (START + 60_000, book())]
    trades = [trade(i, START + i * 1000) for i in range(1, 6)]
    out = list(steps(books, trades))
    assert [x.trade_id for x in out[1][2]] == [1, 2, 3, 4, 5]


def test_steps_reads_one_at_a_time():
    def books():
        for i in range(3):
            yield START + i * 100, book()

    def trades():
        yield trade(1, START + 50)
        raise AssertionError("read too far")

    first = next(steps(books(), trades()))  # the first book needs no trade after it
    assert first[0] == START


# Running the market


def test_the_market_starts_at_the_first_book_with_both_sides():
    books = [(START, BookTop(1, [], [(PRICE, 1)])), (START + 100, book())]
    market = run(books, [])
    assert market.started == START + 100
    assert market.sim.initial_price == PRICE


def test_no_book_with_both_sides_gives_none():
    assert run([(START, BookTop(1, [], []))], []) is None


def test_the_agents_trade_and_get_filled():
    books = [(START + i * 100, book()) for i in range(200)]
    trades = []
    for i in range(1, 200):  # a real trade far above and one far below every step
        trades.append(trade(2 * i, START + i * 100 - 50, PRICE + 10_000))
        trades.append(trade(2 * i + 1, START + i * 100 - 40, PRICE - 10_000))
    market = run(books, trades)
    assert market.now_ms == START + 199 * 100
    assert market.fills > 0


def test_the_same_seed_gives_the_same_result():
    books = [(START + i * 100, book(PRICE + (i % 7) * 50)) for i in range(300)]
    first = run(books, [], seed=3).summary()
    second = run(books, [], seed=3).summary()
    assert first == second


# Results


def by_agent(market):
    return {row["strategy"]: row for row in rows(market, "2026-12-22")}


def test_results_of_a_market_that_did_nothing():
    market = run([(START, book())], [])
    out = about(market)
    assert out["start_price"] == out["end_price"] == 90_000.0
    assert (out["fills"], out["fees_usd"]) == (0, 0.0)
    assert list(by_agent(market)) == IDS
    for row in by_agent(market).values():
        r = row["trader"]
        assert (r["profit_usd"], r["profit_pct"], r["max_drawdown"], r["btc"], r["trades"]) == (0.0, 0.0, 0.0, 0.0, 0)


def test_results_follow_the_equity():
    books = [(START + i * 100, book()) for i in range(3)]
    market = run(books, [])
    account = market.exchange.accounts.get("momentum")
    account.position += 100_000  # 1 BTC given to it
    account.cash -= 9_000_000 * 100_000  # paid at $90,000
    market.price = PRICE * 11 // 10  # the price rises 10 percent
    row = by_agent(market)["momentum"]["trader"]
    assert row["profit_usd"] == pytest.approx(9_000.0)
    assert row["profit_pct"] == pytest.approx(9.0)
    assert row["btc"] == 1.0


def test_results_use_a_point_a_minute():
    books = [(START + i * 1000, book()) for i in range(3 * PROFIT_EVERY_MS // 1000 + 1)]
    market = run(books, [])
    assert len(market.profit_fine["momentum"]) == 4
    row = by_agent(market)["momentum"]
    assert row["trader"]["profit_usd"] == pytest.approx(market.equity("momentum") - CASH_USD, abs=0.01)
    assert row["hours"] == pytest.approx(0.05)


def test_results_count_every_fill():
    books = [(START + i * 100, book()) for i in range(700)]
    trades = [trade(i, START + i * 100 - 50, PRICE + 10_000 * (-1) ** i) for i in range(1, 700)]
    market = run(books, trades)
    found = by_agent(market).values()
    assert market.fills > 500
    assert sum(row["trader"]["trades"] for row in found) == market.fills
    assert sum(row["trader"]["traded_usd"] for row in found) > 0


# The live paper market


def test_live_rows_are_the_whole_days():
    market = run([(START, book())], [])
    day = START - START % DAY_MS + DAY_MS  # the first midnight after START
    minutes = [(day - 3_600_000 + i * 60_000, 10.0 * i) for i in range(60 * 26)]  # 1 h, 24 h, 1 h
    for name in market.books:
        market.profit_fine[name].clear()
        market.profit_fine[name].extend(minutes)
    out = live_rows(market)
    assert [row["strategy"] for row in out] == IDS
    assert {row["unit"] for row in out} == {"2027-01-16"}
    assert out[0]["trader"]["profit_usd"] == 14_390.0  # 1439 steps of $10
    assert out[0]["hours"] == pytest.approx(1439 / 60)


def test_the_paper_script_writes_the_same_shape(tmp_path):
    market = run([(START, book())], [])
    day = START - START % DAY_MS
    for name in market.books:
        market.profit_fine[name].extend((day + i * 60_000, 0.0) for i in range(1440))
        market.profit_fine[name].popleft()
    market.save(tmp_path / "state.pkl")
    result = paper_main(["--state", str(tmp_path / "state.pkl"), "--out", str(tmp_path)])
    assert result["source"] == "paper"
    path = tmp_path / "paper" / "result.json"
    assert result == json.loads(path.read_text())
    # a day that the state no longer has stays in the file
    old = [{**row, "unit": "2026-01-01"} for row in result["rows"]]
    path.write_text(json.dumps({**result, "rows": old}))
    again = paper_main(["--state", str(tmp_path / "state.pkl"), "--out", str(tmp_path)])
    assert {row["unit"] for row in again["rows"]} == {"2026-01-01", result["rows"][0]["unit"]}


# The script


def write_day(tmp_path, day, start):
    for folder in ("books", "trades"):
        (tmp_path / folder).mkdir(exist_ok=True)
    with gzip.open(tmp_path / "books" / f"{day}.jsonl.gz", "wt") as f:
        for i in range(50):
            f.write(book_line(start + i * 100, book()) + "\n")
    with zipfile.ZipFile(tmp_path / "trades" / f"BTCUSDT-trades-{day}.zip", "w") as z:
        z.writestr(f"BTCUSDT-trades-{day}.csv", f"1,90000.00,0.01000,900.0,{(start + 150) * 1000},True,True\n")


def test_the_script_writes_the_results(tmp_path):
    write_day(tmp_path, "2026-12-22", START)
    write_day(tmp_path, "2026-12-23", START + DAY_MS)
    result = main(["--days", "2026-12-23", "2026-12-22", "--books", str(tmp_path / "books"),
                   "--trades", str(tmp_path / "trades"), "--out", str(tmp_path / "out")])
    saved = json.loads((tmp_path / "out" / "backtest" / "result.json").read_text())
    assert saved == json.loads(json.dumps(result))
    assert (saved["source"], saved["unit"], saved["market"]) == ("backtest", "day", "BTCUSDT")
    assert [p["strategy"] for p in saved["points"]] == IDS
    assert saved["points"][0]["profit_per_hour"]["n"] == 2
    assert saved["differences"] == []
    assert list(saved["config"]["markets"]) == ["2026-12-22", "2026-12-23"]


def test_the_script_stops_without_the_books(tmp_path):
    with pytest.raises(SystemExit):
        main(["--days", "2026-12-22", "--books", str(tmp_path), "--trades", str(tmp_path)])
