# Edge: Co-located vs Delayed Trader

The project studies whether a slower individual trader can still make money when some of the others are much faster. It was called "Bolsa de agentes" until December 2026, and the Python package still has that name.

It has three parts:

- **A simulated exchange** (`src/`), where rule based agents trade against each other and against a crowd in the same order book, each with its own delay.
- **Studies on real prices**: a fast strategy that lives for one minute and a slow one that holds for weeks, tested on past Binance prices and followed on new ones, with no real orders.
- **The site** (`site/`), which shows both: two live markets (a simulated asset, SIM, and real BTCUSDT with paper trading) and a Strategies page with the results and the findings.

## Question

Can an individual trader keep an edge when competing with faster agents, and under which conditions is it lost?

The fast agents stand for a quant firm with servers next to the exchange: they see the market and reach the order book sooner. The individual trader is slower, and may use several strategies, each holding its positions for a different length of time. Finding that no edge survives is also a valid answer. Each agent can be given its own delays (see "Delays"), and an experiment compares the same strategy with and without them (see "Experiments").

**The answer so far** (31 December 2026; the Findings screen of the site has the numbers). A slower trader can keep an edge if the edge does not depend on arriving first. The fast strategy lost almost all its gain in 2026 with the delay of our server, about a quarter of a second, and the slow one barely notices an hour. A test on the same 2,284 trades, with only the delay changed and two placebos, shows that the loss of the fast one comes from the delay itself. What is not shown yet: that the edge of the slow one is real, which only new prices can show. All of it comes from real prices. In the simulated market no strategy has made money alone yet, so no experiment there has given a conclusion.

The metrics are fixed before looking at any result, so the conclusion cannot be picked afterwards: profit (absolute and in percent of starting capital), volatility, Sharpe ratio, Sortino ratio and maximum drawdown, plus win rate and trade counts. Formulas are in the project plan.

## Plan

Work goes in phases. Each one ends with something that runs and a test that says it is done.

| Phase | What | State |
| --- | --- | --- |
| 0 | Repository, environment, README, metrics written down | done (reading the ABIDES and Lopez-Lira papers is still open) |
| 1 | Matching engine: order book, accounts, tests | done |
| 2 | Market and noise agents | done |
| 3 | Rule based agents (momentum, mean reversion, market maker) | done |
| 4 | Reinforcement learning agent (PPO) | not started |
| 5 | Systematic evaluation, then real BTCUSDT data | partly done: real BTCUSDT feed, paper trading, backtest, delays, the experiment runner and the studies on real prices. No experiment in the simulated market has been run for a conclusion |
| 6 | LLM agents | not started |

Phases 4 and 6 were planned for the first question of the project, "which kinds of agent make money". Whether they stay is not decided.

One asset until phase 5. The site grows a little with each phase.

## Done so far

- Project layout and Python environment (uv, Python 3.11 or newer), with tests running.
- The site in `site/static/`: two markets (simulated SIM and real BTCUSDT), candlestick charts with agent trade arrows (one per candle, by what our agents bought less what they sold), order book, leaderboard, per agent statistics and risk, and recent trades. Both markets come live over a websocket from `tools/live_server.py`.
- The site looks like a trading terminal: two pages (Markets and Strategies), each split into screens with few panels. Every screen has a short code that can be typed at the top (`GP`, `AG`, `TRD`, `LAT`...); `HELP` lists them all.
- A Strategies page on the site: what we know so far about the question of the project, on real prices, with a slow strategy and a fast one side by side. Its page is in `site/static/research/`, and the parts that only the slow one has are in `site/static/strategy/`. Its Findings screen (`findings.js`) says what each strategy is, what we expect to see, what we tested and what we concluded. The page only shows results: there is no account and no order.
  - The slow one is a trend and flag strategy tested on past Binance prices, with its open positions, its stop limits and every trade. On the server a separate program (not in this repository) recalculates it after every 4 hour candle and writes `live.json` and `prices.json`; without them the page shows `strategy.json`, the last monthly result.
  - The fast one, and what delays and rivals cost, come from `results.json`, which `tools/research_page.py` writes; no number in the charts is typed by hand. The fast one goes on in paper trading: `tools/paper_funding.py` runs on the server, watches every funding payment of 1 percent or more on Binance futures and writes what it would have made, with the delay that machine really has. It uses public prices only and sends no orders.
