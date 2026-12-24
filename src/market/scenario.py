"""Ready made markets. The default one is used by the phase 2 test, the analysis and the site."""
from src.agents.market_maker import MarketMakerAgent
from src.agents.mean_reversion import MeanReversionAgent
from src.agents.momentum import MomentumAgent
from src.agents.noise import NoiseAgent
from src.agents.value import ValueAgent
from src.exchange.exchange import Exchange
from src.market.fundamental import Fundamental
from src.market.recorder import Recorder
from src.market.simulation import Simulation

START_PRICE = 100_000  # $1,000.00 with a tick of $0.01, so a tick is 0.1 basis points
SIGMA = 4  # ticks, the average shock of the fundamental in one step
CASH = 10_000_000  # $100,000, for each agent we compare
CROWD_CASH = 10_000 * CASH  # $1,000,000,000, for each noise and value agent of the crowd
POSITION = 1_000  # shares per agent of the crowd, $1,000,000 at the start price
# Calm and agitated periods, as (size, steps): moods of about 10 minutes, 6 hours and 3 days.
# Chosen so that volatility clusters like in 60 days of BTCUSDT 1 minute candles.
REGIMES = ((0.4, 6_000), (0.4, 216_000), (0.3, 2_592_000))
VALUE_ERROR = 3  # ticks of error of the value agents on the fundamental
# The orders of the crowd: few, and of very uneven sizes, like the trades of BTCUSDT.
CROWD_ACT = 0.05  # chance that a noise or value agent acts in a step
CROWD_MAX = 200  # shares, the largest order
CROWD_TAIL = 1.1  # how rare large orders are (see draw_quantity)


def default_market(seed, n_noise=20, n_value=5, n_momentum=0, n_reversion=0, n_maker=0):
    """A market like one liquid stock, ready to run.

    The fundamental has no pull to a mean (kappa 0) and a shock of SIGMA ticks per
    100 ms step, about 2 percent a day, on average: REGIMES makes some periods calm and
    others agitated. The value agents see it with an error of VALUE_ERROR ticks.

    The noise and value agents are the crowd: they make the market the others trade in.
    Each starts with CROWD_CASH and POSITION shares, enough to never run out. With only
    CASH the value agents spent it all in about 8 hours, their buys were refused and the
    price fell away from the fundamental.

    The fundamental gets its own seed (seed + 1000), so its path does not
    share random numbers with the agents. Same seed, same market.

    Trades pay fees like a US stock: 1 basis point for the taker (10 ticks per unit at
    the start price), nothing for the maker.

    n_momentum, n_reversion and n_maker add the phase 3 agents after the others, with
    their default parameters, CASH and no shares, since their position limits count
    from zero. With all three at 0 this is the phase 2 market.
    """
    fundamental = Fundamental(mean=START_PRICE, kappa=0, sigma=SIGMA, seed=seed + 1000, regimes=REGIMES)
    sim = Simulation(
        Exchange(taker_fee_bps=1, maker_fee_bps=0),
        initial_price=START_PRICE,
        seed=seed,
        fundamental=fundamental,
        recorder=Recorder(),
    )
    for i in range(n_noise):
        noise = NoiseAgent(f"noise{i}", p_act=CROWD_ACT, max_quantity=CROWD_MAX, tail=CROWD_TAIL)
        sim.add_agent(noise, cash=CROWD_CASH, position=POSITION)
    for i in range(n_value):
        value = ValueAgent(f"value{i}", fundamental, p_act=CROWD_ACT, obs_sigma=VALUE_ERROR, max_quantity=CROWD_MAX, tail=CROWD_TAIL)
        sim.add_agent(value, cash=CROWD_CASH, position=POSITION)
    for i in range(n_momentum):
        sim.add_agent(MomentumAgent(f"momentum{i}"), cash=CASH)
    for i in range(n_reversion):
        sim.add_agent(MeanReversionAgent(f"reversion{i}"), cash=CASH)
    for i in range(n_maker):
        sim.add_agent(MarketMakerAgent(f"maker{i}"), cash=CASH)
    return sim