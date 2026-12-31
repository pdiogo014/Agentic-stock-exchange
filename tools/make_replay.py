"""Records a replay of the exchange: frames at 5 per second, starting from the static example frame.
Not the real simulator. It only has to produce frames that are coherent (equity, profit, book, trades)."""
import collections
import json
import pathlib
import random

random.seed(11)
SRC = pathlib.Path(__file__).resolve().parent.parent / "site" / "static" / "fixtures"
OUT = [SRC]
FPS, SECONDS = 5, 600
DT = 1000 // FPS
TICK = {"SIM": 0.05, "BTCUSDT": 0.1}
ND = {"SIM": 2, "BTCUSDT": 1}
QTY_D = {"SIM": 0, "BTCUSDT": 2}
QTYS = {"SIM": [5, 8, 10, 12, 15, 20, 25, 30], "BTCUSDT": [0.01, 0.02, 0.05, 0.1]}
CAP = {"SIM": 6000.0, "BTCUSDT": 12000.0}
SKIP_BTC = {"mean_reversion": False}
THR = {"SIM": 0.2, "BTCUSDT": 3.5}
STEP_P = {"SIM": 0.16, "BTCUSDT": 0.5}  # chance per frame that the quote moves
# our bots trade rarely: chance per frame to act when flat (entry) and when holding a position (exit check)
ACT = {"momentum": 0.004, "mean_reversion": 0.004, "market_maker": 0.012, "noise_1": 0.006}
ACT_HOLD = 0.04
BOT_VS_BOT = 0.1      # share of our fills whose counterparty is another one of our bots; the rest are not ours (null)
PASSIVE = 0.5         # the market maker is often the passive side, hit by an outside aggressor
EXT_P = {"SIM": 0.3, "BTCUSDT": 0.35}  # chance per frame of a trade between others, which only moves price and volume

frame0 = json.loads((SRC / "frame_example.json").read_text())
hist = json.loads((SRC / "history_example.json").read_text())
info = json.loads((SRC / "agents_example.json").read_text())
profit = json.loads((SRC / "profit_history_example.json").read_text())
names = list(frame0["agents"])
assets = list(frame0["assets"])
T0, REAL0 = frame0["t"], frame0["real_t"]
INITIAL = frame0["agents"][names[0]]["initial_capital"]


def snap(a, p):
    return round(round(p / TICK[a]) * TICK[a], ND[a])


# ---------- initial state from the static frame ----------
cash = {n: frame0["agents"][n]["cash"] for n in names}
realized_total = {n: {a: frame0["agents"][n]["positions"][a]["realized_pnl"] for a in assets} for n in names}
pos = {n: {} for n in names}
for n in names:
    for a in assets:
        p = frame0["agents"][n]["positions"][a]
        q = 0.0 if p["side"] == "flat" else (p["qty"] if p["side"] == "long" else -p["qty"])
        pos[n][a] = {"q": q, "entry": p["entry"] or 0.0, "open_t": T0 - random.randint(20000, 120000), "peak": abs(q), "tpnl": 0.0}
closed_count = {n: frame0["agents"][n]["trades"] for n in names}

mkt = {}
for a in assets:
    x = frame0["assets"][a]
    n_levels = len(x["book"]["bids"])
    mkt[a] = {
        "bid": x["best_bid"], "spread": round((x["best_ask"] - x["best_bid"]) / TICK[a]),
        "last": x["last"], "vol_total": x["volume_total"],
        "bids": [lvl[1] for lvl in x["book"]["bids"]], "asks": [lvl[1] for lvl in x["book"]["asks"]],
        "mids": collections.deque([(x["best_bid"] + x["best_ask"]) / 2] * 600, maxlen=600),
        "window": collections.deque(),  # (t, qty) for the rolling volume
        "vol_window": x["volume_window"],
    }
    mkt[a]["window"].append((T0, x["volume_window"]))


def rand_size(a):
    return random.randint(10, 250) if a == "SIM" else round(random.uniform(0.2, 4.0), 2)


