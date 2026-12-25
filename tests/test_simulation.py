"""Step 2 of phase 2: the clock, the loop over agents and the event log."""
from src.agents.base import Agent, Cancel, Submit
from src.exchange.exchange import Exchange
from src.exchange.order import Side
from src.market.simulation import Event, Simulation

CASH = 100_000
POSITION = 100


class Scripted(Agent):
    """Does what the script says at each time, and keeps every view and rng it got."""

    def __init__(self, agent_id, script=None):
        super().__init__(agent_id)
        self.script = script or {}
        self.views = []
        self.rngs = []

    def act(self, view, rng):
        self.views.append(view)
        self.rngs.append(rng)
        return self.script.get(view.time_ms, [])


class Caller(Agent):
    """Writes down when it was called, in a list shared by all callers."""

    def __init__(self, agent_id, calls):
        super().__init__(agent_id)
        self.calls = calls

    def act(self, view, rng):
        self.calls.append((view.time_ms, self.agent_id))
        return []


def make_sim(seed=1, step_ms=100):
    return Simulation(Exchange(), initial_price=1000, seed=seed, step_ms=step_ms)


def add(sim, agent):
    sim.add_agent(agent, cash=CASH, position=POSITION)
    return agent


def call_order(seed, steps=5, n_agents=10):
    calls = []
    sim = make_sim(seed=seed)
    for i in range(n_agents):
        add(sim, Caller(f"agent{i}", calls))
    sim.run(steps)
    return calls


def ids_at(calls, time_ms):
    return [agent_id for t, agent_id in calls if t == time_ms]


# Clock


def test_time_starts_at_zero():
    assert make_sim().time_ms == 0


def test_step_moves_time_by_step_ms():
    sim = make_sim()
    sim.step()
    assert sim.time_ms == 100


def test_run_moves_time_by_steps_times_step_ms():
    sim = make_sim()
    sim.run(3)
    assert sim.time_ms == 300


def test_step_ms_can_change():
    sim = make_sim(step_ms=250)
    sim.run(2)
    assert sim.time_ms == 500


def test_agent_sees_the_time_of_each_step():
    sim = make_sim()
    ana = add(sim, Scripted("ana"))
    sim.run(3)
    assert [v.time_ms for v in ana.views] == [0, 100, 200]


# Agents and accounts


def test_add_agent_opens_the_account():
    sim = make_sim()
    sim.add_agent(Scripted("ana"), cash=5000, position=7)
    account = sim.exchange.accounts.get("ana")
    assert account.cash == 5000
    assert account.position == 7


def test_add_agent_position_defaults_to_zero():
    sim = make_sim()
    sim.add_agent(Scripted("ana"), cash=5000)
    assert sim.exchange.accounts.get("ana").position == 0


def test_add_agent_keeps_the_agent():
    sim = make_sim()
    ana = add(sim, Scripted("ana"))
    rui = add(sim, Scripted("rui"))
    assert sim.agents == [ana, rui]


def test_each_agent_keeps_its_own_rng():
    sim = make_sim()
    ana = add(sim, Scripted("ana"))
    rui = add(sim, Scripted("rui"))
    sim.run(2)
    assert ana.rngs[0] is ana.rngs[1]
    assert rui.rngs[0] is rui.rngs[1]
    assert ana.rngs[0] is not rui.rngs[0]


def test_view_uses_initial_price_before_any_trade():
    sim = make_sim()
    ana = add(sim, Scripted("ana"))
    sim.step()
    assert ana.views[0].last_price == 1000


def test_agent_with_nothing_to_do_makes_no_events():
    sim = make_sim()
    add(sim, Scripted("ana"))
    sim.run(3)
    assert sim.events == []


# Order of the agents


def test_every_agent_acts_once_per_step():
    calls = call_order(seed=1)
    everyone = sorted(f"agent{i}" for i in range(10))
    for t in range(0, 500, 100):
        assert sorted(ids_at(calls, t)) == everyone


def test_order_changes_between_steps():
    calls = call_order(seed=1)
    orders = {tuple(ids_at(calls, t)) for t in range(0, 500, 100)}
    assert len(orders) > 1


def test_same_seed_same_order():
    assert call_order(seed=7) == call_order(seed=7)


def test_different_seed_different_order():
    assert call_order(seed=1) != call_order(seed=2)


def test_shuffle_does_not_change_the_agents_list():
    calls = []
    sim = make_sim()
    agents = [add(sim, Caller(f"agent{i}", calls)) for i in range(10)]
    sim.run(5)
    assert sim.agents == agents


