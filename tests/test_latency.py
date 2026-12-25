"""Delays: an agent that sees the market late, or whose actions arrive late."""
import pickle
import random

import pytest

from src.agents.base import Agent, Cancel, MarketView, Submit
from src.agents.market_maker import MarketMakerAgent
from src.agents.mean_reversion import MeanReversionAgent
from src.agents.momentum import MomentumAgent
from src.exchange.exchange import Exchange
from src.exchange.order import Side
from src.market.scenario import default_market
from src.market.simulation import Simulation
from src.market.view import make_view


class Scripted(Agent):
    """Does what the script says at each time, and keeps every view it got."""

    def __init__(self, agent_id, script=None):
        super().__init__(agent_id)
        self.script = script or {}
        self.views = []

    def act(self, view, rng):
        self.views.append(view)
        return self.script.get(view.time_ms, [])


def make_sim(seed=1):
    return Simulation(Exchange(), initial_price=1000, seed=seed)


def add(sim, agent, **delays):
    sim.add_agent(agent, cash=100_000, position=100, **delays)
    return agent


def buy(price, quantity=1):
    return Submit(Side.BUY, price, quantity)


def sell(price, quantity=1):
    return Submit(Side.SELL, price, quantity)


# Sending


def test_order_arrives_send_ms_later():
    sim = make_sim()
    add(sim, Scripted("ana", {100: [buy(990)]}), send_ms=300)
    sim.run(4)
    assert sim.events == []
    sim.run(1)
    assert [e.time_ms for e in sim.events] == [400]


def test_delay_between_two_steps_counts_as_the_next_one():
    sim = make_sim()
    add(sim, Scripted("ana", {0: [buy(990)]}), send_ms=101)
    sim.run(4)
    assert [e.time_ms for e in sim.events] == [200]


def test_actions_of_one_step_arrive_in_the_order_sent():
    sim = make_sim()
    add(sim, Scripted("ana", {0: [buy(990), buy(991), buy(992)]}), send_ms=200)
    sim.run(3)
    assert [e.action.price for e in sim.events] == [990, 991, 992]


def test_the_faster_agent_takes_the_order_first():
    """Both see the same sell at the same time. Only one unit is for sale."""
    for seed in range(20):
        sim = make_sim(seed)
        add(sim, Scripted("seller", {0: [sell(1000)]}))
        add(sim, Scripted("slow", {100: [buy(1000)]}), send_ms=300)
        add(sim, Scripted("fast", {100: [buy(1000)]}), send_ms=100)
        sim.run(6)
        trades = [t for e in sim.events for t in e.trades]
        assert [t.buyer_id for t in trades] == ["fast"]


def test_late_cancel_does_not_save_an_order():
    """The buy rests from 100. Its cancel leaves at 200 and arrives at 300, but a sell hits it at 200."""
    sim = make_sim()
    add(sim, Scripted("slow", {0: [buy(1000)], 200: [Cancel(1)]}), send_ms=100)
    add(sim, Scripted("rui", {200: [sell(1000)]}))
    sim.run(5)
    assert [t.buyer_id for e in sim.events for t in e.trades] == ["slow"]
    cancel = [e for e in sim.events if isinstance(e.action, Cancel)]
    assert [(e.time_ms, e.accepted) for e in cancel] == [(300, False)]


def test_a_late_order_is_checked_when_it_arrives():
    sim = make_sim()
    sim.add_agent(Scripted("ana", {0: [buy(1000, 10)]}), cash=10_000, send_ms=200)
    sim.run(2)
    sim.exchange.accounts.get("ana").cash = 0
    sim.run(1)
    assert [e.accepted for e in sim.events] == [False]


# Seeing


def test_agent_sees_the_market_of_see_ms_ago():
    """A bid at 990 enters at 200. With 300 ms of delay it is seen at 500."""
    sim = make_sim()
    slow = add(sim, Scripted("slow"), see_ms=300)
    add(sim, Scripted("rui", {200: [buy(990)]}))
    sim.run(7)
    assert [(v.time_ms, v.best_bid) for v in slow.views] == [
        (0, None), (100, None), (200, None), (300, None), (400, None), (500, 990), (600, 990)]


def test_first_views_show_an_empty_book_at_the_initial_price():
    sim = make_sim()
    slow = add(sim, Scripted("slow"), see_ms=500)
    sim.step()
    assert slow.views == [MarketView(0, None, None, 1000, 100_000, 100, ())]


def test_own_account_and_orders_are_seen_late_too():
    sim = make_sim()
    slow = add(sim, Scripted("slow", {0: [buy(1000)]}), see_ms=200)
    add(sim, Scripted("rui", {100: [sell(1000)]}))
    sim.run(4)
    assert [v.open_orders for v in slow.views] == [(), (), (1,), ()]
    assert [v.position for v in slow.views] == [100, 100, 100, 101]