- Every trade of our agents is kept on the server, one file per market and day in `data/ours/` (`src/feed/trade_log.py`). The pages only get the last 500 trades and the last 200 round trips of each agent.
- Example data in `site/static/fixtures/`, made by `tools/make_static_fixtures.py` and `tools/make_replay.py`. The site used it before it had a live server. It only reads `experiment_example.json` now.
- The matching engine in `src/exchange/` (phase 1), with 125 tests:
  - `Order` and `OrderBook`: limit and market orders, price then time priority, trades at the resting order's price, cancel by order id. Market orders never rest: what is left is dropped.
  - `Accounts`: cash and position per agent, changed by each trade.
  - `Exchange`, the only way agents reach the book: it gives the order ids, lets an agent cancel only its own orders, and checks limits before an order reaches the book.
- The market in `src/market/` and the first agents in `src/agents/` (phase 2), with 322 tests:
  - `Simulation`: a clock of 100 ms steps. Each step every agent sees a `MarketView` (best bid and ask, last price, its cash, position and open orders) and returns its actions. One seed gives the same run every time.
  - `Fundamental`: the hidden true value, a random walk in ticks with its own seed. `News` is the one the market uses. In BTCUSDT the price does not move at all in 6 seconds out of 10, and then moves several times in a few. So the value now stands still until a piece of news arrives (1 step in 20 on average) and jumps. Each piece of news makes more news likely, for about 6 seconds and for about 5 minutes.
  - Calm and agitated periods. Real markets have quiet hours and wild hours, so a large move is often followed by another. Three moods that last about 10 minutes, 6 hours and 3 days (`REGIMES` in `scenario.py`) rise and fall slowly, and make the news more frequent and larger, or rarer and smaller. Over a long run the volatility stays the same. The three lengths were chosen against 60 days of BTCUSDT 1 minute candles.
  - One unit costs $10 and the tick is $0.0001, so a tick is 0.1 basis points. A unit used to cost $1,000, which made every order at least $1,000, and half of the orders in BTCUSDT are under $100.
  - The crowd is the agents that make the market the others trade in. They do not compete, and all of them see the value, or the news, that our agents cannot see:
    - 20 `LiquidityAgent` fill the book with limit orders, most at the best price and a few far behind. When the value passes one of their orders they cancel it and quote again on the right side, so the price moves at once after news.
    - 10 `FlowAgent` trade against those orders. Each works one large order at a time, cut in small pieces of the same side, so buys come in rows. After news they trade more often, in larger sizes, and usually in the direction of the news.
    - 5 `ValueAgent` buy when the price is under the value and sell when it is over, which keeps the two together.
  - Order sizes are very uneven, like in BTCUSDT: most are small and a few are thousands of times larger (`draw_quantity` in `src/agents/base.py`).
  - Measured with the four agents of the site, against the recorded BTCUSDT of 21 and 22 December. Both versions ran on the same 12 seeds of 90 minutes (median). BTCUSDT is the median of 23 stretches of 90 minutes:

    | Measure | sim-v1 | sim-v2 | BTCUSDT |
    | --- | --- | --- | --- |
    | variance of 1 minute moves over 60 times that of 1 second (1 is no trend) | 1.49 | 1.19 | 1.04 |
    | the same for 10 seconds | 1.41 | 1.19 | 1.23 |
    | dollars in the 20 best prices of each side | $1,170,000 | $288,000 | $220,000 |
    | move in the second after an order, towards its side, in basis points | 0.43 | 0.53 | 1.02 |
    | the same 10 seconds after | 0.75 | 1.03 | 1.22 |
    | seconds in which the price does not move | 46% | 69% | 60% |
    | orders that cross the spread, per second | 8.0 | 5.2 | 6.0 |
    | median size of those orders | $155 | $140 | $94 |
    | volume in the largest 1 percent of them | 49% | 47% | 48% |
    | correlation between the side of an order and the next | 0.52 | 0.51 | 0.61 |
    | the same, 20 orders later | 0.20 | 0.25 | 0.15 |
    | how much the volume changes from minute to minute (deviation over mean) | 0.55 | 0.77 | 1.41 |
    | volatility of 1 minute, in basis points | 7.3 | 5.7 | 7.0 |
    | mean spread, in basis points | 0.12 | 0.11 | 0.002 |

  - Of 43 measures like these, 34 are within the range where BTCUSDT is 80 percent of the time, and 27 were in `sim-v1`.
  - `sim-v1` had a trend that BTCUSDT does not have: after news the price took some seconds to reach the new value, held back by a deep book, and that could give a trend follower a false profit. In `sim-v2` the book is thinner and closer to the best price, so the price gets there sooner. News no longer tends to repeat its direction, and the value agents ignore gaps under 4 ticks, which removes many small trades that moved nothing.
  - Still far from BTCUSDT: the price moves half as much in the second after an order, the volume comes in smaller bursts, and the spread is 50 times wider, because a tick here is 0.1 basis points.
  - `NoiseAgent` trades at random around the mid. It was most of the crowd until 24 December and is now only the baseline we compare the others with.
  - `Recorder`: one snapshot of the market per step. `tools/sim_to_replay.py` turns a run into the site's fixture files.
  - This market is called `sim-v2` (`MARKET` in `scenario.py`), so that every result can say which market it comes from. Its 43 measures are in `results/sim-v2/realism.json`, next to the range of BTCUSDT. Those of `sim-v1` stay in `results/sim-v1`. A change to anything that moves the price needs a new name.
  - `crowd_market` builds it. The site and the experiments both start from that function and add their own agents.
  - `default_market`: the crowd above on one asset at $10, with a recorder. A long test runs it for two hours of market time and checks that the price stays with the fundamental (mean gap under 10 basis points).
  - Each agent of the crowd starts with $10 billion and 100 million units, while the agents we compare start with $100,000. The crowd used to have $100,000 too, and that broke long runs: after about 8 hours the value agents had spent all their cash, the exchange refused their buys, and nothing pulled the price back to the fundamental. Sells need no cash, so the price fell, on the live site from $100 to $17 in 9 days.
  - Our agents have the same settings here and in the paper trading of BTCUSDT, in basis points and dollars (`MAKER`, `MOMENTUM`, `REVERSION` and `NOISE` in `scenario.py`).
