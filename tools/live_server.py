"""Serve both live markets to the site over a websocket: one frame every 200 ms.

Usage: uv run python tools/live_server.py [--symbol btcusdt] [--host localhost] [--port 8765]
       [--every 0.2] [--state data/sim/state.pkl] [--seed 1] [--warm-up-days 7]
       [--paper-state data/paper/state.pkl] [--trade-log data/ours]

BTCUSDT is the real market, from the Binance feed. SIM is our simulated market with our agents,
run here at the speed of the clock (src/market/live_sim.py). It never stops: it is saved to
--state every minute and when the server stops, and carries on from there when it starts again.
A new simulated market first runs --warm-up-days of past, so its charts are not empty. That takes
a while (about 4 minutes per day on a laptop) and runs in the background: BTCUSDT is served at
once, SIM appears on the pages when its past is done.

Our four agents also paper trade the real BTCUSDT market (src/paper/live.py): one step every
100 ms, on the last real book and the new real trades. Nothing reaches Binance. They start
when the first book arrives, are saved to --paper-state every minute and when the server
stops, and carry on from there. Each minute the log shows their equity in dollars. The site
shows them next to SIM: each agent has a position, trades and a profit curve in both markets.

The pages get only the last trades of each agent. All of them go to --trade-log, one file per
market and day (src/feed/trade_log.py), from the moment the server starts: the past that a new
simulated market runs first is not in it.

Then serve the site (cd site/static && python3 -m http.server 8000) and open
http://localhost:8000. Each page first gets the past candles of BTCUSDT and everything of SIM
(candles, trades, agents, profit curves), then the frames. The Binance book is recorded by
tools/record_book.py, not here.
"""
import argparse
import asyncio
import json
import logging
import pathlib
import signal
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from websockets.asyncio.server import broadcast, serve

from src.feed.klines import history_message
from src.feed.live_frame import FrameMaker
from src.feed.stream import FeedState, now_ms, run, stream_url
from src.feed.trade_log import TradeLog
from src.market.live_sim import LiveMarket
from src.paper.live import PaperMarket, add_to_frame, add_to_init, mid

log = logging.getLogger("live_server")

HISTORY_EVERY = 60  # seconds between two copies of the past candles
SAVE_EVERY = 60  # seconds between two saves of the simulated market
PAPER_EVERY = 0.1  # seconds between two steps of the paper market
STALE_MS = 2000  # a book older than this means the feed is down: the paper market waits


async def keep_history(symbol, history, every, clients):
    """Ask Binance for the past candles now and every `every` seconds, and keep the last
    copy as text in history["text"], so a page that connects gets it at once. Asking
    takes a few seconds (six requests), so it never runs while a page waits. The pages
    that connected before the first copy get it when it arrives."""
    while True:
        try:
            message = await asyncio.to_thread(history_message, symbol)
            first = history["text"] is None
            history["text"] = json.dumps(message)
            if first and clients:
                broadcast(clients, history["text"])
        except Exception as error:  # noqa: BLE001, the pages still get the live frames
            log.warning("past candles failed: %r", error)
        await asyncio.sleep(every)


def make_frame(state, maker, market, now, paper=None, trade_log=None):
    """One frame with both markets: the real one (once its first book has arrived) and
    the simulated one, with our agents and their new trades (once it is ready). Our
    agents' paper trades on the real market go in too; they are taken from the paper
    market at every frame, so they do not pile up while the simulated market starts.
    The new trades of our agents, and their round trips that ended, go to trade_log, also
    while the simulated market is still starting and the pages cannot show them."""
    frame = maker.frame(state, now) or {"t": now, "real_t": now, "server_t": now, "assets": {}, "agents": {}, "trades": []}
    paper_parts = paper.frame_parts() if paper is not None else None
    if trade_log is not None and paper_parts is not None:
        trade_log.write(paper_parts["trades"], paper_parts["closed_trades"])
    if market is None:
        return frame
    parts = market.frame_parts()
    if trade_log is not None:
        trade_log.write(parts["trades"], parts["closed_trades"])
    frame["assets"]["SIM"] = parts["asset"]
    frame["agents"] = parts["agents"]
    frame["trades"] = parts["trades"]
    if parts["closed_ids"]:
        frame["closed_ids"] = parts["closed_ids"]
    if parts["closed_trades"]:
        frame["closed_trades"] = parts["closed_trades"]
    if paper_parts is not None:
        add_to_frame(frame, paper_parts)
    return frame


def init_message(market, paper):
    """Everything a page needs when it connects: the simulated market and the paper market."""
    return add_to_init(market.init_message(), paper)


async def send_frames(state, maker, sim, paper, clients, every, trade_log=None):
    """Every `every` seconds, run the simulated market up to now, make a frame and send it
    to every open page. The frame is made even with no page open, so the new trades do
    not pile up, and make_frame writes them to trade_log. When the simulated market becomes ready, and again when a new paper
    market starts, every open page first gets everything (the pages that connect later
    get it in page())."""
    announced = (sim["market"] is not None, paper["market"] is not None)
    while True:
        await asyncio.sleep(every)
        now = now_ms()
        market = sim["market"]
        if market is not None:
            ready = (True, paper["market"] is not None)
            if ready != announced:
                announced = ready
                if clients:
                    broadcast(clients, json.dumps(init_message(market, paper["market"])))
            market.advance(now)
        frame = make_frame(state, maker, market, now, paper["market"], trade_log)
        if clients:
            broadcast(clients, json.dumps(frame))