def ask(a):
    m = mkt[a]
    return round(m["bid"] + m["spread"] * TICK[a], ND[a])


def mid(a):
    m = mkt[a]
    return m["bid"] + m["spread"] * TICK[a] / 2


# ---------- trades list with ids; status of each fill follows the aggressor's position ----------
init_trades = sorted(hist["recent_trades"] + frame0["trades"], key=lambda t: t["t"])
next_id = 1
open_fills = collections.defaultdict(list)  # (agent, asset) -> ids of fills that still hold a position
for t in init_trades:
    t["id"] = next_id; next_id += 1
    if t["status"] == "open":
        who = t["buyer"] if (t["buyer"] and not t["seller"]) else t["seller"] if (t["seller"] and not t["buyer"]) else (t["buyer"] if t["side"] == "buy" else t["seller"])
        open_fills[(who, t["asset"])].append(t["id"])


def apply_fill(agent, asset, side, qty, price, t, closed_out, closed_ids):
    p = pos[agent][asset]
    signed = qty if side == "buy" else -qty
    cash[agent] -= signed * price
    q = p["q"]
    new_q = round(q + signed, 8)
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
    realized_total[agent][asset] += pnl
    p["tpnl"] += pnl
    if new_q == 0 or (new_q > 0) != (q > 0):
        closed_out.append({
            "agent": agent, "asset": asset, "side": "long" if q > 0 else "short", "qty": round(p["peak"], QTY_D[asset]),
            "entry_t": p["open_t"], "entry_price": round(p["entry"], ND[asset]), "exit_t": t,
            "exit_price": price, "pnl": round(p["tpnl"], 2),
        })
        closed_count[agent] += 1
        closed_ids.extend(open_fills.pop((agent, asset), []))
        if new_q != 0:  # flipped: the rest opens a new position
            p.update(entry=price, open_t=t, peak=abs(new_q), tpnl=0.0)
    p["q"] = new_q


def decide(agent, asset, t):
    """What the agent wants to do now on this asset: (side, qty) or None. Only market orders."""
    p = pos[agent][asset]
    m = mkt[asset]
    mids = m["mids"]
    now = mids[-1]
    held_s = (t - p["open_t"]) / 1000
    drift = now - mids[-51]
    dev = now - sum(list(mids)[-300:]) / 300
    thr = THR[asset]
    if p["q"] != 0:
        close = "sell" if p["q"] > 0 else "buy"
        if agent == "momentum" and held_s > 15 and (drift * p["q"] < 0 or held_s > 80):
            return close, abs(p["q"])
        if agent == "mean_reversion" and (abs(dev) < thr * 0.3 or held_s > 100):
            return close, abs(p["q"])
        if agent == "market_maker" and held_s > 6 and random.random() < 0.5:
            return close, abs(p["q"])
        if agent == "noise_1" and held_s > 10 and random.random() < 0.2:
            return close, abs(p["q"])
        return None
    qty = random.choice(QTYS[asset])
    if agent == "momentum" and abs(drift) > thr:
        return ("buy" if drift > 0 else "sell"), qty
    if agent == "mean_reversion" and abs(dev) > thr:
        return ("sell" if dev > 0 else "buy"), qty
    if agent == "market_maker":
        return random.choice(["buy", "sell"]), qty
    if agent == "noise_1":
        return random.choice(["buy", "sell"]), qty
    return None


def marked(frame_agents_out=None):
    pass


frames = []


