from src.agents.noise import NoiseAgent
from src.agents.value import ValueAgent
from src.exchange.exchange import Exchange
from src.market.fundamental import Fundamental
from src.market.recorder import Recorder
from src.market.simulation import Simulation

START_PRICE = 10_000
CASH = 10_000_000
POSITION = 1_000


def default_market(seed, n_noise=20, n_value=5):
    fundamental = Fundamental(mean=START_PRICE, kappa=0, sigma=0.4, seed=seed + 1000)
    sim = Simulation(
        Exchange(),
        initial_price=START_PRICE,
        seed=seed,
        fundamental=fundamental,
        recorder=Recorder(),
    )
    for i in range(n_noise):
        sim.add_agent(NoiseAgent(f"noise{i}"), cash=CASH, position=POSITION)
    for i in range(n_value):
        sim.add_agent(ValueAgent(f"value{i}", fundamental), cash=CASH, position=POSITION)
    return sim