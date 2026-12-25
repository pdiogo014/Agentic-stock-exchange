"""Runs default_market and converts the recorder's snapshots into the site's fixture files.

Usage: uv run python tools/sim_to_replay.py OUT_DIR [--seed 1] [--steps 10000]

OUT_DIR gets a copy of site/static with fixtures/ replaced by this run, so the example
fixtures in the repo stay as they are. The site code is not changed.

What comes from where:
- prices, trades, liquidations, refused orders, cash and positions: the recorder's snapshots.
- book depth (5 levels): read from the book after each step, since a snapshot only keeps
  the best bid and ask.
- profit is shown against holding the starting shares (an agent that never trades
  scores 0), unless --raw is given.
- candles, profit curves, entry prices, realized profit and closed trades: derived here
  from the snapshots, with average cost accounting.
"""
import argparse
import collections
import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.market.scenario import CROWD_CASH, POSITION, START_PRICE, TICKS_PER_DOLLAR, default_market

ASSET = "SIM"
TICK = 1 / TICKS_PER_DOLLAR  # dollars per tick
STEPS_PER_FRAME = 2  # 100 ms steps, 5 frames per second like the site's replay
LEVELS = 5
VOLUME_WINDOW_MS = 60_000
INTERVALS = ["1m", "5m", "15m", "1h", "4h", "1d"]


def dollars(ticks):
    return round(ticks * TICK, 4)


def depth(book):
    bids = sorted(book.bids, reverse=True)[:LEVELS]
    asks = sorted(book.asks)[:LEVELS]
    return (
        [[dollars(p), sum(o.quantity for o in book.bids[p])] for p in bids],
        [[dollars(p), sum(o.quantity for o in book.asks[p])] for p in asks],
    )


