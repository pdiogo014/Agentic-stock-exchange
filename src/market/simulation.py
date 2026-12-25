"""The clock and the loop: each step, every agent looks at the market and acts."""
import random
from collections import deque
from dataclasses import dataclass, field, replace

from src.agents.base import Action, Agent, MarketView, Submit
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


@dataclass
class Link:
    """The line between one agent and the exchange.

    see_ms: how old the market is when the agent sees it.
    send_ms: how long its actions take to reach the exchange.
    rng: the agent's own random generator.
    views: what it will see later, oldest first. Only used when see_ms is above 0.
    sent: [action, time it reached the exchange or None] for each action whose result
    the agent has not seen yet.
    """

    see_ms: int
    send_ms: int
    rng: random.Random
    views: deque = field(default_factory=deque)
    sent: list = field(default_factory=list)


class Simulation:
    """Runs the agents against one exchange, one step at a time.

    Each step is worth step_ms of simulated time. Each agent has its own delay to see
    the market and to send its actions (see add_agent). Delays are counted in time, not
    in steps, so they also hold when the clock jumps, as in the recorded real market.
    """

    def __init__(self, exchange: Exchange, initial_price, seed, step_ms= 100, fundamental=None, recorder=None) -> None:
        """initial_price: price the agents see before the first trade.
        seed: the seed of the run. Each agent gets its own random generator, made from
        this seed and its id, so adding an agent does not change the luck of the others.
        fundamental: if given, it moves one step at the end of every step.
        recorder: if given, it takes a snapshot of every step, before the clock moves.
        """
        self.exchange = exchange
        self.initial_price = initial_price
        self.step_ms = step_ms
        self.seed = seed
        self.time_ms = 0
        self.agents = []
        self.events = []
        self.fundamental = fundamental
        self.recorder = recorder
        self.links = {}  # agent id -> Link
        self.on_the_way = []  # (arrival time, agent id, entry of Link.sent), in the order sent

    def __setstate__(self, state):
        """Load a simulation saved to disk. Files saved before the delays have one random
        generator for everybody: each agent gets its own, made from it, and no delay."""
        self.__dict__.update(state)
        if "links" not in state:
            old = self.__dict__.pop("rng")
            self.seed = old.getrandbits(64)
            self.on_the_way = []
            self.links = {agent.agent_id: self._link(agent.agent_id, 0, 0) for agent in self.agents}

    def _link(self, agent_id, see_ms, send_ms):
        return Link(see_ms, send_ms, random.Random(f"{self.seed}:{agent_id}"))

    def add_agent(self, agent: Agent, cash, position=0, see_ms=0, send_ms=0):
        """Open the agent's account and add it to the run.

        see_ms: the agent sees the market, and its own account, as they were this long
        ago. Until the run is that old it sees an empty book at the initial price.
        send_ms: its orders and cancels reach the exchange this much later.

        The market moves once per step, so a delay that is not a whole number of steps
        counts as the next one: with steps of 100 ms, 1 ms and 100 ms are the same. A
        value agent reads the fundamental directly, so see_ms does not delay that part.
        """
        if see_ms < 0 or send_ms < 0:
            raise ValueError("delays must not be negative")
        account = self.exchange.open_account(agent.agent_id, cash, position)
        link = self._link(agent.agent_id, see_ms, send_ms)
        if see_ms > 0:
            first = MarketView(self.time_ms, None, None, self.initial_price, account.cash, account.position, ())
            link.views.append(first)
        self.links[agent.agent_id] = link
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

    def _arrivals(self):
        """Execute the actions that have reached the exchange by now, first to arrive
        first. Those that arrive together keep the order they were sent in."""
        if not self.on_the_way:
            return
        here = [item for item in self.on_the_way if item[0] <= self.time_ms]
        self.on_the_way = [item for item in self.on_the_way if item[0] > self.time_ms]
        here.sort(key=lambda item: item[0])
        for _, agent_id, entry in here:
            self._execute(agent_id, entry[0])
            entry[1] = self.time_ms

    def _view(self, agent_id):
        """What the agent sees now: the market of see_ms ago, and in pending the actions
        whose result it cannot have seen yet."""
        link = self.links[agent_id]
        latest = self.time_ms - link.see_ms
        link.sent = [e for e in link.sent if e[1] is None or e[1] > latest]
        if link.see_ms == 0:
            view = make_view(self.exchange, agent_id, self.time_ms, self.initial_price)
        else:
            while len(link.views) > 1 and link.views[1].time_ms <= latest:
                link.views.popleft()
            view = replace(link.views[0], time_ms=self.time_ms)
        if link.sent:
            view = replace(view, pending=tuple(e[0] for e in link.sent))
        return view

    def _send(self, agent_id, action):
        """Give the action to the exchange now, or put it on the way there."""
        link = self.links[agent_id]
        if link.send_ms == 0:
            self._execute(agent_id, action)
            if link.see_ms > 0:
                link.sent.append([action, self.time_ms])
        else:
            entry = [action, None]
            link.sent.append(entry)
            self.on_the_way.append((self.time_ms + link.send_ms, agent_id, entry))

    def step(self):
        """The actions on the way arrive, every agent acts once, then the clock moves by
        step_ms.

        The agents act in a random order, and each one sees the market after the actions
        of those before it, unless it has a delay. The order comes from a number each
        agent draws from its own generator, so adding an agent does not reorder the others.
        """
        self._arrivals()
        for agent in sorted(self.agents, key=lambda a: self.links[a.agent_id].rng.random()):
            agent_id = agent.agent_id
            for action in agent.act(self._view(agent_id), self.links[agent_id].rng):
                self._send(agent_id, action)
        for agent_id, link in self.links.items():
            if link.see_ms > 0:
                link.views.append(make_view(self.exchange, agent_id, self.time_ms, self.initial_price))
        if self.recorder is not None:
            self.recorder.record(self)
        self.time_ms += self.step_ms
        if self.fundamental is not None:
            self.fundamental.step()

    def run(self, steps):
        """Run this many steps."""
        for _ in range(steps):
            self.step()