- Stylized facts of the default market, 10 seeds of 60 minutes, in `results/stylized.json` (`tools/run_market.py`, 1 second returns of the mid). Measured on the first market ($100, noise and value agents only); to be run again when the market is final:
  - Fat tails: excess kurtosis 3.7.
  - Returns have a negative autocorrelation at lag 1 (-0.25), where real markets are close to 0. The value agents pull the price back.
  - Volatility clusters, but briefly: the autocorrelation of absolute returns is 0.14 at 1 second, 0.07 at 2 seconds and about 0 after 10 seconds. In real markets it decays over hours or days. None of the phase 2 agents reacts to recent moves, so this is expected, and it is a baseline for the agents of phase 3.
  - Mean spread 2.9 ticks, both sides of the book present 99.8 percent of the time.
- Trading fees (start of phase 3): maker and taker fees in basis points of the trade value, rounded down per trade. The default market charges 1 bp to the taker and nothing to the maker, like a US stock. With fees the stylized facts barely move (kurtosis 3.6, spread 2.9).
- Rule based agents in `src/agents/` (phase 3). They start with cash and no shares, and never hold more than `max_position` long or short:
  - `MomentumAgent` compares the mid with the mid `lookback` steps ago and buys or sells at market when the move is larger than `threshold` ticks.
  - `MeanReversionAgent` keeps the last `window` mids, sells when the z score of the price is above `entry`, buys below `-entry` and closes its position when the z score is back under `exit`. Limit orders one tick inside the spread.
  - `MarketMakerAgent` keeps a buy and a sell `half_spread` ticks around the mid every step, moved against its inventory by `skew` ticks per unit held.
- Metrics per agent in `src/analysis/metrics.py`: profit, profit in percent, volatility, Sharpe, Sortino, maximum drawdown, win rate and trade count, from the equity (cash + position x last price) every second. Sharpe and Sortino are per second, not annualised. `trading_equity` leaves out the shares an agent started with, so the noise and value agents are judged on their own trades and not on the move of the price.
- The mixed market: `default_market(seed, n_momentum=5, n_reversion=5, n_maker=1)` adds the phase 3 agents to the crowd. `tools/run_mixed.py` runs it over many seeds and prints the metrics of each type. Results of 10 seeds of 60 minutes, in `results/maker1/mixed.json` and `results/maker3/mixed.json`. Profit per agent in percent of its starting capital over one hour, on trading equity, mean and deviation over the seeds:

  | Type | 1 market maker | 3 market makers |
  | --- | --- | --- |
  | market maker | +1.87 ± 0.04 | +0.78 ± 0.01 |
  | mean reversion | +0.09 ± 0.01 | +0.03 ± 0.02 |
  | value | +0.09 ± 0.19 | +0.07 ± 0.19 |
  | noise | -0.30 ± 0.07 | -0.35 ± 0.09 |
  | momentum | -0.34 ± 0.05 | -0.16 ± 0.04 |

  - The market maker earns the most, from the spread the noise agents pay. With three of them each earns less (1.87 to 0.78 percent) and together only a little more than one alone: the spread is shared, and it narrows from 2.4 to 2.2 ticks.
  - Mean reversion wins a little and momentum loses, in every seed. The fundamental has no trend, so moves tend to come back.
  - Noise agents lose in every seed once their starting shares are left out.
  - Value agents are not decided: the deviation over seeds is twice the mean. The fundamental moves little in one hour.
  - These runs were made on that first market, when the crowd was 20 noise and 5 value agents that also started with $100,000. The market maker no longer earns like this in the new one. In new runs the percentages of the crowd are far smaller, because its starting capital is larger, so compare by profit in ticks, which `tools/run_mixed.py` now prints too.
  - With one market maker the price keeps fat tails (excess kurtosis 5.5, up from 3.6). With three the tails go (-0.1) and the price becomes too regular. The base market for the next phases is the one with one market maker.

