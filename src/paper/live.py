"""Our four agents paper trading the real BTCUSDT market, live, and never stopping.

The server calls tick() every 100 ms with the feed's last book and last trades. First
the real trades that are new since the last tick fill our resting orders, then the
agents see the new book and act once. The market is saved to disk, and carries on from
there when the server starts again. Times are real epoch milliseconds.
"""
import pickle
from pathlib import Path

from src.feed.binance import PRICE_SCALE, QTY_SCALE
from src.market.simulation import Simulation
from src.paper.agents import make_agents, rescale
from src.paper.exchange import PaperExchange

CASH_USD = 100_000  # each agent starts with this, and no BTC
RESCALE_MS = 3_600_000  # the settings follow the price once an hour
CASH_PER_USD = PRICE_SCALE * QTY_SCALE  # cash is cents times units of 0.00001 BTC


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
        once on book. Every hour the agents' settings are set again for the price."""
        for trade in self.new_trades(trades):
            self.fills += len(self.exchange.on_trade(trade.price, trade.quantity))
        if book is None:
            return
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
            self.fills += len(event.trades)
        self.sim.events.clear()  # the market runs for months: keep no log

    def equity(self, agent_id):
        """The agent's cash plus its BTC at the real mid, in dollars."""
        account = self.exchange.accounts.get(agent_id)
        return (account.cash + account.position * self.price) / CASH_PER_USD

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
            return pickle.load(f)
