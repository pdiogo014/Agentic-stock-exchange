"""One run of an experiment: one point on one seed."""
from src.agents.base import Submit
from src.analysis.metrics import curve_metrics
from src.market.scenario import CASH, TICKS_PER_DOLLAR, crowd_market

MINUTE = 600  # steps of 100 ms
TRADER = "trader"


def _mark(sim):
    """The price positions are valued at: the mid, or the last price if a side is empty."""
    bid, ask = sim.exchange.book.best_bid(), sim.exchange.book.best_ask()
    if bid is not None and ask is not None:
        return (bid + ask) / 2
    return sim.exchange.last_price if sim.exchange.last_price is not None else sim.initial_price


def run_point(experiment, point, seed):
    """Run it and return a row of the result file (see result.py). The crowd trades alone
    for warmup_minutes, then the trader and its rivals join with cash and no units."""
    sim = crowd_market(seed)
    sim.exchange.taker_fee_bps = experiment.taker_fee_bps
    for _ in range(round(experiment.warmup_minutes * MINUTE)):
        sim.step()
        sim.events.clear()

    slow = point.delay_ms // 2
    fast = experiment.fast_ms // 2 if point.condition == "D" else slow
    names = [TRADER]
    sim.add_agent(experiment.make_agent(point.strategy, TRADER), cash=CASH, see_ms=slow, send_ms=slow)
    if point.condition in "CD":
        for i in range(experiment.rivals):
            names.append(f"rival{i}")
            sim.add_agent(experiment.make_agent(point.strategy, names[-1]), cash=CASH, see_ms=fast, send_ms=fast)

    curves = {name: [CASH / TICKS_PER_DOLLAR] for name in names}
    orders = dict.fromkeys(names, 0)
    trades = dict.fromkeys(names, 0)
    traded = dict.fromkeys(names, 0)
    sim.exchange.liquidations.clear()
    for step in range(1, round(experiment.hours * 60 * MINUTE) + 1):
        sim.step()
        done = list(sim.exchange.liquidations)
        for event in sim.events:
            done.extend(event.trades)
            if event.agent_id in orders and isinstance(event.action, Submit) and event.accepted:
                orders[event.agent_id] += 1
        for trade in done:
            for name in {trade.buyer_id, trade.seller_id}:
                if name in trades:
                    trades[name] += 1
                    traded[name] += trade.price * trade.quantity
        sim.events.clear()  # long runs: keep only what the row needs
        sim.exchange.liquidations.clear()
        if step % MINUTE == 0:
            mark = _mark(sim)
            for name in names:
                account = sim.exchange.accounts.get(name)
                curves[name].append((account.cash + account.position * mark) / TICKS_PER_DOLLAR)

    rows = {}
    for name in names:
        rows[name] = {
            **curve_metrics(curves[name]),
            "orders": orders[name],
            "trades": trades[name],
            "traded_usd": round(traded[name] / TICKS_PER_DOLLAR, 2),
        }
    return {
        "strategy": point.strategy, "condition": point.condition, "delay_ms": point.delay_ms,
        "unit": seed, "hours": experiment.hours,
        "trader": rows[TRADER], "rivals": [rows[name] for name in names[1:]],
    }
