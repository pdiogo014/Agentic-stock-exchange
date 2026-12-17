"""The clock and the loop: each step, every agent looks at the market and acts."""
import random
from dataclasses import dataclass

from src.agents.base import Action, Agent, Submit
from src.exchange.exchange import Exchange
from src.exchange.trade import Trade
from src.market.view import make_view


@dataclass(frozen=True)
class Event:
    """One action of one agent and what the exchange did with it.

    order_id: id of the new order, only for an accepted Submit.
    trades: trades made by that order, empty otherwise.
    reason: the exchange's message when a Submit is refused.
    """

    time_ms: int
    agent_id: str
    action: Action
    accepted: bool
    order_id: int | None
    trades: list[Trade]
    reason: str | None


class Simulation:
    """Runs the agents against one exchange, one step at a time.

    Each step is worth step_ms of simulated time. Every event keeps its time, so
    latency can be added later without changing the agents.
    """

    def __init__(self, exchange: Exchange, initial_price, seed, step_ms= 100, fundamental=None, recorder=None) -> None:
        """initial_price: price the agents see before the first trade.
        seed: seed of the only random generator of the run.
        fundamental: if given, it moves one step at the end of every step.
        recorder: if given, it takes a snapshot of every step, before the clock moves.
        """
        self.exchange = exchange
        self.initial_price = initial_price
        self.step_ms = step_ms
        self.rng = random.Random(seed)
        self.time_ms = 0
        self.agents = []
        self.events = []
        self.fundamental = fundamental
        self.recorder = recorder

    def add_agent(self, agent: Agent, cash, position=0):
        """Open the agent's account and add it to the run."""
        self.exchange.open_account(agent.agent_id, cash, position)
        self.agents.append(agent)

    def _execute(self, agent_id, action: Action):
        """Send one action to the exchange and log an Event.

        A refused order is logged with its reason and the run goes on.
        """
        if isinstance(action, Submit):
            try:
                order_id, trades = self.exchange.submit(agent_id, action.side, action.price, action.quantity)
            except ValueError as error:
                self.events.append(Event(
                    time_ms=self.time_ms,
                    agent_id=agent_id,
                    action=action,
                    accepted=False,
                    order_id=None,
                    trades=[],
                    reason=str(error),
                ))
                return
            self.events.append(Event(
                time_ms=self.time_ms,
                agent_id=agent_id,
                action=action,
                accepted=True,
                order_id=order_id,
                trades=trades,
                reason=None,
            ))
        else:
            ok = self.exchange.cancel(agent_id, action.order_id)
            self.events.append(Event(
                time_ms=self.time_ms,
                agent_id=agent_id,
                action=action,
                accepted=ok,
                order_id=None,
                trades=[],
                reason=None,
            ))

    def step(self):
        """Every agent acts once, in a random order, then the clock moves by step_ms.

        Each agent sees the market after the actions of those before it.
        """
        order = list(self.agents)
        self.rng.shuffle(order)
        for agent in order:
            view = make_view(self.exchange, agent.agent_id, self.time_ms, self.initial_price)
            actions = agent.act(view, self.rng)
            for action in actions:
                self._execute(agent.agent_id, action)
        if self.recorder is not None:
            self.recorder.record(self)
        self.time_ms += self.step_ms
        if self.fundamental is not None:
            self.fundamental.step()

    def run(self, steps):
        """Run this many steps."""
        for _ in range(steps):
            self.step()