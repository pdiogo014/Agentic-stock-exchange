"""Our agents on past days of the real BTCUSDT market.

The live paper market (src/paper/live.py) gets the feed's book and trades every 100 ms.
Here they come from files instead: the books we recorded (src/feed/book_file.py) and the
trades Binance publishes (src/feed/trades_file.py). Each recorded book is one step, with
the trades since the book before it, given to the same PaperMarket.tick as live. There
is no waiting between steps, so a day runs in minutes.
"""
from datetime import UTC, datetime

from src.analysis.metrics import curve_metrics
from src.feed.binance import PRICE_SCALE, QTY_SCALE
from src.paper.live import CASH_PER_USD, CASH_USD, PaperMarket, mid

DAY_MS = 86_400_000
SHORT_MS = 5 * 60_000


def steps(books, trades):
    """Each book with the trades since the book before it, as (time_ms, book, trades).

    books: (time_ms, BookTop) pairs, oldest first. trades: FeedTrades, oldest first. A
    trade goes with the first book at or after its time. Trades after the last book are
    left out. Both are read one at a time, so neither has to fit in memory."""
    trades = iter(trades)
    pending = next(trades, None)
    for time_ms, book in books:
        batch = []
        while pending is not None and pending.time_ms <= time_ms:
            batch.append(pending)
            pending = next(trades, None)
        yield time_ms, book, batch


def run(books, trades, seed=1):
    """Run our agents on books and trades, as steps() pairs them. The market starts at the
    first book with both sides. Returns the PaperMarket at the end, or None if no book
    had both sides."""
    market = None
    for time_ms, book, batch in steps(books, trades):
        if market is None:
            price = mid(book)
            if price is None:
                continue
            market = PaperMarket(price, time_ms, seed=seed)
        market.tick(book, batch, time_ms)
    return market


def curve(market, name):
    """The equity of an agent in dollars, one value a minute and the last one."""
    points = market.profit_coarse[name] + list(market.profit_fine[name])
    return [CASH_USD + p for _, p in points] + [market.equity(name)]


def rows(market, day):
    """One row of the result file (src/experiment/result.py) for each agent. The market
    must have run that day only, so that days are independent."""
    trades = {a.agent_id: 0 for a in market.sim.agents}
    traded = dict.fromkeys(trades, 0.0)
    for trade in market._new:  # every fill, since nobody asked for a frame
        name = trade["buyer"] or trade["seller"]
        trades[name] += 1
        traded[name] += trade["price"] * trade["qty"]
    return [{
        "strategy": name, "condition": "real", "delay_ms": 0,
        "unit": day, "hours": (market.now_ms - market.started) / 3_600_000,
        "trader": {**curve_metrics(curve(market, name)), "trades": trades[name], "traded_usd": round(traded[name], 2),
                   "btc": market.exchange.accounts.get(name).position / QTY_SCALE},
        "rivals": [],
    } for name in trades]


def about(market):
    """The start and end prices, our fills and the fees we paid, in dollars."""
    return {
        "start_ms": market.started,
        "end_ms": market.now_ms,
        "start_price": market.sim.initial_price / PRICE_SCALE,
        "end_price": market.price / PRICE_SCALE,
        "fills": market.fills,
        "fees_usd": round(market.exchange.fees / CASH_PER_USD, 2),
    }


def live_rows(market):
    """The same rows for the live paper market, from its profit curves: one per agent and
    whole UTC day (points from its first to its last minute, up to 5 minutes short). The
    agents carry their positions from day to day. Fills per day are not kept, and the market
    has only the last 7 days minute by minute."""
    out = []
    for name in market.books:
        days = {}
        for t, value in market.profit_fine[name]:
            days.setdefault(t // DAY_MS, []).append((t, CASH_USD + value))
        for day, points in sorted(days.items()):
            if points[0][0] % DAY_MS > SHORT_MS or points[-1][0] % DAY_MS < DAY_MS - SHORT_MS:
                continue
            out.append({
                "strategy": name, "condition": "real", "delay_ms": 0,
                "unit": datetime.fromtimestamp(day * DAY_MS / 1000, UTC).strftime("%Y-%m-%d"),
                "hours": (points[-1][0] - points[0][0]) / 3_600_000,
                "trader": curve_metrics([value for _, value in points]), "rivals": [],
            })
    return out
