"""Step 5 of phase 2: the value agent, and the simulation moving the fundamental."""
import random
import statistics

from src.agents.base import Agent, Cancel, MarketView, Submit
from src.agents.noise import NoiseAgent
from src.agents.value import ValueAgent
from src.exchange.exchange import Exchange
from src.exchange.order import Side
from src.market.fundamental import Fundamental
from src.market.simulation import Simulation

DRAWS = 2000


def fixed(value):
    """A fundamental that never moves."""
    return Fundamental(mean=value, kappa=0, sigma=0, seed=1)


def view(**changes):
    fields = {
        "time_ms": 0,
        "best_bid": 998,
        "best_ask": 1002,
        "last_price": 1010,
        "cash": 1_000_000,
        "position": 100,
        "open_orders": (),
    }
    fields.update(changes)
    return MarketView(**fields)


def submits(agent, v, draws=DRAWS, seed=1):
    rng = random.Random(seed)
    out = []
    for _ in range(draws):
        out += [a for a in agent.act(v, rng) if isinstance(a, Submit)]
    return out


# Setup


def test_is_an_agent():
    f = fixed(1000)
    agent = ValueAgent("value1", f)
    assert isinstance(agent, Agent)
    assert agent.agent_id == "value1"
    assert agent.fundamental is f


def test_an_agent_saved_before_the_tail_still_trades():
    agent = ValueAgent("v", fixed(1020), p_act=1, obs_sigma=0)
    del agent.tail  # what an old file gives back
    assert 1 <= agent.act(view(), random.Random(1))[-1].quantity <= 5


def test_a_tail_gives_a_few_large_orders():
    agent = ValueAgent("v", fixed(1020), p_act=1, obs_sigma=0, max_quantity=200, tail=1.1)
    rng = random.Random(1)
    quantities = sorted(agent.act(view(), rng)[-1].quantity for _ in range(2_000))
    assert quantities[0] == 1
    assert quantities[1_000] <= 2
    assert quantities[-1] > 50


def test_keeps_its_parameters():
    agent = ValueAgent("v", fixed(1000), p_act=0.4, obs_sigma=3, max_quantity=7)
    assert agent.p_act == 0.4
    assert agent.obs_sigma == 3
    assert agent.max_quantity == 7


def test_defaults():
    agent = ValueAgent("v", fixed(1000))
    assert agent.p_act == 0.2
    assert agent.obs_sigma == 10
    assert agent.max_quantity == 5


# Acting or not


def test_never_acts_with_p_act_zero():
    agent = ValueAgent("v", fixed(1020), p_act=0)
    rng = random.Random(1)
    assert all(agent.act(view(open_orders=(3, 7)), rng) == [] for _ in range(500))


def test_acts_about_p_act_of_the_time():
    agent = ValueAgent("v", fixed(1020), p_act=0.3, obs_sigma=0)
    rng = random.Random(1)
    acted = sum(1 for _ in range(DRAWS) if agent.act(view(), rng))
    assert 0.25 * DRAWS < acted < 0.35 * DRAWS


# Buy, sell or wait (no observation error)


def test_buys_at_its_estimate_when_the_price_is_low():
    agent = ValueAgent("v", fixed(1020), p_act=1, obs_sigma=0)
    orders = submits(agent, view(best_bid=998, best_ask=1002))
    assert all(s.side == Side.BUY and s.price == 1020 for s in orders)


def test_sells_at_its_estimate_when_the_price_is_high():
    agent = ValueAgent("v", fixed(980), p_act=1, obs_sigma=0)
    orders = submits(agent, view(best_bid=998, best_ask=1002))
    assert all(s.side == Side.SELL and s.price == 980 for s in orders)


def test_does_nothing_when_the_price_is_right():
    agent = ValueAgent("v", fixed(1000), p_act=1, obs_sigma=0)
    rng = random.Random(1)
    v = view(best_bid=998, best_ask=1002, open_orders=(3, 7))
    assert all(agent.act(v, rng) == [] for _ in range(200))


def test_uses_last_price_when_a_side_is_empty():
    agent = ValueAgent("v", fixed(1000), p_act=1, obs_sigma=0)
    for v in [view(best_bid=None), view(best_ask=None), view(best_bid=None, best_ask=None)]:
        orders = submits(agent, v, draws=50)
        assert all(s.side == Side.SELL and s.price == 1000 for s in orders)


def test_never_sends_market_orders():
    agent = ValueAgent("v", fixed(1000), p_act=1)
    assert all(s.price is not None for s in submits(agent, view()))


def test_quantity_from_one_to_max():
    agent = ValueAgent("v", fixed(1020), p_act=1, obs_sigma=0, max_quantity=4)
    assert {s.quantity for s in submits(agent, view())} == {1, 2, 3, 4}


def test_reads_the_fundamental_when_it_acts():
    f = Fundamental(mean=1000, kappa=0.5, sigma=0, seed=1, start=1100)
    agent = ValueAgent("v", f, p_act=1, obs_sigma=0)
    rng = random.Random(1)
    assert agent.act(view(), rng)[-1].price == 1100
    f.step()
    assert agent.act(view(), rng)[-1].price == 1050


# Old orders


