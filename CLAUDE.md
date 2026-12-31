# Instructions for Claude

## The project

"Edge: Co-located vs Delayed Trader". It studies whether a slower individual trader can keep an edge against faster agents. Three parts: a simulated exchange with agents (`src/`), studies of a fast and a slow strategy on real prices, and a site that shows both (`site/static/`, fed by `tools/live_server.py`). Read README.md for the question, the answer so far, the plan and the log.

The site and four services run on the owner's server (site, live-server, strategy-live, paper-funding, record-book). The slow strategy has its own private repository; only its results are shown here.

## How we work

The owner started by writing the code himself (the matching engine and the first agents), to learn. Since the end of December 2026 he usually asks Claude to write it. Ask if it is not clear who writes a piece.

- When Claude writes code, show him all of the code added, not a summary, before any commit.
- Commit, push and update the server only when he says so. Name the steps when asking: commit, push, pull on the server, and any restart.
- Restarting a service on the server needs his yes each time. Anything that runs for long goes to the server, not to his laptop.
- When he writes the code: give a skeleton in the chat (not in the files) and the tests, review what he writes, and do not rewrite it.
- Write all the tests. Run `uv run pytest` and `uv run ruff check .` before showing a change.
- Never show him a picture with invented data without saying so on it.
- The site: few things on each screen, one typeface, and new content goes in a screen or a tab, not in one more section.
- Results: gain a year in percent, worst drop and Sharpe, in a few rows. Say what is proven and what is not.
- Prefer small edits to existing text and code over rewrites.

## Language and style

- Talk to him in European Portuguese. All code, comments, docs, README and site text in English.
- Plain, direct writing. No em dashes, no inflated vocabulary, no hedging, no hyphenated pairs like "data-driven".
- Answer specific questions directly, without listing alternatives he did not ask for.

## Commands

```
uv sync
uv run pytest
uv run ruff check .
uv run --with playwright pytest tests/test_site.py   # the site in Chrome
uv run python tools/live_server.py                # the two markets, for the site
cd site/static && python3 -m http.server 8000
```

## Decisions already taken

- One asset until phase 5.
- Prices and quantities in the engine are integers.
- Self trades are left open for now (see "Open points" in the README).
- The exchange copies the mechanism of a real margin account, kept simple (rules in the README, "Exchange rules"). Buys only with cash. Short selling with an initial margin (default 50 percent). A maintenance margin (default 25 percent) at the last trade price, with forced buy in at market, in cascade. Cash goes negative only through a liquidation. No borrow fee for now (needs the clock of phase 2).
- Order ids are given by the exchange, not by the agents. An agent can only cancel its own orders.
