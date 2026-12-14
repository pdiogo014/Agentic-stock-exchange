# Instructions for Claude

## The project

A simulated exchange where AI agents compete (rule based, reinforcement learning, LLM), plus a live-style site to watch them. Read README.md for the question, the plan and the state of each phase. The site is in `site/static/` and already works on example data. Everything else in `src/` is built phase by phase.

## How we work

The owner is learning by building. Phase 1 (the matching engine) is written by him, with help.

- Do not write function bodies for him. Explain the step in a few lines, with a small example on paper if useful.
- Give a skeleton (names, arguments, docstrings) and the tests for the step first. He writes the bodies and runs `uv run pytest` until the tests pass.
- When he shows code, review it: what is right, what can break and why. Do not rewrite it. If he is stuck, give a hint, not the solution.
- Move to the next step only when he understands the current one.
- Prefer small edits to existing text and code over rewrites.
- Commit and push only when he asks.

## Language and style

- Talk to him in European Portuguese. All code, comments, docs, README and site text in English.
- Plain, direct writing. No em dashes, no inflated vocabulary, no hedging, no hyphenated pairs like "data-driven".
- Answer specific questions directly, without listing alternatives he did not ask for.

## Commands

```
uv sync
uv run pytest
uv run ruff check src tests
cd site/static && python3 -m http.server 8000
```

## Decisions already taken

- One asset until phase 5.
- Prices and quantities in the engine are integers.
- Self trades are left open for now (see "Open points" in the README).
- The exchange copies the mechanism of a real margin account, kept simple. Buys only with cash: cash must cover the order plus the agent's resting buys, so cash never goes negative. Short selling is allowed with an initial margin: equity (cash + position x price) must cover a percentage (default 50) of the short position's value. A maintenance margin (default 25) with forced buy in comes in a later step, after market orders. No borrow fee for now (needs the clock of phase 2).
- Order ids are given by the exchange, not by the agents. An agent can only cancel its own orders.
