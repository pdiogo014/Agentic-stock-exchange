"""Generates the example frame, history, agents and profit curves used by the site (fake data, not the simulator)."""
import bisect
import json
import math
import pathlib
import random

random.seed(7)
DAY = 86400000
T = 30 * DAY + 6 * 3600000 + 10 * 60000 + 3400  # 30d 06:10:03.400 since the simulation started
TICK = {"SIM": 0.05, "BTCUSDT": 0.1}
ND = {"SIM": 2, "BTCUSDT": 1}
LAST = {"SIM": 100.10, "BTCUSDT": 97250.5}
INITIAL = 10000.0

# ---------- price history: one 10 s path over the whole run, aggregated into candles ----------
def snap(a, p):
    return round(round(p / TICK[a]) * TICK[a], ND[a])


STEP = 10000
SD10 = {"SIM": 0.035, "BTCUSDT": 2.9}
INTERVALS = {"1m": 60000, "5m": 300000, "15m": 900000, "1h": 3600000, "4h": 14400000, "1d": DAY}
LIMITS = {"1m": 1440, "5m": 2016, "15m": 2880, "1h": None, "4h": None, "1d": None}  # bars sent per interval


def aggregate(rows, size):
    """rows = [t, o, h, l, c, v] sorted by t; groups them into bars of `size` ms."""
    out = {}
    for t, o, h, l, c, v in rows:
        k = t // size * size
        if k not in out:
            out[k] = [k, o, h, l, c, v]
        else:
            r = out[k]
            r[2] = max(r[2], h); r[3] = min(r[3], l); r[4] = c; r[5] += v
    return list(out.values())


all_prices, candles = {}, {}
for a, last in LAST.items():
    times = list(range(0, T, STEP)) + [T]
    raw, p = [], 0.0
    for _ in times:
        raw.append(p); p += random.gauss(0, SD10[a])
    shift = last - raw[-1]
    prices = [snap(a, v + shift) for v in raw]
    assert prices[-1] == last, (a, prices[-1])
    all_prices[a] = [[t, v] for t, v in zip(times, prices)]
    vol = (lambda: random.randint(5, 60)) if a == "SIM" else (lambda: round(random.uniform(0.02, 0.4), 2))
    base = [[t, v, v, v, v, vol()] for t, v in all_prices[a]]  # 10 s points as one-point bars
    bars = {"1m": aggregate(base, INTERVALS["1m"])}
    for iv in ("5m", "15m", "1h", "4h", "1d"):
        bars[iv] = aggregate(bars["1m"], INTERVALS[iv])
    candles[a] = {}
    for iv, rows in bars.items():
        rows = rows[-LIMITS[iv]:] if LIMITS[iv] else rows
        candles[a][iv] = [[t, o, h, l, c, round(v, 2)] for t, o, h, l, c, v in rows]
    assert candles[a]["1m"][-1][4] == last and candles[a]["1d"][-1][4] == last
_times = {a: [t for t, _ in v] for a, v in all_prices.items()}


def price_at(a, t):
    i = bisect.bisect_left(_times[a], t)
    cand = [j for j in (i - 1, i) if 0 <= j < len(_times[a])]
    return all_prices[a][min(cand, key=lambda j: abs(_times[a][j] - t))][1]


# ---------- market state at time T ----------
assets = {
    "SIM": {
        "last": 100.10, "best_bid": 100.00, "best_ask": 100.10,
        "volume_total": 18450, "volume_window": 1240,
        "book": {
            "bids": [[100.00, 120], [99.95, 85], [99.90, 140], [99.85, 60], [99.80, 200]],
            "asks": [[100.10, 95], [100.15, 70], [100.20, 130], [100.25, 90], [100.30, 160]],
        },
    },
    "BTCUSDT": {
        "last": 97250.5, "best_bid": 97250.4, "best_ask": 97250.5,
        "volume_total": 42.35, "volume_window": 3.1,
        "book": {
            "bids": [[97250.4, 1.20], [97250.3, 0.80], [97250.2, 2.10], [97250.1, 0.55], [97250.0, 3.40]],
            "asks": [[97250.5, 0.95], [97250.6, 1.40], [97250.7, 0.60], [97250.8, 2.25], [97250.9, 1.10]],
        },
    },
}
mid = {a: (v["best_bid"] + v["best_ask"]) / 2 for a, v in assets.items()}

