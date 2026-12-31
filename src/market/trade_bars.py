"""What each of our agents bought and sold in every candle, for the arrows on the chart.

Our agents trade up to a hundred times a minute, so the last trades kept for the site
cover only a few minutes. One short row for each agent and candle covers days.
"""

KEEP = 300  # candles kept per size: 5 hours of 1 minute candles, 12 days of 1 hour ones


class TradeBars:
    """For every candle size and agent, rows [start, buys, quantity bought, dollars paid,
    sells, quantity sold, dollars received], oldest first. A candle with no trades of the
    agent has no row."""

    def __init__(self, sizes):
        """sizes: name of the candle size -> milliseconds."""
        self.sizes = sizes
        self.rows = {key: {} for key in sizes}

    def add(self, name, side, qty, price, t):
        """Add one trade of an agent to the candle it is in, in every size."""
        first = 1 if side == "buy" else 4
        for key, size in self.sizes.items():
            rows = self.rows[key].setdefault(name, [])
            start = t - t % size
            if not rows or rows[-1][0] != start:
                rows.append([start, 0, 0, 0.0, 0, 0, 0.0])
                while rows[0][0] <= start - KEEP * size:
                    rows.pop(0)
            row = rows[-1]
            row[first] += 1
            row[first + 1] += qty
            row[first + 2] += qty * price

    def add_rows(self, trades):
        """Add trades in the shape the site gets them, each to the agents on its sides."""
        for t in trades:
            for name, side in ((t["buyer"], "buy"), (t["seller"], "sell")):
                if name:
                    self.add(name, side, t["qty"], t["price"], t["t"])

    def message(self):
        """The rows for a page that connects, without the noise of the sums."""
        return {key: {name: [[round(x, 5) for x in row] for row in rows] for name, rows in agents.items()}
                for key, agents in self.rows.items()}
