"""Means with their margin of error, and the verdict on an edge."""
import statistics

from scipy.stats import t

SURVIVES = "edge survives"
LOST = "edge does not survive"
NOT_SHOWN = "edge not shown"


def interval(values, confidence=0.95):
    """The mean of the values and the interval that holds the true mean with this
    confidence (Student's t, right for few values). Values must be independent: one per
    seed or per day. low and high are None with fewer than 2 values."""
    n = len(values)
    mean = statistics.fmean(values)
    if n < 2:
        return {"mean": mean, "low": None, "high": None, "n": n}
    margin = float(t.ppf((1 + confidence) / 2, n - 1)) * statistics.stdev(values) / n ** 0.5
    return {"mean": mean, "low": mean - margin, "high": mean + margin, "n": n}


def verdict(profit):
    """The rule, fixed before any result. profit: interval() of the profit after fees.
    All of it above zero: the edge survives. All below: it does not. Else, not shown."""
    if profit["low"] is not None and profit["low"] > 0:
        return SURVIVES
    if profit["high"] is not None and profit["high"] < 0:
        return LOST
    return NOT_SHOWN
