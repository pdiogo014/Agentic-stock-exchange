"""Our four agents paper trading the real BTCUSDT market, live, and never stopping.

The server calls tick() every 100 ms with the feed's last book and last trades. First
the real trades that are new since the last tick fill our resting orders, then the
agents see the new book and act once. The market is saved to disk, and carries on from
there when the server starts again. Times are real epoch milliseconds.

For the site it keeps what the simulated market keeps (src/market/live_sim.py), in the
same shapes and under the same agent names, so the site shows each agent in both
markets: the positions, the trades, the closed round trips and the profit curves.
Prices there are in dollars and quantities in BTC.
"""
import pickle
from collections import deque
from pathlib import Path

from src.feed.binance import PRICE_SCALE, QTY_SCALE
from src.market.live_sim import INTERVALS, Book
from src.market.simulation import Simulation
from src.market.trade_bars import TradeBars
from src.paper.agents import make_agents, rescale
from src.paper.exchange import MARKET, PaperExchange

ASSET = "BTCUSDT"
CASH_USD = 100_000  # each agent starts with this, and no BTC
RESCALE_MS = 3_600_000  # the settings follow the price once an hour
CASH_PER_USD = PRICE_SCALE * QTY_SCALE  # cash is cents times units of 0.00001 BTC
KEEP_TRADES = 500  # trades of our agents kept for a page that connects
KEEP_CLOSED = 200  # closed round trips kept per agent
PROFIT_EVERY_MS = 60_000  # one point of each profit curve a minute
PROFIT_FINE_MS = 7 * 86_400_000  # older points are thinned to one an hour


def mid(book):
    """The middle of the real best bid and ask, in cents. None if a side is empty."""
    bid = book.best_bid()
    ask = book.best_ask()
    if bid is None or ask is None:
        return None
    return (bid + ask) // 2


