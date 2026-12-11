# Bolsa de agentes

A simulated exchange where AI agents compete. Rule based agents, a reinforcement learning agent and an LLM agent trade against each other in the same order book, and the project measures which ones make money, and why.

The site in `site/` is the way to watch it: two markets (a simulated asset, SIM, and real BTCUSDT with paper trading), candlestick charts, order book, leaderboard, per agent statistics and a replay mode.

## Question

Which kinds of agent make money in a simulated market, and does the answer hold up once risk and chance are accounted for? The metrics are fixed before looking at results (see the plan).

## Status

| Phase | What | State |
| --- | --- | --- |
| 0 | Repository, environment, README | in progress |
| 1 | Matching engine (order book, accounts, tests) | not started |
| 2 | Market and noise agents | not started |
| 3 | Rule based agents | not started |
| 4 | Reinforcement learning agent | not started |
| 5 | Systematic evaluation | not started |
| 6 | LLM agents | not started |

The site already works on example data (a recorded 10 minute replay). Nothing in it comes from a real engine yet.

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

## Log

Updated as the project moves.

- Repository created with the site and the project layout.
