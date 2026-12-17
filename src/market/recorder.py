"""The recorder: one snapshot of the market at the end of every step, in engine units."""
import json
from dataclasses import asdict, dataclass

from src.agents.base import Submit
from src.exchange.trade import Trade


@dataclass(frozen=True)
class Snapshot:
    """The market at the end of one step. Prices and cash in ticks.

    fundamental: the value the agents saw in this step, None without a fundamental.
    trades: trades made by the agents' orders in this step.
    liquidations: forced buy ins made in this step.
    refused: orders the exchange refused in this step.
    cash, positions: each agent's account at the end of the step.
    """

    time_ms: int
    last_price: int | None
    best_bid: int | None
    best_ask: int | None
    fundamental: int | None
    trades: list[Trade]
    liquidations: list[Trade]
    refused: int
    cash: dict[str, int]
    positions: dict[str, int]


class Recorder:
    """Keeps one Snapshot per step. The simulation calls record() before its clock moves."""

    def __init__(self):
        """Start empty. The counters say how much of the events and liquidations is
        already in a snapshot, so each snapshot only takes what is new.
        """
        self.snapshots = []
        self._events_seen = 0
        self._liquidations_seen = 0

    def record(self, sim):
        """Take a snapshot of sim and add it to the list.

        Cash and positions are copied into new dicts, so later trades do not change
        old snapshots.
        """
        new_events = sim.events[self._events_seen:]
        new_liquidations = sim.exchange.liquidations[self._liquidations_seen:]
        trades = []
        refused = 0
        for event in new_events:
            trades.extend(event.trades)
            if isinstance(event.action, Submit) and not event.accepted:
                refused += 1

        last_price = sim.exchange.last_price
        best_bid = sim.exchange.book.best_bid()
        best_ask = sim.exchange.book.best_ask()
        if sim.fundamental is not None:
            fundamental = sim.fundamental.value
        else:
            fundamental = None

        cash = {}
        positions = {}
        for agent_id, account in sim.exchange.accounts.by_agent.items():
            cash[agent_id] = account.cash
            positions[agent_id] = account.position

        self.snapshots.append(Snapshot(
                time_ms=sim.time_ms,
                last_price=last_price,
                best_bid=best_bid,
                best_ask=best_ask,
                fundamental=fundamental,
                trades=trades,
                liquidations=new_liquidations,
                refused=refused,
                cash=cash,
                positions=positions
        ))
        self._events_seen = len(sim.events)
        self._liquidations_seen = len(sim.exchange.liquidations)

    def save(self, path):
        """Write every snapshot to a JSON file: a list with one dict per step."""
        data = []
        for s in self.snapshots:
            data.append(asdict(s))
        with open(path, "w") as f:
            json.dump(data, f)