"""Ready made markets. The default one is used by the phase 2 test, the analysis and the site."""
from src.agents.flow import FlowAgent
from src.agents.liquidity import LiquidityAgent
from src.agents.market_maker import MarketMakerAgent
from src.agents.mean_reversion import MeanReversionAgent
from src.agents.momentum import MomentumAgent
from src.agents.value import ValueAgent
from src.exchange.exchange import Exchange
from src.market.news import News
from src.market.recorder import Recorder
from src.market.simulation import Simulation

# The name of this market. Results say which market they come from, so a change to anything
# that moves the price (these numbers, News, the crowd) needs a new name and new measures
# in results/NAME/realism.json.
MARKET = "sim-v2"

TICKS_PER_DOLLAR = 10_000  # a tick is $0.0001
START_PRICE = 100_000  # $10.00, so a tick is 0.1 basis points and orders can be as small as $10
SIGMA = 2.8  # ticks, the average move of the fundamental in one step
CASH = 100_000 * TICKS_PER_DOLLAR  # $100,000, for each agent we compare
CROWD_CASH = 100_000 * CASH  # $10 billion, for each agent of the crowd: it must never run out
POSITION = 100_000_000  # units per agent of the crowd, $1 billion at the start price
# Calm and agitated periods, as (size, steps): moods of about 10 minutes, 6 hours and 3 days.
# Chosen so that volatility clusters like in 60 days of BTCUSDT 1 minute candles.
REGIMES = ((0.4, 6_000), (0.4, 216_000), (0.3, 2_592_000))
# The value agents of this market. The defaults of the liquidity and flow agents and of
# News were chosen with these, against BTCUSDT.
VALUE = {"p_act": 0.25, "obs_sigma": 1, "min_gap": 4, "scale": 2, "tail": 0.62, "max_quantity": 30_000}
# The agents we compare, with the settings they have in the paper trading of BTCUSDT. There
# they are in basis points and dollars: here 10 ticks are 1 basis point and 1 unit is $10.
# So the maker quotes 2 basis points from the mid, $1,000 a side, and holds at most $20,000.
MAKER = {"half_spread": 20, "skew": 0.05, "quantity": 100, "max_position": 2_000}
MOMENTUM = {"threshold": 30, "quantity": 50, "max_position": 1_000}
REVERSION = {"quantity": 50, "max_position": 1_000}
NOISE = {"p_act": 0.05, "max_offset": 50, "max_quantity": 50}


def crowd_market(seed, start_ms=0, recorder=None, n_liquidity=20, n_flow=10, n_value=5):
    """The market with only its crowd, the agents that make the market the others trade in.
    Every simulated market starts here, so there is one recipe: default_market adds the
    agents of an experiment, live_sim.build_market adds the four of the site.

    The fundamental moves with news (see News), about 2.6 percent a day on average: REGIMES
    makes some periods calm and others agitated.

    Liquidity agents fill the book with limit orders and move them when the value moves.
    Flow agents trade against them, mostly after news and many times on the same side.
    Value agents trade whenever the price is away from the value, and so keep the two
    together. Each starts with CROWD_CASH and POSITION units.

    The fundamental gets its own seed (seed + 1000), so its path does not share random
    numbers with the agents. Same seed, same market.

    Trades pay fees like a US stock: 1 basis point for the taker (10 ticks per unit at
    the start price), nothing for the maker.
    """
    sim = Simulation(
        Exchange(taker_fee_bps=1, maker_fee_bps=0),
        initial_price=START_PRICE,
        seed=seed,
        fundamental=News(mean=START_PRICE, sigma=SIGMA, seed=seed + 1000, regimes=REGIMES),
        recorder=recorder,
    )
    sim.time_ms = start_ms
    crowd = [LiquidityAgent(f"liquidity{i}", sim.fundamental) for i in range(n_liquidity)]
    crowd += [FlowAgent(f"flow{i}", sim.fundamental) for i in range(n_flow)]
    crowd += [ValueAgent(f"value{i}", sim.fundamental, **VALUE) for i in range(n_value)]
    for agent in crowd:
        sim.add_agent(agent, cash=CROWD_CASH, position=POSITION)
    return sim


def default_market(seed, n_liquidity=20, n_flow=10, n_value=5, n_momentum=0, n_reversion=0, n_maker=0):
    """crowd_market with a recorder and the agents of an experiment, ready to run.

    n_momentum, n_reversion and n_maker add the phase 3 agents after the crowd, with the
    settings in MOMENTUM, REVERSION and MAKER, CASH and no units, since their position
    limits count from zero.
    """
    sim = crowd_market(seed, recorder=Recorder(), n_liquidity=n_liquidity, n_flow=n_flow, n_value=n_value)
    for i in range(n_momentum):
        sim.add_agent(MomentumAgent(f"momentum{i}", **MOMENTUM), cash=CASH)
    for i in range(n_reversion):
        sim.add_agent(MeanReversionAgent(f"reversion{i}", **REVERSION), cash=CASH)
    for i in range(n_maker):
        sim.add_agent(MarketMakerAgent(f"maker{i}", **MAKER), cash=CASH)
    return sim