# ---------- agents ----------
spec = {
    "momentum": {
        "label": "Momentum follower", "kind": "rules", "style": "momentum", "n": 7, "btc_start": T - 9 * DAY, "edge": 1.0, "p_sim": 0.6, "hold": (10, 40),
        "qty": {"SIM": [20, 30, 40], "BTCUSDT": [0.05, 0.1, 0.2]},
        "pos": {"SIM": ("long", 40, 99.60), "BTCUSDT": None},
        "description": "Buys when the price has been rising and sells short when it has been falling, betting that the move continues.",
        "looks_for": "A price change over the last seconds that is large compared with recent volatility. It exits when the move fades, when a stop loss is hit, or after a time limit."},
    "mean_reversion": {
        "label": "Mean reversion", "kind": "rules", "style": "reversion", "n": 6, "btc_start": T - 5 * DAY, "edge": -0.2, "p_sim": 0.55, "hold": (10, 50),
        "qty": {"SIM": [15, 20, 30], "BTCUSDT": [0.05, 0.1]},
        "pos": {"SIM": ("short", 30, 100.40), "BTCUSDT": ("long", 0.05, 97180.0)},
        "description": "Buys after a sharp drop and sells short after a sharp rise, betting that the price returns to its recent average.",
        "looks_for": "A price far from its moving average, about one and a half standard deviations. It exits when the price comes back near the average or when a stop loss is hit."},
    "market_maker": {
        "label": "Market maker", "kind": "rules", "style": "random", "n": 41, "btc_start": T - 9 * DAY, "edge": 0.6, "p_sim": 0.65, "hold": (3, 15),
        "qty": {"SIM": [3, 5, 8, 12], "BTCUSDT": [0.01, 0.02]},
        "pos": {"SIM": ("long", 12, 100.02), "BTCUSDT": ("short", 0.02, 97252.0)},
        "description": "Keeps buy and sell orders on both sides of the book and earns the spread, trying to stay close to zero inventory.",
        "looks_for": "Fills on both sides. It moves its quotes against its inventory and widens them when volatility rises."},
    "noise_1": {
        "label": "Random trader", "kind": "noise", "style": "random", "n": 19, "btc_start": T - 9 * DAY, "edge": -0.5, "p_sim": 0.5, "hold": (5, 60),
        "qty": {"SIM": [5, 10, 20], "BTCUSDT": [0.01, 0.02, 0.05]},
        "pos": {"SIM": None, "BTCUSDT": None},
        "description": "Trades at random. It is the baseline: an agent that cannot beat it has no edge.",
        "looks_for": "Nothing. Entries and exits are random."},
}


def make_closed_trades(s):
    out = []
    for _ in range(s["n"]):
        a = "SIM" if random.random() < s["p_sim"] else "BTCUSDT"
        qty = random.choice(s["qty"][a])
        dur = random.randint(*s["hold"]) * 1000
        lo = (s["btc_start"] if a == "BTCUSDT" else 0) + 15000
        entry_t = random.randint(lo, T - 20000 - dur)
        exit_t = entry_t + dur
        move = price_at(a, entry_t) - price_at(a, entry_t - 12000)
        if s["style"] == "momentum":
            side = "long" if move >= 0 else "short"
        elif s["style"] == "reversion":
            side = "short" if move >= 0 else "long"
        else:
            side = random.choice(["long", "short"])
        sign = 1 if side == "long" else -1
        entry = snap(a, price_at(a, entry_t))
        exit_ = snap(a, price_at(a, exit_t) + sign * random.gauss(s["edge"], 1.0) * TICK[a])
        out.append({"asset": a, "side": side, "qty": qty,
                    "entry_t": entry_t, "entry_price": entry,
                    "exit_t": exit_t, "exit_price": exit_,
                    "pnl": round(sign * qty * (exit_ - entry), 2)})
    return sorted(out, key=lambda x: x["exit_t"])


agents, info = {}, {}
for name, s in spec.items():
    closed = make_closed_trades(s)
    realized = {a: round(sum(t["pnl"] for t in closed if t["asset"] == a), 2) for a in assets}
    cash = INITIAL + sum(realized.values())
    positions, marked = {}, 0.0
    for a, p in s["pos"].items():
        if p is None:
            positions[a] = {"side": "flat", "qty": 0, "entry": None,
                            "unrealized_pnl": 0.0, "realized_pnl": realized[a]}
            continue
        side, qty, entry = p
        sign = 1 if side == "long" else -1
        cash -= sign * qty * entry
        marked += sign * qty * mid[a]
        positions[a] = {"side": side, "qty": qty, "entry": entry,
                        "unrealized_pnl": round(sign * qty * (mid[a] - entry), 2),
                        "realized_pnl": realized[a]}
    equity = cash + marked
    agents[name] = {"initial_capital": INITIAL, "cash": round(cash, 2),
                    "equity": round(equity, 2), "profit": round(equity - INITIAL, 2),
                    "trades": len(closed), "positions": positions}
    info[name] = {"label": s["label"], "kind": s["kind"], "description": s["description"],
                  "looks_for": s["looks_for"], "closed_trades": closed}