# Submit


def test_accepted_submit_makes_an_event():
    sim = make_sim()
    action = Submit(Side.BUY, 990, 2)
    add(sim, Scripted("ana", {0: [action]}))
    sim.step()
    assert sim.events == [
        Event(
            time_ms=0,
            agent_id="ana",
            action=action,
            accepted=True,
            order_id=1,
            trades=[],
            reason=None,
        )
    ]
    assert 1 in sim.exchange.book.orders


def test_event_has_the_time_of_its_step():
    sim = make_sim()
    add(sim, Scripted("ana", {100: [Submit(Side.BUY, 990, 1)]}))
    sim.run(2)
    assert [e.time_ms for e in sim.events] == [100]


def test_actions_run_in_the_order_given():
    sim = make_sim()
    buy = Submit(Side.BUY, 990, 1)
    sell = Submit(Side.SELL, 1010, 1)
    add(sim, Scripted("ana", {0: [buy, sell]}))
    sim.step()
    assert [e.action for e in sim.events] == [buy, sell]
    assert [e.order_id for e in sim.events] == [1, 2]


def test_trades_go_in_the_event():
    sim = make_sim()
    add(sim, Scripted("ana", {0: [Submit(Side.SELL, 1001, 2)]}))
    add(sim, Scripted("rui", {100: [Submit(Side.BUY, 1001, 2)]}))
    sim.run(2)
    rui_event = sim.events[-1]
    assert rui_event.agent_id == "rui"
    assert len(rui_event.trades) == 1
    assert rui_event.trades[0].price == 1001
    assert rui_event.trades[0].quantity == 2
    assert sim.exchange.accounts.get("rui").position == POSITION + 2


def test_agent_sees_the_trade_in_the_next_step():
    sim = make_sim()
    ana = add(sim, Scripted("ana", {0: [Submit(Side.SELL, 1001, 2)]}))
    add(sim, Scripted("rui", {100: [Submit(Side.BUY, 1001, 2)]}))
    sim.run(3)
    assert ana.views[2].last_price == 1001
    assert ana.views[2].position == POSITION - 2


def test_agent_sees_its_resting_order_in_the_next_step():
    sim = make_sim()
    ana = add(sim, Scripted("ana", {0: [Submit(Side.BUY, 990, 1)]}))
    sim.run(2)
    assert ana.views[1].open_orders == (1,)


# Refusals


def test_refused_submit_is_logged_and_the_run_goes_on():
    sim = make_sim()
    too_big = Submit(Side.BUY, 1000, 1000)
    fine = Submit(Side.BUY, 990, 1)
    add(sim, Scripted("ana", {0: [too_big], 100: [fine]}))
    sim.run(2)
    refused, accepted = sim.events
    assert refused.accepted is False
    assert refused.order_id is None
    assert refused.trades == []
    assert isinstance(refused.reason, str)
    assert "ana" in refused.reason
    assert accepted.accepted is True
    assert accepted.reason is None


def test_refused_submit_changes_nothing():
    sim = make_sim()
    add(sim, Scripted("ana", {0: [Submit(Side.BUY, 1000, 1000)]}))
    sim.step()
    assert sim.exchange.book.orders == {}
    assert sim.exchange.accounts.get("ana").cash == CASH


def test_invalid_order_is_refused_too():
    sim = make_sim()
    add(sim, Scripted("ana", {0: [Submit(Side.BUY, 990, 0)]}))
    sim.step()
    assert sim.events[0].accepted is False
    assert isinstance(sim.events[0].reason, str)


# Cancel


def test_cancel_own_order():
    sim = make_sim()
    cancel = Cancel(1)
    add(sim, Scripted("ana", {0: [Submit(Side.BUY, 990, 1)], 100: [cancel]}))
    sim.run(2)
    event = sim.events[1]
    assert event == Event(
        time_ms=100,
        agent_id="ana",
        action=cancel,
        accepted=True,
        order_id=None,
        trades=[],
        reason=None,
    )
    assert sim.exchange.book.orders == {}


def test_cancel_unknown_order_is_not_accepted():
    sim = make_sim()
    add(sim, Scripted("ana", {0: [Cancel(42)], 100: [Submit(Side.BUY, 990, 1)]}))
    sim.run(2)
    assert sim.events[0].accepted is False
    assert sim.events[1].accepted is True