def agent_info(agent_id):
    if agent_id.startswith("noise"):
        return {
            "label": "Noise trader", "kind": "noise",
            "description": "Buys or sells at random, close to the current price. It brings orders to the book and moves the price.",
            "looks_for": "Nothing. Each step it acts with a chance of one half, sending a limit order up to 5 ticks from the mid, or sometimes a market order.",
            "closed_trades": [],
        }
    return {
        "label": "Value trader", "kind": "value",
        "description": "Knows the fundamental value and trades when the price is far from it.",
        "looks_for": "A gap between the price and the fundamental value. It buys below the value and sells above it.",
        "closed_trades": [],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--steps", type=int, default=10_000)
    parser.add_argument("--raw", action="store_true",
                        help="show plain profit instead of profit against holding the starting shares")
    args = parser.parse_args()

    sim = default_market(args.seed)
    names = [a.agent_id for a in sim.agents]
    books = []
    for _ in range(args.steps):
        sim.step()
        books.append(depth(sim.exchange.book))
    snaps = sim.recorder.snapshots

    initial = dollars(CROWD_CASH + POSITION * START_PRICE)
    # average cost accounting per agent, in dollars
    pos = {n: {"q": POSITION, "entry": dollars(START_PRICE), "realized": 0.0, "open_t": 0, "peak": POSITION, "tpnl": 0.0}
           for n in names}
    closed_count = {n: 0 for n in names}
    open_fills = collections.defaultdict(list)
    info = {n: agent_info(n) for n in names}

    def apply_fill(agent, side, qty, price, t, closed_out, closed_ids):
        p = pos[agent]
        signed = qty if side == "buy" else -qty
        q = p["q"]
        new_q = q + signed
        if q == 0 or (q > 0) == (signed > 0):
            if q == 0:
                p.update(entry=price, open_t=t, peak=abs(new_q), tpnl=0.0)
            else:
                p["entry"] = (abs(q) * p["entry"] + qty * price) / abs(new_q)
                p["peak"] = max(p["peak"], abs(new_q))
            p["q"] = new_q
            return
        closing = min(abs(q), qty)
        pnl = closing * (price - p["entry"]) * (1 if q > 0 else -1)
        p["realized"] += pnl
        p["tpnl"] += pnl
        if new_q == 0 or (new_q > 0) != (q > 0):
            closed_out.append({
                "agent": agent, "asset": ASSET, "side": "long" if q > 0 else "short", "qty": p["peak"],
                "entry_t": p["open_t"], "entry_price": round(p["entry"], 2), "exit_t": t,
                "exit_price": price, "pnl": round(p["tpnl"], 2),
            })
            closed_count[agent] += 1
            closed_ids.extend(open_fills.pop(agent, []))
            if new_q != 0:
                p.update(entry=price, open_t=t, peak=abs(new_q), tpnl=0.0)
        p["q"] = new_q

    frames = []
    next_id = 1
    volume_total = 0
    window = collections.deque()
    last = START_PRICE
    refused_total = 0
    liquidations_total = 0
    for start in range(0, len(snaps), STEPS_PER_FRAME):
        group = snaps[start:start + STEPS_PER_FRAME]
        s = group[-1]
        t = s.time_ms
        new_trades, closed_ids, closed_trades = [], [], []
        for snap in group:
            refused_total += snap.refused
            liquidations_total += len(snap.liquidations)
            for tr in list(snap.trades) + list(snap.liquidations):
                # the incoming order has the higher id: it is the aggressor
                side = "buy" if tr.buy_order_id > tr.sell_order_id else "sell"
                price = dollars(tr.price)
                apply_fill(tr.buyer_id, "buy", tr.quantity, price, snap.time_ms, closed_trades, closed_ids)
                apply_fill(tr.seller_id, "sell", tr.quantity, price, snap.time_ms, closed_trades, closed_ids)
                aggressor = tr.buyer_id if side == "buy" else tr.seller_id
                q_now = pos[aggressor]["q"]
                held = q_now != 0 and (q_now > 0) == (side == "buy")
                row = {"id": next_id, "t": snap.time_ms, "asset": ASSET, "price": price, "qty": tr.quantity,
                       "side": side, "buyer": tr.buyer_id, "seller": tr.seller_id,
                       "status": "open" if held else "closed"}
                if held:
                    open_fills[aggressor].append(next_id)
                next_id += 1
                new_trades.append(row)
                volume_total += tr.quantity
                window.append((snap.time_ms, tr.quantity))
        while window and window[0][0] < t - VOLUME_WINDOW_MS:
            window.popleft()
        if s.last_price is not None:
            last = s.last_price
        bid = s.best_bid if s.best_bid is not None else last
        ask = s.best_ask if s.best_ask is not None else last
        mark = (bid + ask) / 2 * TICK if s.best_bid is not None and s.best_ask is not None else dollars(last)
        bids, asks = books[start + len(group) - 1]

        agents = {}
        for n in names:
            p = pos[n]
            assert p["q"] == s.positions[n], (t, n, p["q"], s.positions[n])
            cash = dollars(s.cash[n])
            equity = cash + p["q"] * mark
            unreal = p["q"] * (mark - p["entry"]) if p["q"] else 0.0
            profit = equity - initial
            if not args.raw:
                # what an agent that never trades would have made, taken out of the open profit
                hold = POSITION * (mark - dollars(START_PRICE))
                profit -= hold
                unreal -= hold
            assert abs(profit - (unreal + p["realized"])) < 0.05, (t, n, profit, unreal, p["realized"])
            agents[n] = {
                "initial_capital": initial, "cash": round(cash, 2), "equity": round(equity, 2),
                "profit": round(profit, 2), "trades": closed_count[n],
                "positions": {ASSET: {
                    "side": "flat" if p["q"] == 0 else ("long" if p["q"] > 0 else "short"),
                    "qty": abs(p["q"]), "entry": round(p["entry"], 2) if p["q"] else None,
                    "unrealized_pnl": round(unreal, 2), "realized_pnl": round(p["realized"], 2),
                }},
            }
        ids_now = {x["id"] for x in new_trades}
        frame = {
            "t": t,
            "fundamental": dollars(s.fundamental) if s.fundamental is not None else None,
            "assets": {ASSET: {
                "last": dollars(last), "best_bid": dollars(bid), "best_ask": dollars(ask),
                "volume_total": volume_total, "volume_window": sum(q for _, q in window),
                "book": {"bids": bids, "asks": asks},
            }},
            "agents": agents,
            "trades": new_trades,
        }
        closed_ids = [i for i in closed_ids if i not in ids_now]
        if closed_ids:
            frame["closed_ids"] = closed_ids
        if closed_trades:
            frame["closed_trades"] = closed_trades
        frames.append(frame)

    out = pathlib.Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "site" / "static", out)
    fx = out / "fixtures"
    for f in fx.glob("*.json"):
        f.unlink()

    def write(name, data):
        (fx / name).write_text(json.dumps(data, separators=(",", ":")))

    minutes = args.steps * 100 / 60_000
    write("experiment_example.json", {
        "title": f"Default market, seed {args.seed}",
        "subtitle": f"{len(names)} agents on one simulated stock, {args.steps:,} steps of 100 ms ({minutes:.1f} minutes).",
        "markets_intro": "One simulated stock on our own exchange. The price starts at $100.00 and the tick is $0.01.",
        "markets": [{"asset": ASSET, "kind": "Simulated", "name": "Simulated stock",
                     "description": "Its fundamental value moves at random, about 2 percent a day. Only the value traders see it."}],
        "agents_intro": "Each agent starts with $100,000 in cash and 1,000 shares, $200,000 in all. " + (
            "The leaderboard ranks them by profit, counting shares at the mid price." if args.raw else
            "Profit here is profit against holding: what the agent made minus what it would have made "
            "by keeping its starting 1,000 shares and never trading. Shares are counted at the mid price."),
    })
    write("frame_example.json", frames[0])
    write("history_example.json", {"candles": {ASSET: {k: [] for k in INTERVALS}}, "recent_trades": []})
    write("agents_example.json", info)
    write("profit_history_example.json", {ASSET: {"started": 0, "now": frames[0]["t"],
                                                  "agents": {n: {"started": 0, "points": [[0, 0.0]]} for n in names}}})
    write("replay_example.json", {"fps": 1000 // (100 * STEPS_PER_FRAME), "start_t": frames[0]["t"],
                                  "init": {"recent_trades": []}, "frames": frames})
    sim.recorder.save(out / "snapshots.json")

    final = frames[-1]
    ranked = sorted(final["agents"].items(), key=lambda kv: -kv[1]["profit"])
    print("frames", len(frames), "trades", next_id - 1, "refused", refused_total, "liquidations", liquidations_total)
    print("final price", final["assets"][ASSET]["last"], "fundamental", final["fundamental"])
    print("top", [(n, a["profit"]) for n, a in ranked[:3]], "bottom", [(n, a["profit"]) for n, a in ranked[-3:]])
    print("replay MB", round((fx / "replay_example.json").stat().st_size / 1e6, 1))


if __name__ == "__main__":
    main()