# only trades with one of our bots on them exist; the other side is null when it is not ours
trades = [
    {"t": T - 150, "asset": "SIM", "price": 100.10, "qty": 15, "side": "buy", "buyer": "momentum", "seller": None},
    {"t": T - 90, "asset": "BTCUSDT", "price": 97250.4, "qty": 0.01, "side": "sell", "buyer": None, "seller": "noise_1"},
    {"t": T - 20, "asset": "SIM", "price": 100.00, "qty": 8, "side": "sell", "buyer": None, "seller": "mean_reversion"},
]
frame = {"t": T, "real_t": 1796910603400, "assets": assets, "agents": agents, "trades": trades}

# older market trades for the trades list (the real server would send these on connect)
names = list(agents)
recent, tt = [], T - 290000
while True:
    tt += random.randint(8000, 30000)
    if tt >= T - 5000:
        break
    a = random.choice(["SIM", "BTCUSDT"])
    buyer, seller = random.sample(names, 2)
    recent.append({"t": tt, "asset": a, "price": snap(a, price_at(a, tt)),
                   "qty": random.randint(3, 25) if a == "SIM" else random.choice([0.01, 0.02, 0.03, 0.05]),
                   "side": random.choice(["buy", "sell"]), "buyer": buyer, "seller": seller})

# our bots trade rarely and most counterparties are not ours (own generator, so the draws above do not change)
_rng = random.Random(5)
_kept = []
for _r in recent:
    if _rng.random() < 0.5:
        continue
    if _rng.random() < 0.85:
        _r[_rng.choice(["buyer", "seller"])] = None
    _kept.append(_r)
recent = _kept

# ---------- profit curves per agent and market ----------
SIGMA_H = {"momentum": 0.9, "mean_reversion": 0.6, "market_maker": 0.25, "noise_1": 0.5}


