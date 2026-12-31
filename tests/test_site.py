"""The site in a real browser, fed by the real server code: every screen opens with no error.

Needs the playwright library and Chrome; without them these tests are skipped (CI has both).
The page gets a simulated market of one minute over a websocket, like tools/live_server.py
sends it, and the files of the Strategies page that are in the repository.
"""
import asyncio
import contextlib
import functools
import http.server
import json
import pathlib
import threading

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from src.market.live_sim import LiveMarket

STATIC = pathlib.Path(__file__).resolve().parent.parent / "site" / "static"
START = 1_800_000_000_000
MARKETS = ["GP", "AG"]
STRATEGIES = ["EQ", "FIND", "TRD", "LAT", "HOLD", "SLOW", "ALL", "HOW"]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    """Serve site/static and a websocket with one init message and then a frame every 200 ms."""
    market = LiveMarket(seed=1, start_ms=START)
    for i in range(1, 60 * 5 + 1):
        market.advance(START + i * 200)
    init = json.dumps(market.init_message())
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(STATIC)))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    loop = asyncio.new_event_loop()
    ports, ready = {}, threading.Event()

    async def page(ws):
        await ws.send(init)
        with contextlib.suppress(ConnectionClosed):  # the page left
            while True:
                market.advance(market.sim.time_ms + 200)
                parts = market.frame_parts()
                t = market.sim.time_ms
                await ws.send(json.dumps({"t": t, "real_t": t, "server_t": t, "assets": {"SIM": parts["asset"]},
                                          "agents": parts["agents"], "trades": parts["trades"],
                                          "closed_ids": parts["closed_ids"], "closed_trades": parts["closed_trades"]}))
                await asyncio.sleep(0.2)

    async def run():
        async with serve(page, "127.0.0.1", 0) as server:
            ports["ws"] = server.sockets[0].getsockname()[1]
            ready.set()
            await asyncio.Future()

    threading.Thread(target=lambda: loop.run_until_complete(run()), daemon=True).start()
    assert ready.wait(10)
    yield f"http://127.0.0.1:{web.server_address[1]}/?feed=ws://127.0.0.1:{ports['ws']}"
    web.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            chrome = p.chromium.launch(channel="chrome")
        except Exception:  # noqa: BLE001
            pytest.skip("Chrome is not installed")
        yield chrome
        chrome.close()


@pytest.fixture(scope="module")
def opened(site, browser):
    """The page, loaded once, with the list of its errors."""
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    # live.json, prices.json and paper.json exist only on the server, and the font is not fetched here
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    page.route("**/fonts.googleapis.com/**", lambda route: route.abort())
    page.goto(site)
    page.wait_for_selector("#agents-table tr", state="attached")
    page.wait_for_selector("#tab-strategies:not([hidden])")
    yield page, errors
    page.close()


def command(page, text):
    page.fill("#command-text", text)
    page.press("#command-text", "Enter")


def test_the_page_loads_with_the_simulated_market(opened):
    page, errors = opened
    assert page.title() == "Edge: Co-located vs Delayed Trader"
    assert page.locator("#agents-table tr").count() >= 4
    assert errors == []


@pytest.mark.parametrize("code", MARKETS + STRATEGIES)
def test_every_screen_opens_and_shows_something(opened, code):
    page, errors = opened
    command(page, code)
    page.wait_for_function("code => document.querySelector('#screens [aria-current=true]').title === code", arg=code)
    shown = page.locator("[data-on]:not([hidden])").filter(has_text="a").count()
    text = page.locator("main").inner_text()
    assert shown > 0
    assert len(text) > 100, code
    assert "undefined" not in text and "NaN" not in text, code
    assert errors == []


def test_a_wrong_command_says_so(opened):
    page, errors = opened
    command(page, "XYZ")
    assert "No command" in page.get_attribute("#command-text", "placeholder")
    assert errors == []