## Delays

Each agent can have two delays, set when it joins the market with `sim.add_agent(agent, cash, see_ms=300, send_ms=200)`:

- **`see_ms`, to see.** The agent sees the market, and its own account, as they were 300 ms ago.
- **`send_ms`, to send.** Its orders and cancels reach the exchange 200 ms after it decides. They are checked and matched when they arrive, so the order it wanted to take may be gone.

An example with both. A cheap sell order appears at 0 ms. The slow agent sees it at 300 ms and its buy arrives at 500 ms. An agent with no delay takes it at 100 ms, or at once if it acts after the seller in that step.

- **What it does not know yet.** `view.pending` lists the actions an agent sent and whose result it has not seen. Our rule agents wait while it is not empty. Without this a slow market maker sends new quotes every step, on top of others it does not know about.
- **The smallest delay is one step, 100 ms.** 1 ms and 100 ms are the same here, so the difference between a very fast firm and a fast one cannot be studied.
- **Delays count time, not steps**, so they also hold in the recorded real market, which has gaps.
- **Each agent has its own random generator**, made from the seed and its id. Adding an agent does not change the luck of the others, so two runs with the same seed can be compared one to one.
- A value agent reads the fundamental directly, and `see_ms` does not delay that. The crowd has no delay.

## Experiments

An experiment asks whether a strategy still makes money when it is slower than the others. It is one file in `experiments/`, with the strategies, the delays, the number of rivals, the hours and the seeds. Every strategy runs at every delay in four conditions, on the same seeds:

| | Trader | Rivals with the same strategy |
| --- | --- | --- |
| A | no delay | none |
| B | delay | none |
| C | delay | same delay |
| D | delay | no delay |

- **The differences.** B less A is the effect of being slow, C less B of having rivals, D less C of the rivals being faster. They are made inside each seed. If seed 1 gives $100 in A and $80 in B, and seed 2 gives $1,000 and $980, the effect is $20 less in both, even though the seeds are very different.
- **The measure** is the mean profit per hour after fees, with the interval that holds the true mean 95 times in 100.
- **The verdict** follows a rule fixed before any result. If the whole interval is above zero, the edge survives. If it is all below zero, it does not. If zero is inside, the edge is not shown.
- **The delay** is the total: half is to see the market and half to send orders.
- **The fastest** have no delay unless the file gives them one, `fast_ms`. That is then the delay of the trader in A and of the rivals in D.
- **The fee** is that of the market, unless the file says otherwise with `taker_fee_bps`. With 0, an edge smaller than the fee can be seen.

```
uv run python tools/experiment.py experiments/first-look.toml --workers 3
```

It writes `results/NAME/result.json`, with the commit and the settings needed to run it again. If it is stopped, the same command goes on from there. It refuses to mix runs made by different code or settings.

The backtest and the live paper trading (`tools/paper_result.py`) write the same format, with one row per day instead of one per seed. The format is explained in `src/experiment/result.py`.

## Exchange rules

Close to a real margin account, kept simple. Prices and cash are integers, in ticks.

