"""Step 4 of phase 2: the noise agent."""
import random

from src.agents.base import Agent, Cancel, MarketView, Submit
from src.agents.noise import NoiseAgent
from src.exchange.exchange import Exchange
from src.exchange.order import Side
from src.market.simulation import Simulation

DRAWS = 2000


def view(**changes):
    fields = {
        "time_ms": 0,
        "best_bid": 998,
        "best_ask": 1002,
        "last_price": 1010,
        "cash": 1_000_000,
        "position": 1000,
        "open_orders": (),
    }
    fields.update(changes)
    return MarketView(**fields)


def submits(agent, v, draws=DRAWS, seed=1):
    """Every Submit the agent sends over many calls on the same view."""
    rng = random.Random(seed)
    out = []
    for _ in range(draws):
        out += [a for a in agent.act(v, rng) if isinstance(a, Submit)]
    return out


# Setup


def test_is_an_agent():
    agent = NoiseAgent("noise1")
    assert isinstance(agent, Agent)
    assert agent.agent_id == "noise1"


def test_keeps_its_parameters():
    agent = NoiseAgent("n", p_act=0.3, p_market=0.2, max_offset=7, max_quantity=4, max_open=6)
    assert agent.p_act == 0.3
    assert agent.p_market == 0.2
    assert agent.max_offset == 7
    assert agent.max_quantity == 4
    assert agent.max_open == 6


def test_defaults():
    agent = NoiseAgent("n")
    assert agent.p_act == 0.5
    assert agent.p_market == 0.1
    assert agent.max_offset == 5
    assert agent.max_quantity == 5
    assert agent.max_open == 5


# Acting or not


def test_never_acts_with_p_act_zero():
    agent = NoiseAgent("n", p_act=0)
    rng = random.Random(1)
    full = view(open_orders=(1, 2, 3, 4, 5, 6))
    assert all(agent.act(v, rng) == [] for v in [view(), full] * 500)


def test_always_sends_an_order_with_p_act_one():
    agent = NoiseAgent("n", p_act=1)
    rng = random.Random(1)
    for _ in range(500):
        actions = agent.act(view(), rng)
        assert isinstance(actions, list)
        assert isinstance(actions[-1], Submit)


def test_acts_about_p_act_of_the_time():
    agent = NoiseAgent("n", p_act=0.3)
    rng = random.Random(1)
    acted = sum(1 for _ in range(DRAWS) if agent.act(view(), rng))
    assert 0.25 * DRAWS < acted < 0.35 * DRAWS


# Side and quantity


def test_buys_and_sells():
    sides = {s.side for s in submits(NoiseAgent("n", p_act=1), view())}
    assert sides == {Side.BUY, Side.SELL}


def test_an_agent_saved_before_the_tail_still_trades():
    agent = NoiseAgent("n", p_act=1)
    del agent.tail  # what an old file gives back
    assert 1 <= agent.act(view(), random.Random(1))[-1].quantity <= 5


