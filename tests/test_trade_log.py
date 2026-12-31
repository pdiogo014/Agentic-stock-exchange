"""Every trade of our agents, kept on disk: one file per market and day."""
import gzip

from src.feed.trade_log import FLUSH_EVERY, TradeLog, read_trade_log
from src.market.live_sim import LiveMarket

DAY = 86_400_000
T = 20_000 * DAY + 1000  # 2024-10-04 00:00:01 UTC

FILL = {"id": 7, "t": T, "asset": "SIM", "price": 10.01, "qty": 3, "side": "buy", "buyer": "momentum", "seller": None,
        "status": "open"}
TRIP = {"agent": "momentum", "asset": "SIM", "side": "long", "qty": 3, "entry_t": T - 5000, "entry_price": 10.0,
        "exit_t": T, "exit_price": 10.01, "pnl": 0.03}


def test_fills_and_round_trips_come_back_as_written(tmp_path):
    log = TradeLog(tmp_path)
    log.write([FILL], [TRIP])
    log.close()
    rows = read_trade_log(tmp_path / "sim" / "2024-10-04.jsonl.gz")
    assert rows == [
        {"k": "fill", "id": 7, "t": T, "price": 10.01, "qty": 3, "side": "buy", "buyer": "momentum", "seller": None},
        {"k": "trip", "agent": "momentum", "side": "long", "qty": 3, "entry_t": T - 5000, "entry_price": 10.0,
         "exit_t": T, "exit_price": 10.01, "pnl": 0.03},
    ]
    assert log.lines == 2


def test_each_market_and_each_day_has_its_own_file(tmp_path):
    log = TradeLog(tmp_path)
    log.write([FILL, {**FILL, "id": "P1", "asset": "BTCUSDT"}, {**FILL, "id": 8, "t": T + DAY}], [])
    log.close()
    files = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*.gz"))
    assert files == ["btcusdt/2024-10-04.jsonl.gz", "sim/2024-10-04.jsonl.gz", "sim/2024-10-05.jsonl.gz"]


def test_a_new_log_adds_to_the_file_of_the_day(tmp_path):
    for trade_id in (1, 2):
        log = TradeLog(tmp_path)
        log.write([{**FILL, "id": trade_id}], [])
        log.close()
    assert [row["id"] for row in read_trade_log(tmp_path / "sim" / "2024-10-04.jsonl.gz")] == [1, 2]


def test_it_reaches_the_disk_after_a_minute_without_closing(tmp_path):
    now = [0.0]
    log = TradeLog(tmp_path, clock=lambda: now[0])
    log.write([FILL], [])
    now[0] = FLUSH_EVERY
    log.write([{**FILL, "id": 8}], [])
    # read while the file is still open for writing: what was flushed is there, the end of the gzip file is not
    assert [row["id"] for row in read_trade_log(tmp_path / "sim" / "2024-10-04.jsonl.gz")] == [7, 8]
    log.close()


def test_a_cut_file_gives_the_lines_that_are_whole(tmp_path):
    log = TradeLog(tmp_path)
    log.write([{**FILL, "id": i} for i in range(200)], [])
    log.close()
    path = tmp_path / "sim" / "2024-10-04.jsonl.gz"
    path.write_bytes(path.read_bytes()[:-20])
    rows = read_trade_log(path)
    assert 0 < len(rows) <= 200
    assert [row["id"] for row in rows] == list(range(len(rows)))


def test_the_frames_of_a_live_market_fill_the_log(tmp_path):
    """The server writes the "trades" and "closed_trades" of every frame: none is lost and none comes twice."""
    market = LiveMarket(seed=1, start_ms=T - 1000)
    log = TradeLog(tmp_path)
    fills = trips = 0
    for i in range(1, 60 * 5 + 1):
        market.advance(T - 1000 + i * 200)
        parts = market.frame_parts()
        log.write(parts["trades"], parts["closed_trades"])
        fills += len(parts["trades"])
        trips += len(parts["closed_trades"])
    log.close()
    rows = read_trade_log(tmp_path / "sim" / "2024-10-04.jsonl.gz")
    assert fills > 0
    assert sum(row["k"] == "fill" for row in rows) == fills == market.next_id - 1
    assert sum(row["k"] == "trip" for row in rows) == trips == sum(book.closed for book in market.books.values())
    with gzip.open(tmp_path / "sim" / "2024-10-04.jsonl.gz", "rt") as f:
        assert '"asset"' not in f.read()


def test_the_server_logs_both_markets_and_the_paper_one_alone(tmp_path):
    """make_frame of the server: the paper trades are written even while the simulated market is not ready."""
    import sys
    sys.path.insert(0, "tools")
    from live_server import make_frame

    from src.feed.live_frame import FrameMaker
    from src.feed.stream import FeedState

    class Paper:
        def frame_parts(self):
            return {"positions": {}, "trades": [{**FILL, "id": "P1", "asset": "BTCUSDT"}],
                    "closed_ids": [], "closed_trades": [{**TRIP, "asset": "BTCUSDT"}]}

    log = TradeLog(tmp_path)
    make_frame(FeedState(), FrameMaker(asset="BTCUSDT"), None, T, Paper(), log)
    market = LiveMarket(seed=1, start_ms=T - 1000)
    for i in range(1, 51):
        market.advance(T - 1000 + i * 200)
    frame = make_frame(FeedState(), FrameMaker(asset="BTCUSDT"), market, T + 9000, None, log)
    log.close()
    assert [row["k"] for row in read_trade_log(tmp_path / "btcusdt" / "2024-10-04.jsonl.gz")] == ["fill", "trip"]
    sim = read_trade_log(tmp_path / "sim" / "2024-10-04.jsonl.gz")
    assert [row["id"] for row in sim if row["k"] == "fill"] == [row["id"] for row in frame["trades"]]
    assert len(frame["trades"]) > 0
