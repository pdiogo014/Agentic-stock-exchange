"""The simulated market, live: the phase 3 market run at the speed of the clock, turned
into frames for the site, and saved to disk so it carries on after a restart.

The market is the default one (noise and value traders around a fundamental value)
with our four agents in it. Only trades with one of our agents are kept and shown; the
others move the price and the volume. Times are real epoch milliseconds, so the site
draws the simulated market on the same clock as the real one.

Units: the engine keeps prices in ticks of $0.01 and quantities in shares. Frames are in
dollars and shares, like the rest of the site.
"""
import pickle
from collections import deque
from pathlib import Path

from src.agents.market_maker import MarketMakerAgent
from src.agents.mean_reversion import MeanReversionAgent
from src.agents.momentum import MomentumAgent
from src.agents.noise import NoiseAgent
from src.agents.value import ValueAgent
from src.exchange.exchange import Exchange
from src.market.fundamental import Fundamental
from src.market.scenario import (
    CASH,
    CROWD_ACT,
    CROWD_CASH,
    CROWD_MAX,
    CROWD_TAIL,
    POSITION,
    REGIMES,
    SIGMA,
    START_PRICE,
    VALUE_ERROR,
)
from src.market.simulation import Simulation

ASSET = "SIM"
TICK = 0.01  # dollars per tick
INTERVALS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}
KEEP_BARS = 1000  # candles kept per size, like the real market
KEEP_TRADES = 500  # trades of our agents kept for a page that connects
KEEP_CLOSED = 200  # closed trades kept per agent
LEVELS = 20  # book levels per side in a frame
TAPE = 30  # market trades in a frame
WINDOW_MS = 60_000  # "volume window"
PROFIT_EVERY_MS = 60_000  # one point of each profit curve a minute
PROFIT_FINE_MS = 7 * 86_400_000  # older points are thinned to one an hour
MAX_CATCH_UP_MS = 10_000  # after a longer gap (server down) the clock jumps instead

# our agents: the names the site knows, and how they describe themselves
OURS = {
    "momentum": {
        "label": "Momentum follower", "kind": "rules",
        "description": "Buys when the price has been rising and sells short when it has been falling, betting that the move continues.",
        "looks_for": "A price change over the last seconds that is large compared with recent volatility. It exits when the move fades, when a stop loss is hit, or after a time limit.",
    },
    "mean_reversion": {
        "label": "Mean reversion", "kind": "rules",
        "description": "Buys after a sharp drop and sells short after a sharp rise, betting that the price returns to its recent average.",
        "looks_for": "A price far from its moving average, about one and a half standard deviations. It exits when the price comes back near the average or when a stop loss is hit.",
    },
    "market_maker": {
        "label": "Market maker", "kind": "rules",
        "description": "Keeps buy and sell orders on both sides of the book and earns the spread, trying to stay close to zero inventory.",
        "looks_for": "Fills on both sides. It moves its quotes against its inventory and widens them when volatility rises.",
    },
    "noise_1": {
        "label": "Random trader", "kind": "noise",
        "description": "Trades at random. It is the baseline: an agent that cannot beat it has no edge.",
        "looks_for": "Nothing. Entries and exits are random.",
    },
}


def dollars(ticks):
    """Ticks to dollars, to the cent: 10025 -> 100.25."""
    return round(ticks * TICK, 2)


def build_market(seed, start_ms, n_noise=20, n_value=5):
    """The default market (see scenario.default_market) with our four agents, its clock
    at start_ms. The crowd starts with CROWD_CASH and shares; our agents with cash only, so
    each of them starts with CASH and its profit is its equity less CASH. No recorder:
    the market runs for months and keeps nothing it does not need."""
    fundamental = Fundamental(mean=START_PRICE, kappa=0, sigma=SIGMA, seed=seed + 1000, regimes=REGIMES)
    sim = Simulation(Exchange(taker_fee_bps=1, maker_fee_bps=0), initial_price=START_PRICE, seed=seed, fundamental=fundamental)
    sim.time_ms = start_ms
    for i in range(n_noise):
        noise = NoiseAgent(f"noise{i}", p_act=CROWD_ACT, max_quantity=CROWD_MAX, tail=CROWD_TAIL)
        sim.add_agent(noise, cash=CROWD_CASH, position=POSITION)
    for i in range(n_value):
        value = ValueAgent(f"value{i}", fundamental, p_act=CROWD_ACT, obs_sigma=VALUE_ERROR, max_quantity=CROWD_MAX, tail=CROWD_TAIL)
        sim.add_agent(value, cash=CROWD_CASH, position=POSITION)
    sim.add_agent(MomentumAgent("momentum"), cash=CASH)
    sim.add_agent(MeanReversionAgent("mean_reversion"), cash=CASH)
    sim.add_agent(MarketMakerAgent("market_maker"), cash=CASH)
    sim.add_agent(NoiseAgent("noise_1", p_act=CROWD_ACT), cash=CASH)
    return sim


