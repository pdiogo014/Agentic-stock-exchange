"""Step 6 of phase 2: the recorder, one snapshot of the market per step."""
import dataclasses
import json

import pytest

from src.agents.base import Agent, Cancel, Submit
from src.agents.noise import NoiseAgent
from src.exchange.exchange import Exchange
from src.exchange.order import Side
from src.market.fundamental import Fundamental
from src.market.recorder import Recorder, Snapshot
from src.market.simulation import Simulation

CASH = 100_000
POSITION = 100


class Scripted(Agent):
    """Does what the script says at each time."""

    def __init__(self, agent_id, script=None):
        super().__init__(agent_id)
        self.script = script or {}

    def act(self, view, rng):
        return self.script.get(view.time_ms, [])


def make_sim(fundamental=None):
    recorder = Recorder()
    sim = Simulation(
        Exchange(), initial_price=1000, seed=1, fundamental=fundamental, recorder=recorder
    )
    return sim, recorder


def add(sim, agent_id, script=None, cash=CASH, position=POSITION):
    sim.add_agent(Scripted(agent_id, script), cash=cash, position=position)


# Setup


def test_recorder_starts_empty():
    assert Recorder().snapshots == []


def test_simulation_has_no_recorder_by_default():
    sim = Simulation(Exchange(), initial_price=1000, seed=1)
    assert sim.recorder is None
    sim.run(3)


def test_snapshot_is_read_only():
    sim, rec = make_sim()
    add(sim, "ana")
    sim.step()
    with pytest.raises(dataclasses.FrozenInstanceError):
        rec.snapshots[0].refused = 5


# One snapshot per step


def test_one_snapshot_per_step():
    sim, rec = make_sim()
    add(sim, "ana")
    sim.run(5)
    assert len(rec.snapshots) == 5
    assert all(isinstance(s, Snapshot) for s in rec.snapshots)


def test_snapshot_has_the_time_of_its_step():
    sim, rec = make_sim()
    add(sim, "ana")
    sim.run(4)
    assert [s.time_ms for s in rec.snapshots] == [0, 100, 200, 300]


def test_snapshot_of_a_quiet_market():
    sim, rec = make_sim()
    add(sim, "ana")
    add(sim, "rui", cash=500, position=3)
    sim.step()
    s = rec.snapshots[0]
    assert s.last_price is None
    assert s.best_bid is None
    assert s.best_ask is None
    assert s.fundamental is None
    assert s.trades == []
    assert s.liquidations == []
    assert s.refused == 0
    assert s.cash == {"ana": CASH, "rui": 500}
    assert s.positions == {"ana": POSITION, "rui": 3}


# Book and prices


def test_snapshot_shows_the_book_after_the_step():
    sim, rec = make_sim()
    add(sim, "ana", {0: [Submit(Side.SELL, 1001, 2), Submit(Side.BUY, 995, 1)]})
    sim.step()
    assert rec.snapshots[0].best_bid == 995
    assert rec.snapshots[0].best_ask == 1001
    assert rec.snapshots[0].last_price is None


def test_trades_are_in_the_snapshot_of_their_step_only():
    sim, rec = make_sim()
    add(sim, "ana", {0: [Submit(Side.SELL, 1001, 2)]})
    add(sim, "rui", {100: [Submit(Side.BUY, 1001, 2)]})
    sim.run(3)
    first, second, third = rec.snapshots
    assert first.trades == []
    assert len(second.trades) == 1
    assert second.trades[0].price == 1001
    assert second.trades[0].quantity == 2
    assert second.trades[0].buyer_id == "rui"
    assert third.trades == []
    assert second.last_price == 1001
    assert third.last_price == 1001


def test_accounts_after_the_step():
    sim, rec = make_sim()
    add(sim, "ana", {0: [Submit(Side.SELL, 1001, 2)]})
    add(sim, "rui", {100: [Submit(Side.BUY, 1001, 2)]})
    sim.run(2)
    first, second = rec.snapshots
    assert first.positions["rui"] == POSITION
    assert second.positions["rui"] == POSITION + 2
    assert second.cash["rui"] == CASH - 2002
    assert second.cash["ana"] == CASH + 2002


def test_old_snapshots_do_not_change():
    sim, rec = make_sim()
    add(sim, "ana", {0: [Submit(Side.SELL, 1001, 2)]})
    add(sim, "rui", {100: [Submit(Side.BUY, 1001, 2)]})
    sim.run(3)
    assert rec.snapshots[0].cash["rui"] == CASH
    assert rec.snapshots[0].positions["rui"] == POSITION


# Refusals


def test_counts_refused_orders_of_the_step():
    sim, rec = make_sim()
    too_big = Submit(Side.BUY, 1000, 1000)
    add(sim, "ana", {0: [too_big, too_big, Cancel(42)], 100: [Submit(Side.BUY, 990, 1)]})
    sim.run(3)
    assert [s.refused for s in rec.snapshots] == [2, 0, 0]


# Fundamental


def test_records_the_fundamental_the_agents_saw():
    f = Fundamental(mean=1000, kappa=0.5, sigma=0, seed=1, start=1100)
    sim, rec = make_sim(fundamental=f)
    add(sim, "ana")
    sim.run(3)
    assert [s.fundamental for s in rec.snapshots] == [1100, 1050, 1025]


# Liquidations


def test_liquidations_are_in_the_snapshot_of_their_step():
    sim, rec = make_sim()
    add(
        sim,
        "mm",
        {0: [Submit(Side.BUY, 1000, 1), Submit(Side.SELL, 1700, 5)]},
        cash=1_000_000,
    )
    add(sim, "short", {100: [Submit(Side.SELL, 1000, 1)]}, cash=1000, position=0)
    add(sim, "buyer", {200: [Submit(Side.BUY, 1700, 1)]}, cash=1_000_000, position=0)
    sim.run(4)
    assert [len(s.liquidations) for s in rec.snapshots] == [0, 0, 1, 0]
    forced = rec.snapshots[2].liquidations[0]
    assert forced.buyer_id == "short"
    assert forced.price == 1700
    assert [t.buyer_id for t in rec.snapshots[2].trades] == ["buyer"]
    assert rec.snapshots[2].positions["short"] == 0


# Saving


def test_save_writes_every_snapshot_as_json(tmp_path):
    sim, rec = make_sim()
    add(sim, "ana", {0: [Submit(Side.SELL, 1001, 2)]})
    add(sim, "rui", {100: [Submit(Side.BUY, 1001, 2)]})
    sim.run(3)
    path = tmp_path / "run.json"
    rec.save(path)
    with open(path) as f:
        loaded = json.load(f)
    assert loaded == [dataclasses.asdict(s) for s in rec.snapshots]
    assert loaded[1]["trades"][0]["price"] == 1001
    assert loaded[0]["last_price"] is None


# Recording changes nothing


def test_recording_does_not_change_the_run():
    def run(with_recorder):
        recorder = Recorder() if with_recorder else None
        sim = Simulation(Exchange(), initial_price=1000, seed=4, recorder=recorder)
        for i in range(10):
            sim.add_agent(NoiseAgent(f"noise{i}"), cash=1_000_000, position=1000)
        sim.run(300)
        return sim.events

    assert run(True) == run(False)
