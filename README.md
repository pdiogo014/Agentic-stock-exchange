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
| 1 | Matching engine: order book, accounts, tests | done |
| 2 | Market and noise agents | done |
| 3 | Rule based agents (momentum, mean reversion, market maker) | next |
| 4 | Reinforcement learning agent (PPO) | not started |
| 5 | Systematic evaluation, then real BTCUSDT data | not started |
| 6 | LLM agents | not started |

One asset until phase 5. The site grows a little with each phase.

## Done so far

- Project layout and Python environment (uv, Python 3.11 or newer), with tests running.
- The site in `site/static/`: two markets (simulated SIM and real BTCUSDT), candlestick charts with agent trade arrows, order book, leaderboard, per agent statistics and risk, recent trades, and a replay mode at 5 frames per second.
- Example data for the site: a recorded 10 minute replay made by a script. It is fake data in the shape the real engine will have to produce. Nothing in it comes from a real engine yet.
- The matching engine in `src/exchange/` (phase 1), with 125 tests:
  - `Order` and `OrderBook`: limit and market orders, price then time priority, trades at the resting order's price, cancel by order id. Market orders never rest: what is left is dropped.
  - `Accounts`: cash and position per agent, changed by each trade.
  - `Exchange`, the only way agents reach the book: it gives the order ids, lets an agent cancel only its own orders, and checks limits before an order reaches the book.
- The market in `src/market/` and the first agents in `src/agents/` (phase 2), with 322 tests:
  - `Simulation`: a clock of 100 ms steps. Each step every agent sees a `MarketView` (best bid and ask, last price, its cash, position and open orders) and returns its actions. One seed gives the same run every time.
  - `Fundamental`: the hidden true value, a random walk in ticks with its own seed.
  - `NoiseAgent` trades at random around the mid. `ValueAgent` sees the fundamental with an error and trades towards it.
  - `Recorder`: one snapshot of the market per step. `tools/sim_to_replay.py` turns a run into the site's fixture files.
  - `default_market`: 20 noise and 5 value agents on one stock at $100.00. The phase 2 test runs it for two hours of market time and checks that the price stays with the fundamental (mean gap 5 ticks).
- Stylized facts of the default market, 10 seeds of 60 minutes, in `results/stylized.json` (`tools/run_market.py`, 1 second returns of the mid):
  - Fat tails: excess kurtosis 3.7.
  - Returns have a negative autocorrelation at lag 1 (-0.25), where real markets are close to 0. The value agents pull the price back.
  - Volatility clusters, but briefly: the autocorrelation of absolute returns is 0.14 at 1 second, 0.07 at 2 seconds and about 0 after 10 seconds. In real markets it decays over hours or days. None of the phase 2 agents reacts to recent moves, so this is expected, and it is a baseline for the agents of phase 3.
  - Mean spread 2.9 ticks, both sides of the book present 99.8 percent of the time.

## Exchange rules

Close to a real margin account, kept simple. Prices and cash are integers, in ticks.

- **Buys only with cash.** A buy is accepted if cash covers it plus the agent's resting buys, counted at their limit prices. A market buy is costed by walking the book.
- **Short selling with an initial margin.** A sell that would leave the agent short is accepted only if equity (cash + position x price) covers `initial_margin` percent (default 50) of the short's value. The price used is the higher of the order's price and the best bid. For a market sell, only the units that would really trade count.
- **Maintenance margin and forced buy in.** After every order, an agent that is short and whose equity, at the last trade price, is below `maintenance_margin` percent (default 25) of the short's value is liquidated: its resting orders are cancelled and its short is bought back at market. This repeats while liquidations make trades, since each one can move the price. If the book runs out, the rest is tried after the next order.
- Long positions are never liquidated. Cash can go negative only through a liquidation. Total cash and total units never change.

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

- **Self trades.** The engine lets an agent trade against its own resting order. It nets to zero on the account but adds fake volume and can move the last price, which is also the price used for the maintenance margin. Left open for now: the agents are not trained yet and well made agents should not do it. Revisit before the PPO and LLM phases, since a learning agent may find it and exploit it. The fix would be to cancel the agent's own resting order when a new order is about to match it, plus a per agent counter that tests can require to be zero.
- **Reference price.** The maintenance margin uses the last trade price, so one small trade can trigger liquidations. Real exchanges use a mark price that is harder to move. Revisit with self trades, and in phase 5 with real BTCUSDT data.
- **Losses after a liquidation.** When a forced buy in costs more than the agent has, its cash goes negative and stays so. Real exchanges cover this with an insurance fund. Decide in phase 5 whether results should treat it as a loss capped at the starting capital.
- **Borrow fee.** Short positions pay nothing for now. Add a fee per time step once the clock of phase 2 exists.
- **Price protection for market orders.** A market order takes any price on the book. Some exchanges refuse fills too far from the last price. Add it if thin books in phase 2 make it matter.

## Log

Updated as the project moves.

- 2026-12-11: repository created with the site and the project layout. Phase 0 closed.
- 2026-12-15: matching engine done: order book, matching, cancels, accounts, the exchange with cash and margin limits, market orders and forced buy in. Phase 1 closed.
- 2026-12-18: market, noise and value agents, recorder and stylized facts done. The mid now rounds half ticks to the even price: rounding down made the price drift to zero after about half an hour. Phase 2 closed.