def build_frame(t, k, new_trades, closed_ids, closed_trades):
    f_assets = {}
    for a in assets:
        m = mkt[a]
        b = m["bid"]; s = m["spread"] * TICK[a]
        bids = [[round(b - i * TICK[a], ND[a]), m["bids"][i]] for i in range(len(m["bids"]))]
        asks = [[round(b + s + i * TICK[a], ND[a]), m["asks"][i]] for i in range(len(m["asks"]))]
        f_assets[a] = {
            "last": m["last"], "best_bid": round(b, ND[a]), "best_ask": ask(a),
            "volume_total": round(m["vol_total"], QTY_D[a]), "volume_window": round(m["vol_window"], QTY_D[a]),
            "book": {"bids": bids, "asks": asks},
        }
    f_agents = {}
    for n in names:
        eq = cash[n]
        positions = {}
        for a in assets:
            p = pos[n][a]
            q = p["q"]
            mm = mid(a)
            unreal = q * (mm - p["entry"]) if q else 0.0
            eq += q * mm
            positions[a] = {
                "side": "flat" if q == 0 else ("long" if q > 0 else "short"),
                "qty": round(abs(q), QTY_D[a]),
                "entry": round(p["entry"], ND[a]) if q else None,
                "unrealized_pnl": round(unreal, 2),
                "realized_pnl": round(realized_total[n][a], 2),
            }
        f_agents[n] = {
            "initial_capital": INITIAL, "cash": round(cash[n], 2), "equity": round(eq, 2),
            "profit": round(eq - INITIAL, 2), "trades": closed_count[n], "positions": positions,
        }
    fr = {"t": t, "real_t": REAL0 + (t - T0), "assets": f_assets, "agents": f_agents, "trades": new_trades}
    if closed_ids:
        fr["closed_ids"] = closed_ids
    if closed_trades:
        fr["closed_trades"] = closed_trades
    return fr


f0 = build_frame(T0, 0, [], [], [])
# the first frame is the static one, to the cent
for n in names:
    assert abs(f0["agents"][n]["equity"] - frame0["agents"][n]["equity"]) < 0.02, (n, f0["agents"][n]["equity"], frame0["agents"][n]["equity"])
frames.append(f0)

n_frames = FPS * SECONDS
for k in range(1, n_frames + 1):
    t = T0 + k * DT
    new_trades, closed_ids, closed_trades = [], [], []

    # 1. the quote moves
    for a in assets:
        m = mkt[a]
        steps = 0
        if random.random() < STEP_P[a]:
            steps = random.choice([-1, 1]) * (1 if a == "SIM" else random.randint(1, 3))
            m["bid"] = round(m["bid"] + steps * TICK[a], ND[a])
            if steps > 0:   # quote up: asks thin out at the front, bids gain a new front level
                for side, front in (("bids", True), ("asks", False)):
                    for _ in range(steps):
                        if front: m[side].insert(0, rand_size(a)); m[side].pop()
                        else: m[side].pop(0); m[side].append(rand_size(a))
            else:
                for side, front in (("bids", False), ("asks", True)):
                    for _ in range(-steps):
                        if front: m[side].insert(0, rand_size(a)); m[side].pop()
                        else: m[side].pop(0); m[side].append(rand_size(a))
        for side in ("bids", "asks"):
            for i, v in enumerate(m[side]):
                if random.random() < 0.15:
                    nv = v * random.uniform(0.8, 1.2)
                    m[side][i] = max(5, int(nv)) if a == "SIM" else max(0.1, round(nv, 2))
        m["mids"].append(mid(a))
        m["last"] = min(max(m["last"], round(m["bid"], ND[a])), ask(a))

    # 2a. trades between others: they move the last price and the volume, and are not recorded as trades
    for a in assets:
        if random.random() < EXT_P[a]:
            m = mkt[a]
            qty = random.randint(5, 80) if a == "SIM" else round(random.uniform(0.01, 0.6), 2)
            m["last"] = ask(a) if random.random() < 0.5 else round(m["bid"], ND[a])
            m["vol_total"] += qty
            m["window"].append((t, qty))

    # 2b. our agents act
    for n in names:
        a = random.choice(assets)
        flat = pos[n][a]["q"] == 0
        if random.random() > (ACT[n] if flat else ACT_HOLD):
            continue
        d = decide(n, a, t)
        if not d:
            continue
        side, qty = d
        m = mkt[a]
        # who is the aggressor: the market maker is often hit by an outside order
        passive = n == "market_maker" and random.random() < PASSIVE
        agg_side = ("sell" if side == "buy" else "buy") if passive else side
        price = ask(a) if agg_side == "buy" else round(m["bid"], ND[a])
        cp = None
        if not passive and random.random() < BOT_VS_BOT:
            cp = random.choice([x for x in names if x != n])
        buyer, seller = (n, cp) if side == "buy" else (cp, n)
        if passive:
            buyer, seller = (n, None) if side == "buy" else (None, n)
        # exposure cap for our sides
        ok = True
        for who, sgn in ((buyer, 1), (seller, -1)):
            if who and abs(pos[who][a]["q"] + sgn * qty) * price > CAP[a]:
                ok = False
        if not ok:
            continue
        if buyer: apply_fill(buyer, a, "buy", qty, price, t, closed_trades, closed_ids)
        if seller: apply_fill(seller, a, "sell", qty, price, t, closed_trades, closed_ids)
        m["last"] = price
        m["vol_total"] += qty
        m["window"].append((t, qty))
        # status of this fill follows the position of our bot on it (the aggressor if both sides are ours)
        q_now = pos[n][a]["q"]
        held = q_now != 0 and (q_now > 0) == (side == "buy")
        tr = {"id": next_id, "t": t, "asset": a, "price": price, "qty": qty, "side": agg_side,
              "buyer": buyer, "seller": seller, "status": "open" if held else "closed"}
        next_id += 1
        if held:
            open_fills[(n, a)].append(tr["id"])
        new_trades.append(tr)

    # 3. rolling volume window, 60 s
    for a in assets:
        m = mkt[a]
        while m["window"] and m["window"][0][0] < t - 60000:
            m["window"].popleft()
        m["vol_window"] = sum(q for _, q in m["window"])

    # a fill closed in this very frame must not be reported as closed later: drop ids that are in new_trades closed already
    closed_ids = [i for i in closed_ids if i not in {x["id"] for x in new_trades}]
    frames.append(build_frame(t, k, new_trades, closed_ids, closed_trades))

