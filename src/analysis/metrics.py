"""How well each agent did, from its equity at each step.

equity = cash + position * last price, in ticks. Fees are already out of the cash.
From the equity: profit and profit_pct, and max_drawdown (largest fall from a peak,
as a fraction of the peak). From the simple returns of the equity: volatility
(population deviation), sharpe (mean / volatility) and sortino (mean / downside
deviation, sqrt of the mean of min(r, 0) squared), both per period with a risk free
rate of 0 and not annualised, and win_rate (positive share of the returns that are
not 0). Measures that cannot be computed are None.
"""
import math
import statistics

from src.analysis.stylized import sample


def equity(snapshots, agent_id):
    """cash + position * last price at each snapshot, in ticks. Snapshots before the first
    trade have no last price and are left out."""
    result = []
    for s in snapshots:
        if s.last_price is None:
            continue
        value = s.cash[agent_id] + s.positions[agent_id] * s.last_price
        result.append(value)
    return result

def start_position(snapshots, agent_id):
    """The agent's position before the first step: its position in the first snapshot
    minus the units it bought and plus the units it sold in that step, forced buy ins
    included.
    """
    first = snapshots[0]
    position = first.positions[agent_id]
    for t in first.trades + first.liquidations:
        if t.buyer_id == agent_id:
            position -= t.quantity
        if t.seller_id == agent_id:
            position += t.quantity
    return position


def trading_equity(snapshots, agent_id):
    """Equity without the shares the agent started with: cash + (position - start
    position) * last price. What is left is the result of its own trades, not the move
    of the price on shares it was given. Same as equity for an agent that starts with
    no shares. Snapshots before the first trade are left out, as in equity.
    """
    start = start_position(snapshots, agent_id)
    result = []
    for s in snapshots:
        if s.last_price is None:
            continue
        result.append(s.cash[agent_id] + (s.positions[agent_id] - start) * s.last_price)
    return result


def profit(values):
    """Last value minus the first."""
    return values[-1] - values[0]

def profit_pct(values):
    """Profit in percent of the first value."""
    return (profit(values) / values[0]) * 100

def simple_returns(values):
    """(new - old) / old between consecutive values. One fewer than the values."""
    result = []
    for i in range(1, len(values)):
        result.append((values[i] - values[i- 1]) / values[i - 1])
    return result

def volatility(rets):
    """Population deviation of the returns. 0.0 if there are none."""
    if len(rets) == 0: 
        result = 0.0
    else:
        result = statistics.pstdev(rets)
    return result

def sharpe(rets):
    """Mean return over volatility, per period. None when the volatility is 0."""
    vol = volatility(rets)
    if vol == 0:
        return None
    else:
        return statistics.mean(rets) / vol

def sortino(rets):
    """Mean return over the downside deviation. None when there are no losses."""
    if len(rets) == 0:
        return None
    total = 0
    for r in rets:
        loss = min(r, 0)
        total += loss ** 2
    downside = math.sqrt(total / len(rets))
    if downside == 0:
        return None
    return statistics.mean(rets) / downside



def max_drawdown(values):
    """Largest fall from a peak, as a fraction of that peak. 0.0 if it never falls."""
    peak = values[0]
    worst = 0.0
    for v in values:
        peak = max(peak, v)
        fall = (peak - v) / peak
        worst = max(worst, fall)
    return worst

def win_rate(rets):
    """Share of positive returns among those that are not 0. None if all are 0."""
    non_zero = []
    count = 0
    for r in rets:
        if r != 0:
            non_zero.append(r)
        if r > 0:
            count += 1
    if len(non_zero) == 0:
        return None
    return count / len(non_zero)
    

def curve_metrics(values):
    """The metrics of a curve of equity in dollars with one value a minute. The result files
    use these for the simulated and the real market, so the two can be compared."""
    rets = simple_returns(values)
    return {
        "profit_usd": round(profit(values), 2),
        "profit_pct": profit_pct(values),
        "max_drawdown": max_drawdown(values),
        "sharpe": sharpe(rets),
        "sortino": sortino(rets),
        "win_rate": win_rate(rets),
    }


def trade_count(snapshots, agent_id):
    """Trades the agent was in, its own and forced buy ins. Each trade counts once."""
    count = 0
    for s in snapshots:
        for t in s.trades + s.liquidations:
            if t.buyer_id == agent_id or t.seller_id == agent_id:
                count += 1
    return count

def agent_metrics(snapshots, agent_id, every=10, trading=False):
    """Every measure in one dict. The equity is sampled every `every` steps; the trades
    are counted in every step. trading=True uses trading_equity instead of equity."""
    if trading:
        values = sample(trading_equity(snapshots, agent_id), every)
    else:
        values = sample(equity(snapshots, agent_id), every)
    rets = simple_returns(values)
    return {
        "profit": profit(values),
        "profit_pct": profit_pct(values),
        "volatility": volatility(rets),
        "sharpe": sharpe(rets),
        "sortino": sortino(rets),
        "max_drawdown": max_drawdown(values),
        "win_rate": win_rate(rets),
        "trades": trade_count(snapshots, agent_id),
    }


def agent_type(agent_id):
    """The id without its number at the end: "noise12" -> "noise"."""
    return agent_id.rstrip("0123456789")


def metrics_by_type(snapshots, every=10, trading=False):
    """agent_metrics averaged over the agents of each type, plus "agents", how many
    there are. A measure that is None for an agent is left out of its average, and
    is None if it is None for every agent of the type. trading is passed to
    agent_metrics.
    """
    groups = {}
    for agent_id in snapshots[0].cash:
        t = agent_type(agent_id)
        if t not in groups:
            groups[t] = []
        groups[t].append(agent_metrics(snapshots, agent_id, every, trading))

    result = {}
    for t, rows in groups.items():
        averages = {"agents": len(rows)}
        for key in rows[0]:
            values = [row[key] for row in rows if row[key] is not None]
            if values:
                averages[key] = sum(values) / len(values)
            else:
                averages[key] = None
        result[t] = averages
    return result
