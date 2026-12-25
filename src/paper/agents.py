"""Our four agents on the real BTCUSDT market, with their settings in basis points
of the price and in dollars.

The agents count in ticks and units. Their default settings are for a market at $100
where one tick is one basis point and one unit is $100. On BTCUSDT a tick is one cent
and a unit is 0.00001 BTC, so the same numbers would quote a thousand times too close
and trade $9 at a time. Here every setting is given as a share of the price or as a dollar amount, and
turned into ticks and units at the current price. rescale() does it again when the
price has moved, without touching what the agents remember.
"""
from src.agents.market_maker import MarketMakerAgent
from src.agents.mean_reversion import MeanReversionAgent
from src.agents.momentum import MomentumAgent
from src.agents.noise import NoiseAgent
from src.feed.binance import PRICE_SCALE, QTY_SCALE

BPS = 10_000

# The defaults of the agents, at $100: 1 tick = 1 basis point, 1 unit = $100. The simulated
# market has the same settings (see src/market/scenario.py).
MAKER_HALF_SPREAD_BPS = 2
MAKER_SKEW_BPS_AT_LIMIT = 10  # 0.05 ticks per unit * 200 units
MAKER_QUOTE_USD = 1_000
MAKER_LIMIT_USD = 20_000
MOMENTUM_THRESHOLD_BPS = 3
TRADER_ORDER_USD = 500
TRADER_LIMIT_USD = 10_000
NOISE_OFFSET_BPS = 5
NOISE_ORDER_USD = 500


def ticks(bps, price):
    """bps basis points of price (in cents), in ticks of one cent, at least 1."""
    return max(1, round(price * bps / BPS))


def units(usd, price):
    """Units of 0.00001 BTC worth usd dollars at price (in cents), at least 1."""
    return max(1, round(usd * PRICE_SCALE * QTY_SCALE / price))


def make_agents(price):
    """The four agents of the simulated market, set for price."""
    agents = [
        MarketMakerAgent("market_maker"),
        MomentumAgent("momentum"),
        MeanReversionAgent("mean_reversion"),
        NoiseAgent("noise_1"),  # the same names as in the simulated market, so the site joins them
    ]
    rescale(agents, price)
    return agents


def rescale(agents, price):
    """Set each agent's ticks and units for price. History and open orders stay."""
    for agent in agents:
        if isinstance(agent, MarketMakerAgent):
            agent.half_spread = ticks(MAKER_HALF_SPREAD_BPS, price)
            agent.quantity = units(MAKER_QUOTE_USD, price)
            agent.max_position = units(MAKER_LIMIT_USD, price)
            agent.skew = price * MAKER_SKEW_BPS_AT_LIMIT / BPS / agent.max_position
        elif isinstance(agent, MomentumAgent):
            agent.threshold = ticks(MOMENTUM_THRESHOLD_BPS, price)
            agent.quantity = units(TRADER_ORDER_USD, price)
            agent.max_position = units(TRADER_LIMIT_USD, price)
        elif isinstance(agent, MeanReversionAgent):
            agent.quantity = units(TRADER_ORDER_USD, price)
            agent.max_position = units(TRADER_LIMIT_USD, price)
        elif isinstance(agent, NoiseAgent):
            agent.max_offset = ticks(NOISE_OFFSET_BPS, price)
            agent.max_quantity = units(NOISE_ORDER_USD, price)
