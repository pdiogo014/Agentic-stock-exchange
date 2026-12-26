"""Follow every large funding payment of Binance futures, live, and write what the fast
strategy would have made (see src/paper/funding.py).

Only public prices: no account, no key, no orders.

Usage: uv run python tools/paper_funding.py [--out site/static/research/paper.json]
       [--tape data/funding] [--once]

Contracts pay funding on the hour. A little before each hour it asks for the rates. For the
contracts about to pay 1 percent or more it records the best prices from 15 seconds before
to 70 after, and then does the sums. It also keeps the best 20 levels of the book, which the
sums do not use: they are there to find out what larger orders would have paid. The record starts on the next day in UTC, so that it
covers whole days like the slow strategy beside it. --once follows only the next hour, and
counts it from today.
"""
import argparse
import asyncio
import gzip
import json
import logging
import pathlib
import sys
import time
import urllib.request
from datetime import UTC, datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.experiment.result import write_json
from src.paper.funding import MIN_RATE, Quote, add_payment, new_account

REST = "https://fapi.binance.com/fapi/v1/"
STREAM = "wss://fstream.binance.com/public/ws/"  # best prices come only from the public route
HOUR_MS = 3_600_000
LOOK_MS = 25_000  # before the payment: ask who may pay a lot
CONFIRM_MS = 4_000  # before the payment: ask the final rates
AFTER_MS = 70_000
NEAR = 0.8  # record contracts from this share of MIN_RATE, since the rate still moves

log = logging.getLogger("paper_funding")


def now_ms():
    return int(time.time() * 1000)


def day_of(ms):
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d")


def ask(path):
    """JSON from a public address of Binance futures."""
    with urllib.request.urlopen(REST + path, timeout=8) as answer:
        return json.loads(answer.read())


def large(rows, payment_ms, least):
    """symbol -> rate, for the USDT contracts that pay at payment_ms a rate of least or more."""
    out = {}
    for row in rows:
        rate = float(row["lastFundingRate"] or 0)
        if row["symbol"].endswith("USDT") and row["nextFundingTime"] == payment_ms and abs(rate) >= least:
            out[row["symbol"]] = rate
    return out


def parse_quote(raw, seen_ms):
    """One bookTicker message to (symbol, Quote), or None for anything else."""
    m = json.loads(raw)
    if m.get("e") != "bookTicker":
        return None
    bid, ask_ = float(m["b"]), float(m["a"])
    return m["s"], Quote(m["T"], seen_ms, bid, bid * float(m["B"]), ask_, ask_ * float(m["A"]))


def parse_book(raw, seen_ms):
    """One message with the best levels to (symbol, [time_ms, seen_ms, bids, asks]), or None
    for anything else. A level is [price, quantity], best first."""
    m = json.loads(raw)
    if m.get("e") != "depthUpdate":
        return None
    bids, asks = ([[float(price), float(size)] for price, size in m[side]] for side in ("b", "a"))
    return m["s"], [m["T"], seen_ms, bids, asks]


async def record(symbols, until_ms, connect=None, clock=now_ms, stream="bookTicker", parse=parse_quote):
    """What one stream says of these contracts until until_ms: symbol -> list, oldest first. It
    stops early if the connection fails: a payment with a hole in it is not traded."""
    if connect is None:
        import websockets

        connect = websockets.connect
    tape = {s: [] for s in symbols}
    try:
        async with asyncio.timeout(max(0, until_ms - clock()) / 1000):
            async with connect(STREAM + "/".join(f"{s.lower()}@{stream}" for s in symbols)) as ws:
                async for raw in ws:
                    parsed = parse(raw, clock())
                    if parsed is not None and parsed[0] in tape:
                        tape[parsed[0]].append(parsed[1])
    except TimeoutError:
        pass
    except Exception as error:  # noqa: BLE001, one lost payment must not stop the program
        log.warning("connection failed: %r", error)
    return tape


