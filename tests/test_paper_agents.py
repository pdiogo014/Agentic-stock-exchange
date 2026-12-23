"""Our agents set for the real BTCUSDT price: basis points and dollars to ticks and units."""
import random

import pytest

from src.agents.market_maker import MarketMakerAgent
from src.agents.mean_reversion import MeanReversionAgent
from src.agents.momentum import MomentumAgent
from src.agents.noise import NoiseAgent
from src.exchange.order import Side
from src.feed.binance import BookTop
from src.market.view import make_view
from src.paper.agents import make_agents, rescale, ticks, units
from src.paper.exchange import PaperExchange

PRICE = 9_000_000  # $90,000.00 in cents


def by_type(agents, kind):
    return next(a for a in agents if isinstance(a, kind))


# Basis points and dollars


def test_ticks_are_a_share_of_the_price():
    assert ticks(2, PRICE) == 1_800  # 2 bps of $90,000 = $18
    assert ticks(1, 10_000) == 1  # at $100, 1 bp is 1 cent


def test_ticks_are_never_below_one():
    assert ticks(2, 100) == 1


def test_units_are_worth_the_dollars():
    assert units(1_000, PRICE) == 1_111  # $1,000 / $90,000 = 0.01111 BTC
    assert units(90_000, PRICE) == 100_000  # 1 BTC


def test_units_are_never_below_one():
    assert units(0.01, PRICE) == 1


# The agents


def test_the_four_agents():
    agents = make_agents(PRICE)
    assert [a.agent_id for a in agents] == ["market_maker", "momentum", "mean_reversion", "noise_1"]


def test_market_maker_settings():
    mm = by_type(make_agents(PRICE), MarketMakerAgent)
    assert mm.half_spread == 1_800
    assert mm.quantity == 1_111
    assert mm.max_position == 22_222
    assert mm.skew * mm.max_position == pytest.approx(9_000)  # 10 bps at the limit


def test_momentum_settings():
    m = by_type(make_agents(PRICE), MomentumAgent)
    assert m.threshold == 2_700
    assert m.quantity == 556
    assert m.max_position == 11_111
    assert m.lookback == 50 and m.p_act == 0.1


def test_mean_reversion_settings():
    r = by_type(make_agents(PRICE), MeanReversionAgent)
    assert r.quantity == 556
    assert r.max_position == 11_111
    assert (r.window, r.entry, r.exit) == (300, 2.0, 0.5)


def test_noise_settings():
    n = by_type(make_agents(PRICE), NoiseAgent)
    assert n.max_offset == 4_500
    assert n.max_quantity == 556


def test_rescale_follows_the_price_and_keeps_the_history():
    agents = make_agents(PRICE)
    m = by_type(agents, MomentumAgent)
    m.history = [PRICE, PRICE + 10]
    rescale(agents, 2 * PRICE)
    assert m.threshold == 5_400
    assert m.quantity == 278
    assert m.history == [PRICE, PRICE + 10]


# On the paper exchange


def test_market_maker_quotes_18_dollars_from_the_real_mid():
    ex = PaperExchange()
    ex.open_account("market_maker", 10**12)
    ex.on_book(BookTop(1, [(PRICE - 1, 50_000)], [(PRICE + 1, 50_000)]))
    mm = by_type(make_agents(PRICE), MarketMakerAgent)
    view = make_view(ex, "market_maker", 0, PRICE)
    actions = mm.act(view, random.Random(1))
    assert [(a.side, a.price, a.quantity) for a in actions] == [
        (Side.BUY, PRICE - 1_800, 1_111),
        (Side.SELL, PRICE + 1_800, 1_111),
    ]
    for a in actions:
        ex.submit("market_maker", a.side, a.price, a.quantity)
    assert len(ex.book.orders) == 2  # both rest: neither crosses the real book
