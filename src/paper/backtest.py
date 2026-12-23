"""Our agents on past days of the real BTCUSDT market.

The live paper market (src/paper/live.py) gets the feed's book and trades every 100 ms.
Here they come from files instead: the books we recorded (src/feed/book_file.py) and the
trades Binance publishes (src/feed/trades_file.py). Each recorded book is one step, with
the trades since the book before it, given to the same PaperMarket.tick as live. There
is no waiting between steps, so a day runs in minutes.
"""
from src.analysis.metrics import max_drawdown, profit_pct, sharpe, simple_returns, sortino, win_rate
from src.feed.binance import PRICE_SCALE, QTY_SCALE
from src.paper.live import CASH_PER_USD, CASH_USD, PaperMarket, mid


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


def results(market):
    """What each agent did, for a table: profit in dollars and percent, the largest fall
    from a peak, sharpe, sortino and win rate of the returns from one minute to the next,
    and the BTC it holds at the end. Plus the start and end prices, our fills and the fees
    we paid, in dollars."""
    agents = {}
    for agent in market.sim.agents:
        name = agent.agent_id
        points = market.profit_coarse[name] + list(market.profit_fine[name])
        values = [CASH_USD + p for _, p in points] + [market.equity(name)]
        rets = simple_returns(values)
        agents[name] = {
            "profit_usd": round(market.equity(name) - CASH_USD, 2),
            "profit_pct": profit_pct(values),
            "max_drawdown": max_drawdown(values),
            "sharpe": sharpe(rets),
            "sortino": sortino(rets),
            "win_rate": win_rate(rets),
            "btc": market.exchange.accounts.get(name).position / QTY_SCALE,
        }
    return {
        "start_ms": market.started,
        "end_ms": market.now_ms,
        "start_price": market.sim.initial_price / PRICE_SCALE,
        "end_price": market.price / PRICE_SCALE,
        "fills": market.fills,
        "fees_usd": round(market.exchange.fees / CASH_PER_USD, 2),
        "agents": agents,
    }
