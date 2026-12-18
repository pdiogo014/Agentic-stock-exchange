"""Measures of the stylized facts of a market: fat tails, no memory in returns,
volatility clustering, and the spread.
"""
import math


def sample(xs, every):
    """Keep one value out of every `every`, starting with the first."""
    return xs[::every]


def returns(prices):
    """Log returns between consecutive prices. One fewer than the prices."""
    result = []
    for i in range(1, len(prices)):
        result.append(math.log(prices[i] / prices[i - 1]))
    return result


def kurtosis(xs):
    """Excess kurtosis: 0 for a normal distribution, above 0 for fat tails."""
    n = len(xs)
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / n
    if var == 0:
        raise ValueError("kurtosis needs values that are not all equal")
    m4 = sum((x - m) ** 4 for x in xs) / n
    return m4 / var ** 2 - 3


def autocorrelation(xs, lag):
    """How much a value looks like the one `lag` places before it, from -1 to 1."""
    n = len(xs)
    m = sum(xs) / n
    den = sum((x - m) ** 2 for x in xs)
    if den == 0:
        raise ValueError("autocorrelation needs values that are not all equal")
    num = 0
    for t in range(n - lag):
        num += (xs[t] - m) * (xs[t + lag] - m)
    return num / den


def spreads(snapshots):
    """Best ask minus best bid, for the snapshots with both sides of the book."""
    result = []
    for s in snapshots:
        if s.best_bid is not None and s.best_ask is not None:
            result.append(s.best_ask - s.best_bid)
    return result


def last_prices(snapshots):
    """The last trade price of every snapshot, from the first trade on."""
    prices = []
    for s in snapshots:
        if s.last_price is not None:
            prices.append(s.last_price)
    return prices


def mid_prices(snapshots):
    """The mid of every snapshot with both sides of the book, with its half tick.

    Unlike the last price, the mid does not jump between bid and ask with each
    trade, so its returns are free of the bid-ask bounce.
    """
    prices = []
    for s in snapshots:
        if s.best_bid is not None and s.best_ask is not None:
            prices.append((s.best_bid + s.best_ask) / 2)
    return prices


def summary(snapshots, every=10, price="last"):
    """All the measures for one run.

    every: returns are taken over this many steps.
    price: "last" for the last trade price, "mid" for the mid of the book.
    """
    if price == "last":
        prices = last_prices(snapshots)
    elif price == "mid":
        prices = mid_prices(snapshots)
    else:
        raise ValueError(f"price must be 'last' or 'mid', got {price!r}")
    r = returns(sample(prices, every))
    abs_r = []
    for x in r:
        abs_r.append(abs(x))
    s = spreads(snapshots)
    return {
        "kurtosis":        kurtosis(r),
        "acf_returns":     autocorrelation(r, 1),
        "acf_abs_returns": autocorrelation(abs_r, 1),
        "mean_spread":     sum(s) / len(s),
        "two_sided":       len(s) / len(snapshots),
    }


def acf_profile(xs, max_lag):
    """The autocorrelation of xs at every lag from 1 to max_lag, in order.

    profile[0] is lag 1. A curve that falls slowly means a long memory.
    """
    profile = []
    for lag in range(1, max_lag + 1):
        profile.append(autocorrelation(xs, lag))
    return profile


def abs_return_profile(snapshots, every, price, max_lag):
    """The acf_profile of the absolute returns of one run: how long volatility clusters.

    every: returns are taken over this many steps.
    price: "last" for the last trade price, "mid" for the mid of the book.
    """
    if price == "last":
        prices = last_prices(snapshots)
    elif price == "mid":
        prices = mid_prices(snapshots)
    else:
        raise ValueError(f"price must be 'last' or 'mid', got {price!r}")
    r = returns(sample(prices, every))
    abs_r = []
    for x in r:
        abs_r.append(abs(x))
    return acf_profile(abs_r, max_lag)
