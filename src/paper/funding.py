"""Paper trading of the jump after a funding payment: the rule, on the real quotes of Binance.

Nothing here connects or sends anything. tools/paper_funding.py collects the quotes around
a payment, and the functions below say what the strategy would have done with them.

The rule: a contract pays a funding of 1 percent or more. Once the price has moved by a
quarter of that rate in the direction of the side that paid, go with it at market, and
leave one minute after the payment, or before if the price goes 5 percent against us. Both
orders pay the fee. It is the fast strategy of the Research page.
"""
from dataclasses import dataclass

MIN_RATE = 0.01
MOVED = 0.25  # share of the rate the price must have moved
HOLD_MS = 20  # and for how long, so that one odd quote is not a signal
WAIT_MS = 5_000  # after this, no jump came
EXIT_MS = 60_000  # after the payment
FEE = 0.0005  # of the value of each order
SHARE = 0.1  # of the account in each trade
MOST = 10  # trades at the same payment, so the account is never borrowed
CAPITAL = 10_000
STOP = 0.05  # loss that closes a trade early, chosen with 2025 and checked with 2026
# the accounts: (delay in ms, stop loss). A delay of None is the one this machine really has, the
# others are as if the order arrived that long after the signal. 20 ms stands for a server in
# Tokyo, next to the exchange: a guess, not measured. "no stop" is kept to see if the stop helps
ACCOUNTS = {"real": (None, STOP), "tokyo": (20, STOP), "0.1 s": (100, STOP), "0.5 s": (500, STOP), "no stop": (None, None)}


@dataclass(frozen=True)
class Quote:
    """The best buy and sell price of one contract, with the dollars offered at each.

    time_ms: when it was true, by the clock of the exchange.
    seen_ms: when it reached this machine.
    """

    time_ms: int
    seen_ms: int
    bid: float
    bid_usd: float
    ask: float
    ask_usd: float

    def mid(self):
        return (self.bid + self.ask) / 2


def find_signal(quotes, payment_ms, rate):
    """The quote at which the jump is confirmed, or None."""
    before = [q for q in quotes if q.time_ms < payment_ms]
    if not before:
        return None
    start = before[-1].mid()
    side = 1 if rate > 0 else -1
    since = None
    for q in quotes[len(before):]:
        if q.time_ms > payment_ms + WAIT_MS:
            return None
        if side * (q.mid() / start - 1) < MOVED * abs(rate):
            since = None
            continue
        if since is None:
            since = q.time_ms
        if q.time_ms - since >= HOLD_MS:
            return q
    return None


def fill(quotes, at_ms, buy, usd):
    """The price of a market order that arrives at at_ms, or None if it cannot be known.

    It takes what the best price offers then. If that is not enough it waits for the next
    quotes, and the whole order gets the worst price it needed. That is a little harsh on
    purpose: the levels behind the best one are not in the data.
    """
    i = sum(1 for q in quotes if q.time_ms <= at_ms) - 1
    if i < 0:
        return None
    got, worst = 0, None
    for q in quotes[i:]:
        price, offered = (q.ask, q.ask_usd) if buy else (q.bid, q.bid_usd)
        worst = price if worst is None else (max if buy else min)(worst, price)
        got += offered
        if got >= usd:
            return worst
    return None


def stop_time(quotes, entry, buy, from_ms, stop, send_ms, delay_ms):
    """When the order of the stop loss reaches the exchange, or None if the price never got there.

    It is sent at the first quote that closes the trade with a loss of stop or more, and is
    as late as the entry order. So the loss can be larger than stop.
    """
    side = 1 if buy else -1
    for q in quotes:
        if q.time_ms > from_ms and side * ((q.bid if buy else q.ask) / entry - 1) <= -stop:
            return q.seen_ms + send_ms if delay_ms is None else q.time_ms + delay_ms
    return None


def trade(quotes, payment_ms, rate, usd, send_ms, delay_ms=None, stop=None):
    """What one trade of usd dollars would have made. Returns a dict with:

    result: "traded", "no jump" or "no quotes" (they stopped before the trade was over).
    late_ms, entry, exit, gain (a share of the order, after fees) and stopped, only if traded.

    delay_ms: from the signal to the order at the exchange. None is the real one: the time
    the quote took to get here, plus send_ms for the order to go back.
    stop: close the trade before its time at this loss, as a share of the entry price.
    """
    signal = find_signal(quotes, payment_ms, rate)
    if signal is None:
        complete = quotes and quotes[-1].time_ms > payment_ms + WAIT_MS and quotes[0].time_ms < payment_ms
        return {"result": "no jump" if complete else "no quotes"}
    arrives = signal.seen_ms + send_ms if delay_ms is None else signal.time_ms + delay_ms
    buy = rate > 0
    entry = fill(quotes, arrives, buy, usd)
    # the time of the exit is known from the start, so that order can be sent early
    leave = fill(quotes, payment_ms + EXIT_MS, not buy, usd)
    if entry is None or leave is None or quotes[-1].time_ms < payment_ms + EXIT_MS:
        return {"result": "no quotes"}
    stopped = False
    if stop is not None:
        at = stop_time(quotes, entry, buy, arrives, stop, send_ms, delay_ms)
        early = None if at is None or at >= payment_ms + EXIT_MS else fill(quotes, at, not buy, usd)
        if early is not None:
            leave, stopped = early, True
    gain = (1 if buy else -1) * (leave / entry - 1) - FEE * (1 + leave / entry)
    return {"result": "traded", "late_ms": arrives - signal.time_ms, "entry": entry, "exit": leave, "gain": gain, "stopped": stopped}


def new_account(start):
    """An empty record. start: the first day that counts, as YYYY-MM-DD, in UTC."""
    return {"start": start, "capital": CAPITAL, "payments": 0, "updated": None,
            "accounts": {name: {"equity": CAPITAL, "if_charged": CAPITAL, "days": {}} for name in ACCOUNTS}, "trades": []}


def add_payment(account, payment_ms, day, coins, send_ms):
    """Trade one payment in every account and write it down.

    coins: symbol -> (rate, quotes) of the contracts that paid MIN_RATE or more. With more
    than MOST, the largest rates are taken. if_charged is the same account in the worst
    case: that Binance still charges the funding to whoever enters this soon.
    """
    chosen = sorted(coins, key=lambda s: -abs(coins[s][0]))[:MOST]
    before = {name: dict(a) for name, a in account["accounts"].items()}
    for symbol in chosen:
        rate, quotes = coins[symbol]
        row = {"time_ms": payment_ms, "symbol": symbol, "rate": rate, "side": "buy" if rate > 0 else "sell"}
        for name, (delay, stop) in ACCOUNTS.items():
            usd = SHARE * before[name]["equity"]
            done = trade(quotes, payment_ms, rate, usd, send_ms, delay, stop)
            if done["result"] == "traded":
                done["usd"] = usd * done["gain"]
                here = account["accounts"][name]
                here["equity"] += done["usd"]
                here["if_charged"] += SHARE * before[name]["if_charged"] * (done["gain"] - abs(rate))
            row[name] = done
        account["trades"].append(row)
    for here in account["accounts"].values():
        here["days"][day] = [here["equity"], here["if_charged"]]
    account["payments"] += 1