class PaperMarket:
    """A Simulation of our four agents on a PaperExchange, fed by the real market."""

    def __init__(self, price, now_ms, seed=1):
        """price: the real mid now, in cents. The agents are set for it."""
        self.exchange = PaperExchange()
        self.sim = Simulation(self.exchange, initial_price=price, seed=seed)
        self.sim.time_ms = now_ms
        for agent in make_agents(price):
            self.sim.add_agent(agent, CASH_USD * CASH_PER_USD)
        self.price = price
        self.scaled_ms = now_ms
        self.last_trade_id = None
        self.fills = 0
        self.started = now_ms
        self.now_ms = now_ms
        names = [a.agent_id for a in self.sim.agents]
        self.books = {name: Book() for name in names}  # Book counts units of 0.00001 BTC and dollars
        self.next_id = 1
        self.trades = deque(maxlen=KEEP_TRADES)  # rows for the site, oldest first
        self.trade_bars = TradeBars(INTERVALS)
        self.closed = {name: deque(maxlen=KEEP_CLOSED) for name in names}
        self.profit_fine = {name: deque() for name in names}
        self.profit_coarse = {name: [] for name in names}
        self._new = []  # since the last frame: trades, closed ids, closed round trips
        self._closed_ids = []
        self._closed_new = []

    def new_trades(self, trades):
        """The trades newer than the last one seen, oldest first. On the first call none:
        those trades happened before the agents had any orders."""
        if not trades:
            return []
        if self.last_trade_id is None:
            self.last_trade_id = trades[-1].trade_id
            return []
        new = [t for t in trades if t.trade_id > self.last_trade_id]
        if new:
            self.last_trade_id = new[-1].trade_id
        return new

    def tick(self, book, trades, now_ms):
        """One step: the new real trades fill our resting orders, then the agents act
        once on book. Every hour the agents' settings are set again for the price, and
        every minute each profit curve gets a point."""
        for trade in self.new_trades(trades):
            for fill in self.exchange.on_trade(trade.price, trade.quantity):
                self._record(fill, now_ms, taker=False)
        if book is None:
            return
        self.now_ms = now_ms
        self.exchange.on_book(book)
        price = mid(book)
        if price is not None:
            self.price = price
        if now_ms - self.scaled_ms >= RESCALE_MS:
            rescale(self.sim.agents, self.price)
            self.scaled_ms = now_ms
        self.sim.time_ms = now_ms
        self.sim.step()
        for event in self.sim.events:
            for fill in event.trades:
                self._record(fill, now_ms, taker=True)
        for fill in self.exchange.liquidations:  # forced buy ins are market orders too
            self._record(fill, now_ms, taker=True)
        self.sim.events.clear()  # the market runs for months: keep no log
        self.exchange.liquidations.clear()
        last = self.profit_fine[self.sim.agents[0].agent_id]
        if not last or now_ms - last[-1][0] >= PROFIT_EVERY_MS:
            self._profit_point(now_ms)

    def _record(self, fill, t, taker):
        """Keep one fill of ours for the site. taker: our order crossed the spread, so the
        trade's side is ours; else a real order took ours and the side is the other."""
        ours_bought = fill.buyer_id != MARKET
        name = fill.buyer_id if ours_bought else fill.seller_id
        own_side = "buy" if ours_bought else "sell"
        other_side = "sell" if ours_bought else "buy"
        price = fill.price / PRICE_SCALE
        trade_id = f"P{self.next_id}"  # a letter, so the ids never meet those of the simulated market
        self.next_id += 1
        self.fills += 1
        book = self.books[name]
        done = book.fill(own_side, fill.quantity, price, t, trade_id)
        if done is not None:
            done = {**done, "asset": ASSET, "qty": done["qty"] / QTY_SCALE, "pnl": round(done["pnl"] / QTY_SCALE, 2)}
            self.closed[name].append(done)
            self._closed_new.append({"agent": name, **done})
            self._closed_ids.extend(self._close_rows(name))
        row = {"id": trade_id, "t": t, "asset": ASSET, "price": price, "qty": fill.quantity / QTY_SCALE,
               "side": own_side if taker else other_side,
               "buyer": name if ours_bought else None, "seller": None if ours_bought else name,
               "status": "open" if trade_id in book.open_ids else "closed"}
        self.trades.append(row)
        self.trade_bars.add_rows([row])
        self._new.append(row)

    def _close_rows(self, name):
        """A round trip of name ended: its trades still marked open are closed now.
        Returns their ids."""
        ids = []
        for row in self.trades:
            if row["status"] == "open" and name in (row["buyer"], row["seller"]):
                row["status"] = "closed"
                ids.append(row["id"])
        return ids

    def _profit_point(self, t):
        for name in self.books:
            fine = self.profit_fine[name]
            coarse = self.profit_coarse[name]
            fine.append([t, round(self.equity(name) - CASH_USD, 2)])
            while fine[0][0] < t - PROFIT_FINE_MS:
                old = fine.popleft()
                if not coarse or old[0] - coarse[-1][0] >= 3_600_000:
                    coarse.append(old)

    def equity(self, agent_id):
        """The agent's cash plus its BTC at the real mid, in dollars."""
        account = self.exchange.accounts.get(agent_id)
        return (account.cash + account.position * self.price) / CASH_PER_USD

    def positions(self):
        """Each agent's BTCUSDT position for a frame: as in the simulated market, with the
        fees in the realized profit."""
        mark = self.price / PRICE_SCALE
        out = {}
        for name, b in self.books.items():
            unrealized = b.unrealized(mark) / QTY_SCALE
            profit = self.equity(name) - CASH_USD
            out[name] = {
                "side": "flat" if b.qty == 0 else ("long" if b.qty > 0 else "short"),
                "qty": abs(b.qty) / QTY_SCALE, "entry": round(b.entry, 2) if b.qty else None,
                "unrealized_pnl": round(unrealized, 2), "realized_pnl": round(profit - unrealized, 2),
            }
        return out

    def profit(self):
        """The profit curves for a page that connects, as the simulated market sends them."""
        agents = {}
        for name in self.books:
            points = self.profit_coarse[name] + list(self.profit_fine[name])
            agents[name] = {"started": self.started, "points": points or [[self.started, 0.0]]}
        return {"started": self.started, "now": self.now_ms, "agents": agents}

    def frame_parts(self):
        """What changed since the last call: the positions, the new trades, the ids of the
        trades now closed, and the closed round trips."""
        parts = {"positions": self.positions(), "trades": self._new,
                 "closed_ids": self._closed_ids, "closed_trades": self._closed_new}
        self._new, self._closed_ids, self._closed_new = [], [], []
        return parts

    def summary(self):
        """Each agent's equity in dollars, to the cent, and our fills so far."""
        equities = {a.agent_id: round(self.equity(a.agent_id), 2) for a in self.sim.agents}
        return {"equity": equities, "fills": self.fills}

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
        if not hasattr(market, "trade_bars"):  # files saved before the rows of each candle
            market.trade_bars = TradeBars(INTERVALS)
            market.trade_bars.add_rows(market.trades)
        return market


def add_to_frame(frame, parts):
    """Put the paper market's frame_parts() into a frame of the simulated market: each
    agent gets a BTCUSDT position, and the trades and closed round trips are added."""
    for name, position in parts["positions"].items():
        if name in frame["agents"]:
            frame["agents"][name]["positions"][ASSET] = position
    frame["trades"] = frame["trades"] + parts["trades"]
    closed_ids = frame.get("closed_ids", []) + parts["closed_ids"]
    if closed_ids:
        frame["closed_ids"] = closed_ids
    closed_trades = frame.get("closed_trades", []) + parts["closed_trades"]
    if closed_trades:
        frame["closed_trades"] = closed_trades


def add_to_init(message, paper):
    """The init message of the simulated market with the paper market in it: its trades,
    their rows for each candle, each agent's closed round trips, and its profit curves. paper may be None. The
    simulated market's round trips get their asset too, so the site can tell them apart."""
    asset = message["asset"]
    for info in message["info"].values():
        info["closed_trades"] = [{"asset": asset, **t} for t in info["closed_trades"]]
    if paper is None:
        return message
    message["recent_trades"] = sorted(message["recent_trades"] + list(paper.trades), key=lambda row: row["t"])
    for name, info in message["info"].items():
        if name in paper.closed:
            info["closed_trades"] = sorted(info["closed_trades"] + list(paper.closed[name]), key=lambda t: t["exit_t"])
    message["profit"][ASSET] = paper.profit()
    message["trade_bars"][ASSET] = paper.trade_bars.message()
    return message
