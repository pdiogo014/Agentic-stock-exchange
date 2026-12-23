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

START_PRICE = 10_000  # $100.00 with a tick of $0.01
CASH = 10_000_000  # $100,000, for each agent we compare
CROWD_CASH = 1_000 * CASH  # $100,000,000, for each noise and value agent of the crowd
POSITION = 1_000  # shares per agent of the crowd, $100,000 at the start price


def default_market(seed, n_noise=20, n_value=5, n_momentum=0, n_reversion=0, n_maker=0):
    """A market like one liquid stock, ready to run.

    The fundamental has no pull to a mean (kappa 0) and a shock of 0.4 ticks per
    100 ms step, about 2 percent a day. The noise and value agents are the crowd: they
    make the market the others trade in. Each starts with CROWD_CASH and POSITION
    shares, enough to never run out. With only CASH the value agents spent it all in
    about 8 hours, their buys were refused and the price fell away from the fundamental.
    The fundamental gets its own seed (seed + 1000), so its path does not
    share random numbers with the agents. Same seed, same market.

    Trades pay fees like a US stock: 1 basis point for the taker (1 tick per unit at
    the start price), nothing for the maker.

    n_momentum, n_reversion and n_maker add the phase 3 agents after the others, with
    their default parameters, CASH and no shares, since their position limits count
    from zero. With all three at 0 this is the phase 2 market.
    """
    fundamental = Fundamental(mean=START_PRICE, kappa=0, sigma=0.4, seed=seed + 1000)
    sim = Simulation(
        Exchange(taker_fee_bps=1, maker_fee_bps=0),
        initial_price=START_PRICE,
        seed=seed,
        fundamental=fundamental,
        recorder=Recorder(),
    )
    for i in range(n_noise):
        sim.add_agent(NoiseAgent(f"noise{i}"), cash=CROWD_CASH, position=POSITION)
    for i in range(n_value):
        sim.add_agent(ValueAgent(f"value{i}", fundamental), cash=CROWD_CASH, position=POSITION)
    for i in range(n_momentum):
        sim.add_agent(MomentumAgent(f"momentum{i}"), cash=CASH)
    for i in range(n_reversion):
        sim.add_agent(MeanReversionAgent(f"reversion{i}"), cash=CASH)
    for i in range(n_maker):
        sim.add_agent(MarketMakerAgent(f"maker{i}"), cash=CASH)
    return sim