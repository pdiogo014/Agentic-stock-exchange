"""The backtest: recorded books and Binance's trades through the live PaperMarket."""
import gzip
import json
import zipfile

import pytest

from src.exchange.order import Side
from src.feed.binance import BookTop, FeedTrade
from src.feed.book_file import book_line
from src.paper.backtest import results, run, steps
from src.paper.live import CASH_USD, PROFIT_EVERY_MS
from tools.backtest import main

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


def test_results_of_a_market_that_did_nothing():
    market = run([(START, book())], [])
    out = results(market)
    assert out["start_price"] == out["end_price"] == 90_000.0
    assert (out["fills"], out["fees_usd"]) == (0, 0.0)
    assert list(out["agents"]) == IDS
    for row in out["agents"].values():
        assert (row["profit_usd"], row["profit_pct"], row["max_drawdown"], row["btc"]) == (0.0, 0.0, 0.0, 0.0)


def test_results_follow_the_equity():
    books = [(START + i * 100, book()) for i in range(3)]
    market = run(books, [])
    account = market.exchange.accounts.get("momentum")
    account.position += 100_000  # 1 BTC given to it
    account.cash -= 9_000_000 * 100_000  # paid at $90,000
    market.price = PRICE * 11 // 10  # the price rises 10 percent
    row = results(market)["agents"]["momentum"]
    assert row["profit_usd"] == pytest.approx(9_000.0)
    assert row["profit_pct"] == pytest.approx(9.0)
    assert row["btc"] == 1.0


def test_results_use_a_point_a_minute():
    books = [(START + i * 1000, book()) for i in range(3 * PROFIT_EVERY_MS // 1000 + 1)]
    market = run(books, [])
    assert len(market.profit_fine["momentum"]) == 4
    assert results(market)["agents"]["momentum"]["profit_usd"] == pytest.approx(
        market.equity("momentum") - CASH_USD, abs=0.01)


# The script


def test_the_script_writes_the_results(tmp_path):
    books_dir = tmp_path / "books"
    books_dir.mkdir()
    with gzip.open(books_dir / "2026-12-22.jsonl.gz", "wt") as f:
        for i in range(50):
            f.write(book_line(START + i * 100, book()) + "\n")
    trades_dir = tmp_path / "trades"
    trades_dir.mkdir()
    with zipfile.ZipFile(trades_dir / "BTCUSDT-trades-2026-12-22.zip", "w") as z:
        z.writestr("BTCUSDT-trades-2026-12-22.csv", f"1,90000.00,0.01000,900.0,{(START + 150) * 1000},True,True\n")
    table = main(["--days", "2026-12-22", "--books", str(books_dir), "--trades", str(trades_dir),
                  "--out", str(tmp_path / "out")])
    saved = json.loads((tmp_path / "out" / "backtest.json").read_text())
    assert saved == json.loads(json.dumps(table))
    assert saved["days"] == ["2026-12-22"]
    assert list(saved["agents"]) == IDS


def test_the_script_stops_without_the_books(tmp_path):
    with pytest.raises(SystemExit):
        main(["--days", "2026-12-22", "--books", str(tmp_path), "--trades", str(tmp_path)])