async def keep_saving(sim, path, every):
    """Save the simulated market every `every` seconds, once it is ready."""
    while True:
        await asyncio.sleep(every)
        if sim["market"] is not None:
            sim["market"].save(path)


async def keep_paper(state, paper, path, every):
    """Every `every` seconds, one step of our agents on the real market. A new paper market
    starts at the first book. Nothing happens while the book is older than STALE_MS, so
    the agents never act on an old book. Saved, with a line in the log, every SAVE_EVERY
    seconds."""
    last_save = now_ms()
    while True:
        await asyncio.sleep(every)
        now = now_ms()
        if state.book is None or now - state.book_time > STALE_MS:
            continue
        if paper["market"] is None:
            price = mid(state.book)
            if price is None:
                continue
            paper["market"] = PaperMarket(price, now)
            log.info("new paper market at $%.2f", price / 100)
        paper["market"].tick(state.book, state.trades, now)
        if now - last_save >= SAVE_EVERY * 1000:
            paper["market"].save(path)
            log.info("paper: %s", paper["market"].summary())
            last_save = now


def make_market(sim, path, seed, warm_up_days):
    """Make a new simulated market that starts warm_up_days ago, run its past (every step,
    as fast as the machine goes: about 4 minutes per simulated day on a laptop), save it,
    and only then put it in sim["market"], where the frame loop finds it. Runs in a
    thread of its own, so the real market is served meanwhile. The past runs again until
    the market clock is less than a second behind, since time goes on while it runs."""
    now = now_ms()
    market = LiveMarket(seed=seed, start_ms=now - now % 100 - int(warm_up_days * 86_400_000))
    log.info("new simulated market, seed %d: running %g days of past in the background", seed, warm_up_days)
    while now_ms() - market.sim.time_ms > 1000:
        target = now_ms()
        market.warm_up(target, report=lambda t, target=target: log.info("past: %.1f days to go", (target - t) / 86_400_000))
    market.save(path)
    sim["market"] = market
    log.info("simulated market ready")


async def serve_live(symbol, host, port, every, state_path, seed, warm_up_days, paper_path, trade_log_path=None):
    """Run the feed, the simulated market, the websocket server and the frame loop
    together, until stopped. A saved simulated market is loaded at once; a new one is made
    in a background thread while the real market is already served. The simulated market
    is saved on the way out, and so is the paper market. With trade_log_path, every trade
    of our agents is written there."""
    state = FeedState(keep_trades=1000)  # the paper market needs every trade since its last step
    maker = FrameMaker(asset=symbol.upper())
    sim = {"market": LiveMarket.load(state_path)}
    if sim["market"] is None:
        # daemon: stopping the server does not wait for a past that is still running
        threading.Thread(target=make_market, args=(sim, state_path, seed, warm_up_days), daemon=True).start()
    else:
        log.info("simulated market loaded, its clock at %d", sim["market"].sim.time_ms)
    paper = {"market": PaperMarket.load(paper_path)}
    if paper["market"] is not None:
        log.info("paper market loaded: %s", paper["market"].summary())
    trade_log = TradeLog(trade_log_path) if trade_log_path is not None else None
    clients = set()
    history = {"text": None}

    async def page(ws):
        try:
            if history["text"] is not None:
                await ws.send(history["text"])
            if sim["market"] is not None:
                await ws.send(json.dumps(init_message(sim["market"], paper["market"])))
        except Exception as error:  # noqa: BLE001, the page left while we were sending
            log.info("page left early: %r", error)
            return
        clients.add(ws)
        log.info("page connected, %d open", len(clients))
        try:
            await ws.wait_closed()
        finally:
            clients.discard(ws)
            log.info("page left, %d open", len(clients))

    try:
        async with serve(page, host, port):
            log.info("frames on ws://%s:%d", host, port)
            await asyncio.gather(
                run(state, url=stream_url(symbol)),
                send_frames(state, maker, sim, paper, clients, every, trade_log),
                keep_history(symbol, history, HISTORY_EVERY, clients),
                keep_saving(sim, state_path, SAVE_EVERY),
                keep_paper(state, paper, paper_path, PAPER_EVERY),
            )
    finally:
        if trade_log is not None:
            trade_log.close()
        if sim["market"] is not None:
            sim["market"].save(state_path)
            log.info("simulated market saved")
        if paper["market"] is not None:
            paper["market"].save(paper_path)
            log.info("paper market saved")


def main(argv=None):
    """Read the options and serve until Ctrl+C."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--symbol", default="btcusdt")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--every", type=float, default=0.2, help="seconds between frames")
    parser.add_argument("--state", type=pathlib.Path, default=ROOT / "data" / "sim" / "state.pkl",
                        help="where the simulated market is saved")
    parser.add_argument("--seed", type=int, default=1, help="seed of a new simulated market")
    parser.add_argument("--warm-up-days", type=float, default=7, help="days of past a new simulated market runs first")
    parser.add_argument("--paper-state", type=pathlib.Path, default=ROOT / "data" / "paper" / "state.pkl",
                        help="where the paper market is saved")
    parser.add_argument("--trade-log", type=pathlib.Path, default=ROOT / "data" / "ours",
                        help="folder where every trade of our agents is written, one file per market and day")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)  # systemd stops with SIGTERM: save and leave
    try:
        asyncio.run(serve_live(args.symbol, args.host, args.port, args.every, args.state, args.seed, args.warm_up_days,
                               args.paper_state, args.trade_log))
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