# ---------- checks ----------
for fr in frames:
    for a, x in fr["assets"].items():
        assert x["best_bid"] < x["best_ask"], (fr["t"], a)
        assert [l[0] for l in x["book"]["bids"]] == sorted([l[0] for l in x["book"]["bids"]], reverse=True)
        assert [l[0] for l in x["book"]["asks"]] == sorted(l[0] for l in x["book"]["asks"])
        assert x["book"]["bids"][0][0] == x["best_bid"] and x["book"]["asks"][0][0] == x["best_ask"]
        assert x["best_bid"] <= x["last"] <= x["best_ask"], (fr["t"], a, x["last"], x["best_bid"], x["best_ask"])
    for n, ag in fr["agents"].items():
        pr = sum(p["unrealized_pnl"] + p["realized_pnl"] for p in ag["positions"].values())
        assert abs(ag["profit"] - pr) < 0.03, (fr["t"], n, ag["profit"], pr)
    for tr in fr["trades"]:
        x = fr["assets"][tr["asset"]]
        assert tr["price"] == (x["best_ask"] if tr["side"] == "buy" else x["best_bid"]), tr
        assert tr["buyer"] or tr["seller"], tr  # a trade without one of our bots does not exist here
n_trades = sum(len(f["trades"]) for f in frames)
n_closed = sum(len(f.get("closed_trades", [])) for f in frames)
open_now = {n: {a: pos[n][a]["q"] for a in assets} for n in names}
print("frames", len(frames), "fills", n_trades, "closed trades", n_closed)
print("final profit", {n: frames[-1]["agents"][n]["profit"] for n in names})
print("trades per asset", {a: sum(1 for f in frames for t in f["trades"] if t["asset"] == a) for a in assets})

replay = {"fps": FPS, "start_t": T0, "init": {"recent_trades": init_trades}, "frames": frames}
for d in OUT:
    d.mkdir(exist_ok=True)
    (d / "replay_example.json").write_text(json.dumps(replay, separators=(",", ":")))
print("size MB", round((OUT[0] / "replay_example.json").stat().st_size / 1e6, 2))