def bot_of(row):
    """The agent of ours a trade belongs to: the aggressor when both sides are ours,
    else the side that is ours (the same rule as the site)."""
    if row["buyer"] and row["seller"]:
        return row["buyer"] if row["side"] == "buy" else row["seller"]
    return row["buyer"] or row["seller"]


class Book:
    """Average cost book keeping of one of our agents, in dollars: the position, its
    average entry, and the round trip in progress (for the closed trades list)."""

    def __init__(self):
        self.qty = 0
        self.entry = 0.0
        self.opened = 0
        self.peak = 0
        self.trip_pnl = 0.0
        self.closed = 0
        self.open_ids = set()  # ids of the fills that opened or added to the position (a set: looked up on every trade)

    def fill(self, side, qty, price, t, trade_id):
        """Apply one fill. Returns the closed trade when this fill ends a round trip
        (the position goes to zero or flips), else None. side: "buy" or "sell"."""
        signed = qty if side == "buy" else -qty
        before = self.qty
        after = before + signed
        if before == 0 or (before > 0) == (signed > 0):
            if before == 0:
                self.entry, self.opened, self.peak, self.trip_pnl = price, t, abs(after), 0.0
            else:
                self.entry = (abs(before) * self.entry + qty * price) / abs(after)
                self.peak = max(self.peak, abs(after))
            self.qty = after
            self.open_ids.add(trade_id)
            return None
        closing = min(abs(before), qty)
        self.trip_pnl += closing * (price - self.entry) * (1 if before > 0 else -1)
        self.qty = after
        if after != 0 and (after > 0) == (before > 0):
            return None
        done = {
            "side": "long" if before > 0 else "short", "qty": self.peak,
            "entry_t": self.opened, "entry_price": round(self.entry, 2),
            "exit_t": t, "exit_price": price, "pnl": round(self.trip_pnl, 2),
        }
        self.closed += 1
        if after != 0:  # flipped: the rest opens a new trip at this price
            self.entry, self.opened, self.peak, self.trip_pnl = price, t, abs(after), 0.0
            self.open_ids = {trade_id}
        else:
            self.open_ids = set()
        return done

    def unrealized(self, mark):
        return self.qty * (mark - self.entry) if self.qty else 0.0