- **Buys only with cash.** A buy is accepted if cash covers it plus the agent's resting buys, counted at their limit prices. A market buy is costed by walking the book.
- **Short selling with an initial margin.** A sell that would leave the agent short is accepted only if equity (cash + position x price) covers `initial_margin` percent (default 50) of the short's value. The price used is the higher of the order's price and the best bid. For a market sell, only the units that would really trade count.
- **Maintenance margin and forced buy in.** After every order, an agent that is short and whose equity, at the last trade price, is below `maintenance_margin` percent (default 25) of the short's value is liquidated: its resting orders are cancelled and its short is bought back at market. This repeats while liquidations make trades, since each one can move the price. If the book runs out, the rest is tried after the next order.
- **Fees.** Each trade pays `taker_fee_bps` (the incoming order) and `maker_fee_bps` (the resting order) in basis points of its value, rounded down. The fees leave the agents' cash and are kept in `exchange.fees`. A buy must also cover the larger of the two fees.
- Long positions are never liquidated. Cash can go negative only through a liquidation. Total cash plus the fees collected, and total units, never change.

## Paper trading rules

Our agents also trade on the real BTCUSDT market, on paper: they see the real book every 100 ms and send orders to `src/paper/exchange.py`. Nothing reaches Binance. Prices are in cents, quantities in units of 0.00001 BTC.

- **Crossing orders take the real levels.** A market order, or a limit order at or past the best price on the other side, takes the real levels of the book, best first, at each level's price, up to the quantity shown there. A market order drops what the 20 levels cannot fill.
- **Resting orders fill on real trades that beat them.** What is left of a limit order rests in our own book. It fills only when a real trade prints at a price strictly better than our limit (below a resting buy, above a resting sell): then every real order queued at our price has been filled, so ours would have been too. It fills at our limit, up to the real trade's quantity, shared between our orders best price first, then oldest first. This is cautious: we do not know our place in the real queue, so a trade at our own price never fills us.
- **We do not move the market.** Our fills do not change the real book or the real price, and two of our agents can take the same real level in the same step. With small orders this does not matter much. Our agents never trade with each other.
- **Fees are Binance's base spot rate**, 0.1 percent (10 basis points) for the taker and for the maker, ten times the simulated market's. Only our agents pay them.
- **Accounts, margins and the forced buy in are those of the exchange rules above.** The real market is one more account, `market`, on the other side of every fill. It pays no fees and is never liquidated.

## Backtest

The paper market above trades live, so it only learns how a strategy does as time passes: one day of results takes one day. The backtest runs the same agents on days that have already passed, as fast as the machine goes. A recorded day takes a few minutes.

**Why it is useful.** Live, every minute happens once, so only one set of settings can be tried on it. On recorded days, the same day can be run again with other settings (a wider spread for the market maker, a higher threshold for momentum) and the results compared. With the same files and the same seed, the result is always the same, so a change to an agent can be checked by running the same days again.

**The two inputs.**