def make_curve(start, target, sigma_h):
    grid = [start]
    t = ((start // 3600000) + 1) * 3600000
    while t < T - DAY:
        grid.append(t); t += 3600000
    t = ((T - DAY) // 300000 + 1) * 300000
    while t < T:
        grid.append(t); t += 300000
    grid.append(T)
    raw = [0.0]
    for i in range(1, len(grid)):
        dt_h = (grid[i] - grid[i - 1]) / 3600000
        raw.append(raw[-1] + random.gauss(0, sigma_h * math.sqrt(dt_h)))
    span = grid[-1] - grid[0]
    vals = [raw[i] + (target - raw[-1]) * (grid[i] - grid[0]) / span for i in range(len(grid))]
    out = [[t, round(v, 2)] for t, v in zip(grid, vals)]
    out[0][1] = 0.0
    out[-1][1] = round(target, 2)
    return out


profit_history = {a: {"started": (0 if a == "SIM" else T - 9 * DAY), "now": T, "agents": {}} for a in assets}
for name, s_ in spec.items():
    for a in assets:
        start = 0 if a == "SIM" else s_["btc_start"]
        pos = agents[name]["positions"][a]
        target = pos["realized_pnl"] + pos["unrealized_pnl"]
        profit_history[a]["agents"][name] = {"started": start, "points": make_curve(start, target, SIGMA_H[name])}

# ---------- checks ----------
for a, v in assets.items():
    b, k = v["book"]["bids"], v["book"]["asks"]
    assert b[0][0] == v["best_bid"] and k[0][0] == v["best_ask"] and v["best_bid"] < v["best_ask"]
    assert all(b[i][0] > b[i + 1][0] for i in range(len(b) - 1))
    assert all(k[i][0] < k[i + 1][0] for i in range(len(k) - 1))
    assert v["volume_window"] <= v["volume_total"]
for n, ag in agents.items():
    pos_val = sum((1 if p["side"] == "long" else -1) * p["qty"] * mid[a]
                  for a, p in ag["positions"].items() if p["side"] != "flat")
    assert abs(ag["equity"] - (ag["cash"] + pos_val)) < 0.02, n
    pnl = sum(p["unrealized_pnl"] + p["realized_pnl"] for p in ag["positions"].values())
    assert abs(ag["profit"] - pnl) < 0.02, n
    closed = info[n]["closed_trades"]
    assert len(closed) == ag["trades"]
    for a in assets:
        assert abs(sum(t["pnl"] for t in closed if t["asset"] == a) - ag["positions"][a]["realized_pnl"]) < 0.011
    assert all(t["exit_t"] > t["entry_t"] and t["exit_t"] < T for t in closed)
for a in assets:
    for n, ag in agents.items():
        pos = ag["positions"][a]
        end = profit_history[a]["agents"][n]["points"][-1][1]
        assert abs(end - (pos["realized_pnl"] + pos["unrealized_pnl"])) < 0.011, (a, n)
        pts = profit_history[a]["agents"][n]["points"]
        assert all(pts[i][0] < pts[i + 1][0] for i in range(len(pts) - 1)), (a, n)
for n, i_ in info.items():
    for t in i_["closed_trades"]:
        if t["asset"] == "BTCUSDT":
            assert t["entry_t"] >= spec[n]["btc_start"], n
for tr in trades:
    v = assets[tr["asset"]]
    assert tr["price"] == (v["best_ask"] if tr["side"] == "buy" else v["best_bid"])

# status of each fill: "open" while the position it created is still held by the aggressor, else "closed"
def _status(tr, recent_fill):
    ag = tr["buyer"] if (tr["buyer"] and tr["seller"] is None) else tr["seller"] if (tr["seller"] and tr["buyer"] is None) else (tr["buyer"] if tr["side"] == "buy" else tr["seller"])
    bot_side = "buy" if ag == tr["buyer"] else "sell"
    pos = agents[ag]["positions"][tr["asset"]]
    held = pos["side"] == ("long" if bot_side == "buy" else "short")
    return "open" if (held and not recent_fill) else "closed"


for _t in trades:
    _t["status"] = _status(_t, False)
for _t in recent:
    _t["status"] = "closed"

# ---------- write ----------
for d in (pathlib.Path(__file__).resolve().parent.parent / "site" / "static" / "fixtures",):
    p = pathlib.Path(d)
    p.mkdir(parents=True, exist_ok=True)
    (p / "frame_example.json").write_text(json.dumps(frame, indent=2))
    (p / "history_example.json").write_text(json.dumps({"candles": candles, "recent_trades": recent}))
    (p / "agents_example.json").write_text(json.dumps(info, indent=1))
    (p / "profit_history_example.json").write_text(json.dumps(profit_history, separators=(",", ":")))

print("ok")
for n, ag in sorted(agents.items(), key=lambda kv: -kv[1]["profit"]):
    c = info[n]["closed_trades"]
    print(f'{n:15s} profit {ag["profit"]:8.2f} equity {ag["equity"]:10.2f} closed {len(c):2d} wins {sum(t["pnl"] > 0 for t in c)}')


# ---------- every open position must have the trades that opened it in the history ----------
# The frame says which positions are open at the start, but the random history above does not contain the fills
# that built them. Add those fills (as the aggressor, no outside counterparty) so that no trade ever closes
# something we have not seen opening. Prices are chosen so the average entry matches the position.
def _bot(t):
    return t["buyer"] if (t["buyer"] and not t["seller"]) else t["seller"] if (t["seller"] and not t["buyer"]) else (t["buyer"] if t["side"] == "buy" else t["seller"])


def _add_opening_fills(fixtures):
    rnd = random.Random(21)
    tick = {"SIM": 0.05, "BTCUSDT": 0.1}
    nd = {"SIM": 2, "BTCUSDT": 1}
    qd = {"SIM": 0, "BTCUSDT": 2}
    fr = json.loads((fixtures / "frame_example.json").read_text())
    hi = json.loads((fixtures / "history_example.json").read_text())
    t0 = fr["t"]
    trades = hi["recent_trades"] + fr["trades"]
    used = {t["t"] for t in trades}
    added = []
    for agent, ag in fr["agents"].items():
        for asset, p in ag["positions"].items():
            if p["side"] == "flat":
                continue
            side = "buy" if p["side"] == "long" else "sell"
            have = [t for t in trades if t["status"] == "open" and _bot(t) == agent and t["asset"] == asset and t["side"] == side]
            held_q = sum(t["qty"] for t in have)
            held_v = sum(t["qty"] * t["price"] for t in have)
            gap = round(p["qty"] - held_q, qd[asset])
            if gap <= 0:
                continue
            price = round(round(((p["qty"] * p["entry"] - held_v) / gap) / tick[asset]) * tick[asset], nd[asset])
            tt = min([t["t"] for t in have] + [t0 - 60000]) - rnd.randint(8000, 60000)
            while tt in used:
                tt -= 100
            used.add(tt)
            added.append({"t": tt, "asset": asset, "price": price, "qty": gap, "side": side,
                          "buyer": agent if side == "buy" else None, "seller": agent if side == "sell" else None, "status": "open"})
    hi["recent_trades"] = sorted(hi["recent_trades"] + added, key=lambda t: t["t"])
    (fixtures / "history_example.json").write_text(json.dumps(hi))


for _d in (pathlib.Path(__file__).resolve().parent.parent / "site" / "static" / "fixtures",):
    _add_opening_fills(_d)