class LiveMarket:
    """Runs the market up to the clock and makes the frames of the site."""

    def __init__(self, seed=1, start_ms=0):
        self.sim = build_market(seed, start_ms)
        self.books = {name: Book() for name in OURS}
        self.next_id = 1
        self.volume = 0
        self.window = deque()  # (time, quantity) of the last WINDOW_MS
        self.tape = deque(maxlen=TAPE)  # [time, dollars, shares, side], newest last
        self.candles = {key: [] for key in INTERVALS}
        self.trades = deque(maxlen=KEEP_TRADES)  # trades with one of ours, oldest first
        self.closed = {name: deque(maxlen=KEEP_CLOSED) for name in OURS}
        # profit curves, [time, profit] points: one a minute for the last PROFIT_FINE_MS, one an hour before
        self.profit_fine = {name: deque() for name in OURS}
        self.profit_coarse = {name: [] for name in OURS}
        self.started = start_ms
        self._new = []  # since the last frame: trades, closed ids, closed trades
        self._closed_ids = []
        self._closed_new = []
        self._liquidations_seen = 0

    # ---------- running ----------

    def advance(self, now_ms):
        """Run steps until the market clock passes now_ms. After a gap longer than
        MAX_CATCH_UP_MS the clock jumps to now_ms instead of running every step."""
        if now_ms - self.sim.time_ms > MAX_CATCH_UP_MS:
            self.sim.time_ms = now_ms - now_ms % self.sim.step_ms
        while self.sim.time_ms <= now_ms:
            t = self.sim.time_ms
            self.sim.step()
            self._take(t)

    def warm_up(self, now_ms, report=None):
        """Run every step from the market clock up to now_ms as fast as the machine goes,
        with no jump, so a new market starts with a past: candles, trades and profit
        curves. report(time_ms), if given, is called about once per simulated hour.
        Nothing of it goes to a frame."""
        next_report = self.sim.time_ms
        while self.sim.time_ms <= now_ms:
            t = self.sim.time_ms
            self.sim.step()
            self._take(t)
            if len(self._new) > 10_000:  # nobody reads these buffers during the past
                self._new.clear()
                self._closed_ids.clear()
                self._closed_new.clear()
            if report is not None and t >= next_report:
                report(t)
                next_report = t + 3_600_000
        self._new, self._closed_ids, self._closed_new = [], [], []

    def _take(self, t):
        """Read the trades of the step that ran at time t, then forget the events, so the
        memory does not grow."""
        trades = [trade for event in self.sim.events for trade in event.trades]
        liquidations = self.sim.exchange.liquidations
        trades += liquidations[self._liquidations_seen:]
        self.sim.events.clear()
        liquidations.clear()
        self._liquidations_seen = 0
        for trade in trades:
            self._trade(trade, t)
        if self.sim.exchange.last_price is not None:
            self._candle(t, dollars(self.sim.exchange.last_price), 0)
        last = self.profit_fine["momentum"]
        if not last or t - last[-1][0] >= PROFIT_EVERY_MS:
            self._profit_point(t)

    def _trade(self, trade, t):
        # the incoming order has the higher id: it is the aggressor
        side = "buy" if trade.buy_order_id > trade.sell_order_id else "sell"
        price = dollars(trade.price)
        self.volume += trade.quantity
        self.window.append((t, trade.quantity))
        self.tape.append([t, price, trade.quantity, side])
        self._candle(t, price, trade.quantity)
        buyer = trade.buyer_id if trade.buyer_id in OURS else None
        seller = trade.seller_id if trade.seller_id in OURS else None
        if buyer is None and seller is None:
            return
        trade_id = self.next_id
        self.next_id += 1
        for name, own_side in ((buyer, "buy"), (seller, "sell")):
            if name is None:
                continue
            done = self.books[name].fill(own_side, trade.quantity, price, t, trade_id)
            if done is not None:
                self.closed[name].append(done)
                self._closed_new.append({"agent": name, "asset": ASSET, **done})
                self._closed_ids.extend(self._close_rows(name))
        row = {"id": trade_id, "t": t, "asset": ASSET, "price": price, "qty": trade.quantity, "side": side,
               "buyer": buyer, "seller": seller}
        # open while the bot of the trade still holds the position this fill opened or added to
        row["status"] = "open" if trade_id in self.books[bot_of(row)].open_ids else "closed"
        self.trades.append(row)
        self._new.append(row)

    def _close_rows(self, name):
        """A round trip of `name` ended: its trades still marked open are closed now.
        Returns their ids."""
        ids = []
        for row in self.trades:
            if row["status"] == "open" and bot_of(row) == name:
                row["status"] = "closed"
                ids.append(row["id"])
        return ids

    def _candle(self, t, price, qty):
        """Add a price (and the quantity traded at it) to the open candle of every size."""
        for key, size in INTERVALS.items():
            rows = self.candles[key]
            start = t - t % size
            if rows and rows[-1][0] == start:
                bar = rows[-1]
                bar[2] = max(bar[2], price)
                bar[3] = min(bar[3], price)
                bar[4] = price
                bar[5] += qty
            else:
                open_ = rows[-1][4] if rows else price
                rows.append([start, open_, max(open_, price), min(open_, price), price, qty])
                if len(rows) > KEEP_BARS:
                    del rows[: len(rows) - KEEP_BARS]

    def mark(self):
        """The price positions are valued at: the mid, or the last price if a side is empty."""
        ex = self.sim.exchange
        bid, ask = ex.book.best_bid(), ex.book.best_ask()
        if bid is not None and ask is not None:
            return (bid + ask) / 2 * TICK
        last = ex.last_price if ex.last_price is not None else START_PRICE
        return dollars(last)

    def _profit_point(self, t):
        mark = self.mark()
        for name in OURS:
            fine = self.profit_fine[name]
            coarse = self.profit_coarse[name]
            fine.append([t, round(self._equity(name, mark) - dollars(CASH), 2)])
            while fine[0][0] < t - PROFIT_FINE_MS:
                old = fine.popleft()
                if not coarse or old[0] - coarse[-1][0] >= 3_600_000:
                    coarse.append(old)

    def profit_points(self, name):
        """The profit curve of one agent, oldest first."""
        return self.profit_coarse[name] + list(self.profit_fine[name])

    def _equity(self, name, mark):
        account = self.sim.exchange.accounts.get(name)
        return dollars(account.cash) + account.position * mark

    # ---------- what the site gets ----------

    def asset(self):
        """The SIM part of a frame."""
        ex = self.sim.exchange
        book = ex.book
        last = dollars(ex.last_price if ex.last_price is not None else START_PRICE)
        bid, ask = book.best_bid(), book.best_ask()
        t = self.sim.time_ms
        while self.window and self.window[0][0] < t - WINDOW_MS:
            self.window.popleft()
        return {
            "last": last,
            "best_bid": dollars(bid) if bid is not None else last,
            "best_ask": dollars(ask) if ask is not None else last,
            "volume_total": self.volume,
            "volume_window": sum(q for _, q in self.window),
            "book": {
                "bids": [[dollars(p), sum(o.quantity for o in book.bids[p])] for p in sorted(book.bids, reverse=True)[:LEVELS]],
                "asks": [[dollars(p), sum(o.quantity for o in book.asks[p])] for p in sorted(book.asks)[:LEVELS]],
            },
            "tape": [list(row) for row in reversed(self.tape)],
        }

    def agents(self):
        """Each of our agents: capital, cash, equity, profit and its position."""
        mark = self.mark()
        out = {}
        for name in OURS:
            account = self.sim.exchange.accounts.get(name)
            b = self.books[name]
            equity = self._equity(name, mark)
            profit = equity - dollars(CASH)
            unrealized = b.unrealized(mark)
            out[name] = {
                "initial_capital": dollars(CASH), "cash": dollars(account.cash), "equity": round(equity, 2),
                "profit": round(profit, 2), "trades": b.closed,
                "positions": {ASSET: {
                    "side": "flat" if b.qty == 0 else ("long" if b.qty > 0 else "short"),
                    "qty": abs(b.qty), "entry": round(b.entry, 2) if b.qty else None,
                    "unrealized_pnl": round(unrealized, 2),
                    # fees are in the profit but not in the average cost, so they go here
                    "realized_pnl": round(profit - unrealized, 2),
                }},
            }
        return out

    def frame_parts(self):
        """What changed since the last call: the SIM asset, the agents, the new trades of
        our agents, the ids of trades that are now closed, and the closed round trips."""
        parts = {
            "asset": self.asset(), "agents": self.agents(), "trades": self._new,
            "closed_ids": self._closed_ids, "closed_trades": self._closed_new,
        }
        self._new, self._closed_ids, self._closed_new = [], [], []
        return parts

    def init_message(self):
        """Everything a page needs when it connects: candles, the trades kept, the agents
        and their closed trades, and the profit curves."""
        return {
            "type": "init",
            "asset": ASSET,
            "candles": self.candles,
            "recent_trades": list(self.trades),
            "info": {name: {**OURS[name], "closed_trades": list(self.closed[name])} for name in OURS},
            "profit": {ASSET: {
                "started": self.started, "now": self.sim.time_ms,
                "agents": {name: {"started": self.started, "points": self.profit_points(name) or [[self.started, 0.0]]} for name in OURS},
            }},
        }

    # ---------- disk ----------

    def save(self, path):
        """Write the whole market to path, through a temporary file, so a crash while
        writing never leaves half a file."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("wb") as f:
            pickle.dump(self, f)
        tmp.replace(path)

    @staticmethod
    def load(path):
        """The market saved at path, or None if there is none. Only files this program
        wrote: pickle runs code from the file."""
        path = Path(path)
        if not path.exists():
            return None
        with path.open("rb") as f:
            market = pickle.load(f)
        for book in market.books.values():  # files saved before open_ids became a set
            book.open_ids = set(book.open_ids)
        fundamental = market.sim.fundamental
        if not hasattr(fundamental, "regimes"):  # files saved before the calm and agitated periods
            fundamental.regimes = ()
            fundamental.moods = []
        return market
