# Bolsa de agentes

A simulated exchange where AI agents compete. Rule based agents, a reinforcement learning agent and an LLM agent trade against each other in the same order book, and the project measures which ones make money, and why.

The site in `site/` is the way to watch it: two markets (a simulated asset, SIM, and real BTCUSDT with paper trading), candlestick charts, order book, leaderboard, per agent statistics and a replay mode.

## Question

Which kinds of agent make money in a simulated market, and does the answer hold up once risk and chance are accounted for?

The metrics are fixed before looking at any result, so the conclusion cannot be picked afterwards: profit (absolute and in percent of starting capital), volatility, Sharpe ratio, Sortino ratio and maximum drawdown, plus win rate and trade counts. Formulas are in the project plan.

## Plan

Work goes in phases. Each one ends with something that runs and a test that says it is done.

| Phase | What | State |
| --- | --- | --- |
| 0 | Repository, environment, README, metrics written down | done (reading the ABIDES and Lopez-Lira papers is still open) |
| 1 | Matching engine: order book, accounts, tests | next, built together |
| 2 | Market and noise agents | not started |
| 3 | Rule based agents (momentum, mean reversion, market maker) | not started |
| 4 | Reinforcement learning agent (PPO) | not started |
| 5 | Systematic evaluation, then real BTCUSDT data | not started |
| 6 | LLM agents | not started |

One asset until phase 5. The site grows a little with each phase.

## Done so far

- Project layout and Python environment (uv, Python 3.11 or newer), with tests running.
- The site in `site/static/`: two markets (simulated SIM and real BTCUSDT), candlestick charts with agent trade arrows, order book, leaderboard, per agent statistics and risk, recent trades, and a replay mode at 5 frames per second.
- Example data for the site: a recorded 10 minute replay made by a script. It is fake data in the shape the real engine will have to produce. Nothing in it comes from a real engine yet.

## Layout

```
src/exchange/    order book and matching engine
src/market/      event clock, reference price
src/agents/      noise, rules, RL, LLM
src/envs/        Gymnasium environment
src/analysis/    metrics, bootstrap, plots
tests/           tests for the engine and the agents
experiments/     one config file per experiment
results/         simulation logs and final tables
docs/            report
site/static/     the front end (plain HTML, CSS and JavaScript, no build step)
tools/           scripts that generate the example data for the site
```

## Run it

Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```
uv sync            # environment with the base libraries and the dev tools
uv run pytest      # tests
```

Extra libraries are installed only when a phase needs them: `uv sync --extra rl` (stable-baselines3, torch) and `uv sync --extra llm` (anthropic).

To see the site, serve the folder and open it in a browser:

```
cd site/static
python3 -m http.server 8000
# open http://localhost:8000
```

Add `?paused` to the address to start the replay paused.

The example data can be regenerated with `python3 tools/make_static_fixtures.py` followed by `python3 tools/make_replay.py`.

## Open points

Things to keep in mind, not decided yet.

- **Self trades.** When the matching engine is built (phase 1), decide whether an agent can trade against its own resting order. Allowed, it nets to zero on the account but adds fake volume and can move the last price. Left open for now: the agents are not trained yet and well made agents should not do it. Revisit before the PPO and LLM phases, since a learning agent may find it and exploit it. The fix would be to cancel the agent's own resting order when a new order is about to match it, plus a per agent counter that tests can require to be zero.

## Log

Updated as the project moves.

- 2026-12-11: repository created with the site and the project layout. Phase 0 closed.