- **The books.** The server records the real book (the 20 best bids and asks) every 100 ms since 2026-12-21 11:40 UTC, one file a day in `data/book/btcusdt/`, about 35 MB.
- **The trades.** They are not recorded, because Binance publishes every trade of a day for free on [data.binance.vision](https://data.binance.vision), one zip the day after, about 40 MB and 5 million trades. The backtest downloads it to `data/trades/btcusdt/` the first time a day is used. The trades are needed because a resting order fills only on a real trade that beats it (see the rules above): without them the market maker would never be filled.

**How they are put together.** Both are in time order. The backtest walks through the books, and with each book it hands over the trades that happened since the book before. For books at 12:00:00.000 and 12:00:00.100 and trades at .030 and .070:

```
step 1: book of .000, no trades
step 2: book of .100, trades of .030 and .070
```

Each step goes to `PaperMarket.tick`, the same call the live server makes: first the trades fill our resting orders, then the agents see the book and act. When the recorder stopped for a while, the trades of the gap come with the next book, so orders that were resting can still fill on them, and the agents act again only once books are back. Nothing in the agents or the paper market changes between live and backtest.

**What it does not show.** The rules are those of paper trading: our orders never move the real market, they arrive with no delay, and a resting order fills only on a trade strictly better than its price. So the results are a fair comparison between our agents, not what real money would have made.

**What comes out.** Each day is a market of its own: the agents start it with new cash, so the days can be averaged. For each agent and day: the profit in dollars and percent, the largest fall from a peak, the sharpe, sortino and win rate of the returns from one minute to the next, and the BTC held at the end. Also the start and end prices, our fills and the fees we paid. They are printed and saved to `results/backtest/result.json`, in the same format as an experiment (see "Experiments").

The code is in `src/feed/trades_file.py` (reading Binance's files), `src/paper/backtest.py` (pairing books and trades, running, measuring) and `tools/backtest.py` (the script). It runs on the server, where the books are:

```
uv run python tools/backtest.py --days 2026-12-22 2026-12-23 --seed 1
```

## Layout

```
src/exchange/    order book and matching engine
src/market/      event clock, reference price
src/paper/       paper trading against the real book
src/agents/      noise, rules, RL, LLM
src/envs/        Gymnasium environment
src/analysis/    metrics, bootstrap, plots
src/experiment/  experiments: settings, runs, statistics, result files
src/feed/        the real market: Binance feed, recorded books, trades, the log of our agents' trades
tests/           tests for all of the above, and the site in a real browser (test_site.py)
experiments/     one config file per experiment
results/         simulation logs and final tables
docs/            report
site/static/     the front end (plain HTML, CSS and JavaScript, no build step)
tools/           the scripts: live server, recorders, backtest, experiments, the data of the Strategies page
```

## Run it

Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```
uv sync            # environment with the base libraries and the dev tools
uv run pytest      # tests
uv run ruff check . # style
```

GitHub runs both on every push (`.github/workflows/tests.yml`). `tests/test_site.py` opens the site in Chrome and needs the playwright library: `uv run --with playwright pytest`. Without it those tests are skipped.

Extra libraries are installed only when a phase needs them: `uv sync --extra rl` (stable-baselines3, torch) and `uv sync --extra llm` (anthropic).

To see the site, start the live server, serve the folder and open it in a browser:

```
uv run python tools/live_server.py     # both markets, on ws://localhost:8765
cd site/static
python3 -m http.server 8000
# open http://localhost:8000
```

A new simulated market first runs 7 days of past, which takes a while; `--warm-up-days 0.01` starts it at once. Without the live server the Markets page stays empty and the Strategies page still works.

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
- 2026-12-19: trading fees, momentum, mean reversion and market maker agents, metrics per agent and type, the mixed market and its results. Phase 3 closed.
- 2026-12-23: our four agents paper trade the real BTCUSDT live on the server and show on the site next to the simulated market. Backtest on recorded days: on 21 and 22 December (36 hours, BTC up 6.5 percent) all four lost, from 7 to 11 percent and 97 percent for noise, and $119,879 of the $122,809 lost went to fees. They were tuned for the simulated market's fee of 1 basis point and trade almost every step; at Binance's 10 basis points that does not pay. No changes to them for now.
- 2026-12-23: new main question for the project: whether a slower individual trader can keep an edge against faster agents. It replaces "which kinds of agent make money".
- 2026-12-23: the price of the simulated market no longer falls away from the fundamental in long runs: the noise and value agents start with 1,000 times more cash.
- 2026-12-24: calm and agitated periods in the fundamental of the simulated market, and a smaller error for the value agents.
- 2026-12-24: finer tick (the stock costs $1,000) and few orders of uneven sizes in the simulated market. The back and forth of the price at 1 second is gone. All four of our agents lose money in it with their old settings.
- 2026-12-25: the simulated market moves with news, and a new crowd (liquidity, flow and value agents) replaces most of the noise agents. One unit costs $10, so orders can be as small as in BTCUSDT. Our four agents have the same settings as in the paper trading. This market is `sim-v1`.
- 2026-12-25: delays to see the market and to send orders, for each agent. Each agent now has its own random generator, so a seed no longer gives the same run as before this date.
- 2026-12-25: experiments. One file describes each one, `tools/experiment.py` runs it on many seeds and saves means with their intervals. The backtest and the paper trading now save the same format. No experiment has been run for a conclusion yet.
- 2026-12-25: `sim-v2`. The same market with other numbers, so the price no longer keeps moving after news. 34 of 43 measures are within the range of BTCUSDT, against 27 on the same seeds.
- 2026-12-25: a search for patterns in real BTCUSDT, from seconds to a day, and for fast strategies on Binance futures. One was confirmed on prices: the jump after a funding payment of 1 percent or more.
- 2026-12-26: the Strategies page: the fast strategy (the jump after funding, with a stop of 5 percent) and the slow one (trend and flag) side by side, on real prices, with delays and rivals. The fast one counted since 2021. On the contracts of OKX open to Europe it loses money.
- 2026-12-27: paper trading of the fast strategy on new prices, at four delays, recorded from this day.
- 2026-12-31: the site looks like a trading terminal, with screens and a command line, and has a Findings screen. Arrows on the chart by candle and agent. The project is now called "Edge: Co-located vs Delayed Trader".
- 2026-12-31: every trade of our agents is kept in daily files. GitHub runs the style check and the tests on every push, and a new test opens every screen of the site in a browser.