async def way_back(tries=5):
    """Milliseconds for an order to reach the exchange: half of a round trip on an open
    connection, the median of a few."""
    import http.client

    def measure():
        line = http.client.HTTPSConnection("fapi.binance.com", timeout=8)
        times = []
        for _ in range(tries + 1):
            start = time.perf_counter()
            line.request("GET", "/fapi/v1/time")
            line.getresponse().read()
            times.append(time.perf_counter() - start)
        line.close()
        return round(1000 * sorted(times[1:])[tries // 2] / 2)  # the first one opens the connection

    return await asyncio.to_thread(measure)


def save_tape(folder, payment_ms, coins, send_ms, books):
    """Keep the quotes, so that the sums can be done again, and the levels of the book."""
    folder.mkdir(parents=True, exist_ok=True)
    name = datetime.fromtimestamp(payment_ms / 1000, UTC).strftime("%Y-%m-%dT%H.json.gz")
    rows = {s: {"rate": rate, "quotes": [[q.time_ms, q.seen_ms, q.bid, q.bid_usd, q.ask, q.ask_usd] for q in quotes], "book": books.get(s, [])} for s, (rate, quotes) in coins.items()}
    with gzip.open(folder / name, "wt") as f:
        json.dump({"payment_ms": payment_ms, "send_ms": send_ms, "coins": rows}, f)


async def sleep_until(ms):
    await asyncio.sleep(max(0, ms - now_ms()) / 1000)


async def follow(payment_ms, tape_folder):
    """One payment: who pays, the quotes around it and the delay. Returns (coins, send_ms)."""
    await sleep_until(payment_ms - LOOK_MS)
    near = large(await asyncio.to_thread(ask, "premiumIndex"), payment_ms, NEAR * MIN_RATE)
    if not near:
        return {}, None
    send_ms = await way_back()
    await sleep_until(payment_ms - 15_000)
    until_ms = payment_ms + AFTER_MS
    recording = asyncio.create_task(record(list(near), until_ms))
    # on a connection of its own, so that it does not hold back the quotes
    levels = asyncio.create_task(record(list(near), until_ms, stream="depth20@100ms", parse=parse_book))
    try:
        await sleep_until(payment_ms - CONFIRM_MS)
        rates = large(await asyncio.to_thread(ask, "premiumIndex"), payment_ms, MIN_RATE)
    finally:
        tape, books = await recording, await levels
    coins = {s: (rate, tape[s]) for s, rate in rates.items() if s in tape}
    if coins:
        save_tape(tape_folder, payment_ms, coins, send_ms, books)
    return coins, send_ms


async def run(out, tape_folder, once=False):
    today = day_of(now_ms())
    tomorrow = str(datetime.fromisoformat(today).date() + timedelta(days=1))
    account = json.loads(out.read_text()) if out.exists() else new_account(today if once else tomorrow)
    if not account["payments"]:
        account = new_account(account["start"])  # nothing counted yet: take the accounts of this version
    write_json(out, account)
    log.info("record from %s, %d payments so far", account["start"], account["payments"])
    while True:
        payment_ms = ((now_ms() + LOOK_MS) // HOUR_MS + 1) * HOUR_MS
        try:
            coins, send_ms = await follow(payment_ms, tape_folder)
            if coins and day_of(payment_ms) >= account["start"]:
                add_payment(account, payment_ms, day_of(payment_ms), coins, send_ms)
            log.info("%s: %d contracts of 1%% or more", datetime.fromtimestamp(payment_ms / 1000, UTC), len(coins))
            account["updated"] = now_ms()
            write_json(out, account)
        except Exception:
            log.exception("payment lost")
            account["lost"] = account.get("lost", 0) + 1
            write_json(out, account)
        if once:
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=pathlib.Path, default=ROOT / "site" / "static" / "research" / "paper.json")
    parser.add_argument("--tape", type=pathlib.Path, default=ROOT / "data" / "funding")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(run(args.out, args.tape, args.once))


if __name__ == "__main__":
    main()