def test_a_tail_gives_a_few_large_orders():
    quantities = [s.quantity for s in submits(NoiseAgent("n", p_act=1, max_quantity=200, tail=1.1), view())]
    assert min(quantities) == 1
    assert sorted(quantities)[len(quantities) // 2] <= 2
    assert max(quantities) > 50


def test_quantity_from_one_to_max():
    quantities = {s.quantity for s in submits(NoiseAgent("n", p_act=1, max_quantity=4), view())}
    assert quantities == {1, 2, 3, 4}


# Market orders


def test_no_market_orders_on_an_empty_book():
    agent = NoiseAgent("n", p_act=1, p_market=1)
    empty = view(best_bid=None, best_ask=None)
    assert all(s.price is not None for s in submits(agent, empty))


def test_market_buy_needs_an_ask():
    agent = NoiseAgent("n", p_act=1, p_market=1)
    only_bids = view(best_bid=998, best_ask=None)
    for s in submits(agent, only_bids):
        if s.side == Side.BUY:
            assert s.price is not None
        else:
            assert s.price is None


def test_market_sell_needs_a_bid():
    agent = NoiseAgent("n", p_act=1, p_market=1)
    only_asks = view(best_bid=None, best_ask=1002)
    for s in submits(agent, only_asks):
        if s.side == Side.SELL:
            assert s.price is not None
        else:
            assert s.price is None


def test_all_market_with_p_market_one_and_a_full_book():
    agent = NoiseAgent("n", p_act=1, p_market=1)
    assert all(s.price is None for s in submits(agent, view()))


def test_no_market_orders_with_p_market_zero():
    agent = NoiseAgent("n", p_act=1, p_market=0)
    assert all(s.price is not None for s in submits(agent, view()))


def test_market_about_p_market_of_the_time():
    agent = NoiseAgent("n", p_act=1, p_market=0.2)
    orders = submits(agent, view())
    market = sum(1 for s in orders if s.price is None)
    assert 0.15 * len(orders) < market < 0.25 * len(orders)


# Limit prices


def test_limit_price_around_the_mid():
    agent = NoiseAgent("n", p_act=1, p_market=0, max_offset=5)
    prices = {s.price for s in submits(agent, view(best_bid=998, best_ask=1002))}
    assert prices == set(range(995, 1006))


def test_mid_half_tick_goes_to_the_even_price():
    agent = NoiseAgent("n", p_act=1, p_market=0, max_offset=0)
    prices = {s.price for s in submits(agent, view(best_bid=998, best_ask=1001))}
    assert prices == {1000}


def test_limit_price_around_last_price_when_a_side_is_empty():
    agent = NoiseAgent("n", p_act=1, p_market=0, max_offset=5)
    for v in [view(best_bid=None), view(best_ask=None), view(best_bid=None, best_ask=None)]:
        prices = {s.price for s in submits(agent, v)}
        assert prices == set(range(1005, 1016))


def test_offset_zero_gives_the_reference():
    agent = NoiseAgent("n", p_act=1, p_market=0, max_offset=0)
    assert {s.price for s in submits(agent, view())} == {1000}


def test_price_never_below_one():
    agent = NoiseAgent("n", p_act=1, p_market=0, max_offset=10)
    low = view(best_bid=None, best_ask=None, last_price=2)
    assert min(s.price for s in submits(agent, low)) == 1


# Old orders


def test_cancels_the_oldest_when_full():
    agent = NoiseAgent("n", p_act=1, max_open=3)
    rng = random.Random(1)
    for _ in range(200):
        actions = agent.act(view(open_orders=(4, 9, 12)), rng)
        assert len(actions) == 2
        assert actions[0] == Cancel(4)
        assert isinstance(actions[1], Submit)


def test_cancels_one_when_over_the_limit():
    agent = NoiseAgent("n", p_act=1, max_open=3)
    actions = agent.act(view(open_orders=(4, 9, 12, 15)), random.Random(1))
    assert actions[0] == Cancel(4)
    assert len(actions) == 2


def test_no_cancel_below_the_limit():
    agent = NoiseAgent("n", p_act=1, max_open=3)
    rng = random.Random(1)
    for _ in range(200):
        actions = agent.act(view(open_orders=(4, 9)), rng)
        assert len(actions) == 1
        assert isinstance(actions[0], Submit)


def test_no_cancel_when_not_acting():
    agent = NoiseAgent("n", p_act=0, max_open=3)
    assert agent.act(view(open_orders=(4, 9, 12)), random.Random(1)) == []


# Chance


def test_same_seed_same_actions():
    agent = NoiseAgent("n")
    a = [agent.act(view(), r) for r in [random.Random(5)] for _ in range(300)]
    b = [agent.act(view(), r) for r in [random.Random(5)] for _ in range(300)]
    assert a == b


def test_different_seed_different_actions():
    agent = NoiseAgent("n")
    a = [agent.act(view(), r) for r in [random.Random(5)] for _ in range(300)]
    b = [agent.act(view(), r) for r in [random.Random(6)] for _ in range(300)]
    assert a != b


# In a simulation


def run_noise(seed, n_agents=20, steps=2000):
    sim = Simulation(Exchange(), initial_price=1000, seed=seed)
    for i in range(n_agents):
        sim.add_agent(NoiseAgent(f"noise{i}"), cash=1_000_000, position=1000)
    sim.run(steps)
    return sim


def test_noise_agents_make_a_market():
    sim = run_noise(seed=1)
    trades = [t for e in sim.events for t in e.trades]
    assert len(trades) > 100
    book = sim.exchange.book
    assert book.best_bid() is not None
    assert book.best_ask() is not None
    assert book.best_bid() < book.best_ask()


def test_noise_run_keeps_cash_and_units():
    sim = run_noise(seed=2)
    accounts = sim.exchange.accounts.by_agent.values()
    assert sum(a.cash for a in accounts) == 20 * 1_000_000
    assert sum(a.position for a in accounts) == 20 * 1000


def test_noise_run_is_reproducible():
    a = run_noise(seed=3, steps=500)
    b = run_noise(seed=3, steps=500)
    assert a.events == b.events