def test_delay_is_time_not_steps_when_the_clock_jumps():
    """The recorded real market has gaps. After a gap longer than the delay, the agent
    sees the last market before the gap."""
    sim = make_sim()
    slow = add(sim, Scripted("slow"), see_ms=300)
    add(sim, Scripted("rui", {100: [buy(990)]}))
    sim.run(2)
    sim.time_ms = 10_000
    sim.step()
    assert slow.views[-1].best_bid == 990


def test_delays_must_not_be_negative():
    with pytest.raises(ValueError):
        add(make_sim(), Scripted("ana"), see_ms=-1)
    with pytest.raises(ValueError):
        add(make_sim(), Scripted("ana"), send_ms=-1)


# Actions whose result is not known yet


def test_pending_until_the_result_can_be_seen():
    """Sent at 100, arrives at 300, and its result is seen 200 ms later, at 500."""
    sim = make_sim()
    order = buy(990)
    slow = add(sim, Scripted("slow", {100: [order]}), see_ms=200, send_ms=200)
    sim.run(7)
    waiting = [v.time_ms for v in slow.views if v.pending == (order,)]
    assert waiting == [200, 300, 400]
    first = next(v for v in slow.views if v.open_orders)
    assert first.time_ms == 500


def test_pending_with_only_a_sending_delay():
    sim = make_sim()
    ana = add(sim, Scripted("ana", {0: [buy(990)]}), send_ms=200)
    sim.run(4)
    assert [len(v.pending) for v in ana.views] == [0, 1, 0, 0]
    assert ana.views[2].open_orders == (1,)


def test_no_delay_means_nothing_pending():
    sim = make_sim()
    ana = add(sim, Scripted("ana", {0: [buy(990)], 100: [buy(980)]}))
    sim.run(3)
    assert all(v.pending == () for v in ana.views)


@pytest.mark.parametrize("agent", [
    MomentumAgent("a", lookback=1, threshold=0, p_act=1),
    MeanReversionAgent("a", window=3, entry=0.1, p_act=1),
    MarketMakerAgent("a"),
])
def test_rule_agents_wait_for_the_result_of_their_last_order(agent):
    rng = random.Random(1)

    def view(mid, pending=()):
        return MarketView(0, mid - 5, mid + 5, mid, 10**9, 0, (), pending)

    for mid in (1000, 1000, 1000):
        agent.act(view(mid), rng)
    assert agent.act(view(1100, (buy(990),)), rng) == []
    assert agent.act(view(1300), rng) != []


def test_slow_market_maker_does_not_pile_up_quotes():
    sim = default_market(seed=3)
    sim.add_agent(MarketMakerAgent("slow"), cash=10_000_000, see_ms=500, send_ms=500)
    for _ in range(600):
        sim.step()
        resting = [o for o in sim.exchange.book.orders.values() if o.agent_id == "slow"]
        assert len(resting) <= 2


# No delay changes nothing, and same seed, same run


class PlainSimulation(Simulation):
    """The loop without any code for delays."""

    def step(self):
        for agent in sorted(self.agents, key=lambda a: self.links[a.agent_id].rng.random()):
            view = make_view(self.exchange, agent.agent_id, self.time_ms, self.initial_price)
            for action in agent.act(view, self.links[agent.agent_id].rng):
                self._execute(agent.agent_id, action)
        self.time_ms += self.step_ms
        if self.fundamental is not None:
            self.fundamental.step()


def mixed(seed=5):
    return default_market(seed, n_momentum=2, n_reversion=2, n_maker=1)


def test_no_delay_is_the_same_as_the_loop_without_delays():
    sim = mixed()
    plain = mixed()
    plain.__class__ = PlainSimulation
    sim.run(3000)
    plain.run(3000)
    assert len(sim.events) > 1000
    assert sim.events == plain.events


def test_same_seed_same_run_with_delays():
    runs = []
    for _ in range(2):
        sim = mixed()
        sim.add_agent(MarketMakerAgent("slow"), cash=10_000_000, see_ms=300, send_ms=200)
        sim.run(2000)
        runs.append(sim.events)
    assert runs[0] == runs[1]


def test_an_agent_that_does_nothing_changes_nothing_for_the_others():
    alone = mixed()
    watched = mixed()
    watched.add_agent(Scripted("watcher"), cash=0, see_ms=1000)
    alone.run(2000)
    watched.run(2000)
    assert alone.events == watched.events


# Disk


def test_saved_in_the_middle_it_goes_on_the_same():
    sim = mixed()
    sim.add_agent(MarketMakerAgent("slow"), cash=10_000_000, see_ms=300, send_ms=200)
    sim.run(500)
    copy = pickle.loads(pickle.dumps(sim))
    sim.run(500)
    copy.run(500)
    assert copy.events == sim.events


def test_a_file_from_before_the_delays_still_loads():
    sim = mixed()
    sim.run(100)
    state = dict(sim.__dict__)
    for name in ("seed", "links", "on_the_way"):
        del state[name]
    state["rng"] = random.Random(1)
    old = Simulation.__new__(Simulation)
    old.__setstate__(state)
    before = len(old.events)
    old.run(100)
    assert len(old.events) > before
    assert not hasattr(old, "rng")