def test_cancels_all_open_orders_first():
    agent = ValueAgent("v", fixed(1020), p_act=1, obs_sigma=0)
    rng = random.Random(1)
    for _ in range(100):
        actions = agent.act(view(open_orders=(3, 7, 9)), rng)
        assert actions[:3] == [Cancel(3), Cancel(7), Cancel(9)]
        assert len(actions) == 4
        assert isinstance(actions[3], Submit)


def test_no_cancel_without_open_orders():
    agent = ValueAgent("v", fixed(1020), p_act=1, obs_sigma=0)
    actions = agent.act(view(), random.Random(1))
    assert len(actions) == 1
    assert isinstance(actions[0], Submit)


# Observation error


def test_estimate_has_error_obs_sigma():
    agent = ValueAgent("v", fixed(1000), p_act=1, obs_sigma=10)
    prices = [s.price for s in submits(agent, view(best_bid=998, best_ask=1002), draws=5000)]
    assert abs(statistics.mean(prices) - 1000) < 1.5
    assert 8 < statistics.stdev(prices) < 12


def test_side_follows_the_estimate():
    agent = ValueAgent("v", fixed(1000), p_act=1, obs_sigma=10)
    for s in submits(agent, view(best_bid=998, best_ask=1002)):
        if s.side == Side.BUY:
            assert s.price > 1000
        else:
            assert s.price < 1000


def test_estimate_is_an_integer():
    agent = ValueAgent("v", fixed(1000), p_act=1, obs_sigma=10)
    assert all(isinstance(s.price, int) for s in submits(agent, view()))


def test_price_never_below_one():
    f = Fundamental(mean=1, kappa=0, sigma=0, seed=1)
    agent = ValueAgent("v", f, p_act=1, obs_sigma=50)
    prices = [s.price for s in submits(agent, view(best_bid=None, best_ask=None))]
    assert min(prices) == 1


def test_same_seed_same_actions():
    agent = ValueAgent("v", fixed(1000))
    rng_a, rng_b = random.Random(5), random.Random(5)
    a = [agent.act(view(), rng_a) for _ in range(300)]
    b = [agent.act(view(), rng_b) for _ in range(300)]
    assert a == b


# The simulation moves the fundamental


def test_simulation_has_no_fundamental_by_default():
    assert Simulation(Exchange(), initial_price=1000, seed=1).fundamental is None


def test_simulation_steps_the_fundamental_once_per_step():
    f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=9)
    twin = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=9)
    sim = Simulation(Exchange(), initial_price=10_000, seed=1, fundamental=f)
    sim.run(50)
    for _ in range(50):
        twin.step()
    assert f.exact == twin.exact


def test_agents_see_the_fundamental_of_each_step():
    f = Fundamental(mean=1000, kappa=0.5, sigma=0, seed=1, start=1100)
    sim = Simulation(Exchange(), initial_price=1000, seed=1, fundamental=f)
    sim.add_agent(ValueAgent("v", f, p_act=1, obs_sigma=0), cash=1_000_000)
    sim.run(2)
    prices = {e.time_ms: e.action.price for e in sim.events if isinstance(e.action, Submit)}
    assert prices == {0: 1100, 100: 1050}


def test_fundamental_path_does_not_depend_on_the_agents():
    paths = []
    for n_agents in [0, 5]:
        f = Fundamental(mean=10_000, kappa=0, sigma=0.4, seed=9)
        sim = Simulation(Exchange(), initial_price=10_000, seed=1, fundamental=f)
        for i in range(n_agents):
            sim.add_agent(NoiseAgent(f"noise{i}"), cash=1_000_000, position=1000)
        sim.run(200)
        paths.append(f.exact)
    assert paths[0] == paths[1]


def test_value_agents_pull_the_price_to_the_fundamental():
    f = fixed(10_100)
    sim = Simulation(Exchange(), initial_price=10_000, seed=1, fundamental=f)
    for i in range(20):
        sim.add_agent(NoiseAgent(f"noise{i}"), cash=10_000_000, position=1000)
    for i in range(5):
        sim.add_agent(ValueAgent(f"value{i}", f), cash=100_000_000, position=1000)
    sim.run(3000)
    prices = [t.price for e in sim.events for t in e.trades]
    assert abs(statistics.mean(prices[-500:]) - 10_100) < 40


def test_min_gap_is_too_close_to_trade():
    near = ValueAgent("v", fixed(1003), p_act=1, obs_sigma=0, min_gap=3)
    assert near.act(view(open_orders=(4,)), random.Random(1)) == []  # the mid is 1000
    for value, side in ((1004, Side.BUY), (996, Side.SELL)):
        sent = submits(ValueAgent("v", fixed(value), p_act=1, obs_sigma=0, min_gap=3), view(), draws=1)
        assert [(o.side, o.price) for o in sent] == [(side, value)]


def test_scale_multiplies_the_sizes_with_a_tail():
    agent = ValueAgent("v", fixed(1020), p_act=1, obs_sigma=0, max_quantity=1_000, tail=1.1, scale=50)
    assert min(o.quantity for o in submits(agent, view())) == 50


def test_agents_saved_before_scale_and_min_gap_still_run():
    agent = ValueAgent("v", fixed(1020), p_act=1, obs_sigma=0)
    for name in ("tail", "scale", "min_gap"):
        delattr(agent, name)
    assert len(submits(agent, view(), draws=10)) == 10
