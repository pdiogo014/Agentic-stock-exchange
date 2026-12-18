"""The exchange: the only way agents reach the book and their accounts."""
from src.exchange.account import Account, Accounts
from src.exchange.book import OrderBook
from src.exchange.order import Order, Side
from src.exchange.trade import Trade


def fee(value: int, bps: int) -> int:
    """The fee on a trade worth `value` ticks at `bps` basis points, rounded down."""
    return value * bps // 10000


class Exchange:
    """One asset: the order book, the agents' accounts and the order ids.

    Buys only with cash. Short selling with an initial margin (see _check_sell).
    Every trade pays a taker fee and a maker fee (see _charge_fees), kept in fees.
    """

    def __init__(self, initial_margin: int = 50, maintenance_margin: int = 25, taker_fee_bps: int = 0, maker_fee_bps: int = 0) -> None:
        """Empty book, no accounts, first order id 1.

        initial_margin: percent of a short position's value that equity must cover.
        maintenance_margin: percent below which a short is bought back by force.
        taker_fee_bps: fee of the incoming order that crosses the book, in basis points.
        maker_fee_bps: fee of the resting order, in basis points.
        Raise ValueError if either is negative.
        """
        self.book = OrderBook()
        self.accounts = Accounts()
        self.initial_margin = initial_margin
        self.next_order_id = 1
        self.maintenance_margin = maintenance_margin
        self.last_price = None
        self.liquidations = []
        self.taker_fee_bps = taker_fee_bps
        self.maker_fee_bps = maker_fee_bps
        if self.taker_fee_bps < 0 or self.maker_fee_bps < 0:
            raise ValueError("fees must not be negative")
        self.fees = 0

    def open_account(self, agent_id: str, cash: int, position: int = 0) -> Account:
        """Open an account with this cash and these units, and return it."""
        account = self.accounts.open(agent_id, cash)
        account.position = position
        return account

    def submit(self, agent_id: str, side: Side, price: int | None, quantity: int) -> tuple[int, list[Trade]]:
        """Check, number, match and settle an order. Returns (order_id, trades).

        Raise KeyError if the agent has no account, ValueError if the order is bad or
        breaks a limit. A refused order uses no id and changes nothing.
        """
        account = self.accounts.get(agent_id)
        order = Order(self.next_order_id, agent_id, side, price, quantity)
        if side == Side.BUY:
            if price is None:
                units, cost = self.book.cost_to_fill(Side.BUY, quantity)
            else:
                cost = price * quantity
            cost += fee(cost, max(self.taker_fee_bps, self.maker_fee_bps))
            self._check_buy(account, cost)
        else:
            if price is None:
                units, _ = self.book.cost_to_fill(Side.SELL, quantity)
                if units > 0:
                    best_bid = self.book.best_bid()
                    assert best_bid is not None
                    self._check_sell(account, best_bid, units)
            else:
                self._check_sell(account, price, quantity)
        self.next_order_id += 1
        trades = self.book.add(order)
        for trade in trades:
            self.accounts.apply(trade)
            self.last_price = trade.price
            self._charge_fees(trade, order.order_id)
        self._liquidate_all()
        return order.order_id, trades

    def cancel(self, agent_id: str, order_id: int) -> bool:
        """Cancel one of the agent's own resting orders. False if not found or not theirs."""
        order = self.book.orders.get(order_id)
        if order is None:
            return False
        if order.agent_id != agent_id:
            return False
        return self.book.cancel(order_id)

    def _resting_buy_cost(self, agent_id: str) -> int:
        """Cash promised by the agent's resting buys: price * quantity plus its fee at
        the larger of the two rates, summed."""
        total = 0
        for order in self.book.orders.values():
            if order.agent_id == agent_id and order.side == Side.BUY:
                cost = order.price * order.quantity
                total += cost + fee(cost, max(self.taker_fee_bps, self.maker_fee_bps))
        return total

    def _resting_sell_units(self, agent_id: str) -> int:
        """Units promised by the agent's resting sells."""
        total = 0
        for order in self.book.orders.values():
            if order.agent_id == agent_id and order.side == Side.SELL:
                total += order.quantity
        return total

    def _check_buy(self, account: Account, cost: int) -> None:
        """Raise ValueError if cash minus resting buys does not cover cost."""
        available = account.cash - self._resting_buy_cost(account.agent_id)
        if available < cost:
            raise ValueError(
                f"{account.agent_id!r} has {available} cash available, "
                f"the order needs {cost}"
            )

    def _check_sell(self, account: Account, price: int, quantity: int) -> None:
        """Raise ValueError if the sell would leave a short the equity cannot cover.

        Position after = position - resting sells - quantity. If that is not below zero,
        nothing to check. Otherwise, with p = the higher of price and the best bid:
        equity = cash + position * p, short value = -(position after) * p, and
        equity must be at least initial_margin percent of the short value.
        """
        after = account.position - self._resting_sell_units(account.agent_id) - quantity
        if after >= 0:
            return 
        p = self.book.best_bid()
        if p is None: 
            p = price
        else: 
            p = max(price, p)
        equity = account.cash + account.position * p
        short_value = -after * p
        if equity * 100 < self.initial_margin * short_value:
            raise ValueError(
                f"{account.agent_id!r} has equity {equity}, a short worth {short_value} "
                f"needs {self.initial_margin}% of it"
            )

    def _below_maintenance(self, account: Account) -> bool:
        """True if the account is short and its equity, at the last price, is below
        maintenance_margin percent of the short position's value."""
        if account.position >= 0 or self.last_price is None:
            return False
        p = self.last_price
        equity = account.cash + account.position * p
        short_value = -account.position * p
        return equity * 100 < self.maintenance_margin * short_value

    def _liquidate(self, agent_id: str) -> list[Trade]:
        """Cancel the agent's resting orders, then buy back its short at market.

        The buy skips the cash check. Returns the trades (empty if the book had no asks).
        """
        ids = []
        for order in self.book.orders.values():
            if order.agent_id == agent_id:
                ids.append(order.order_id)
        for order_id in ids:
            self.book.cancel(order_id)
        account = self.accounts.get(agent_id)
        quantity = -account.position
        order = Order(self.next_order_id, agent_id, Side.BUY, None, quantity)
        self.next_order_id += 1
        trades = self.book.add(order)
        for trade in trades: 
            self.accounts.apply(trade) 
            self.last_price = trade.price
            self._charge_fees(trade, order.order_id)
            self.liquidations.append(trade)
        return trades

    def _liquidate_all(self) -> None:
        """Liquidate every account below maintenance, again and again while a
        liquidation made trades, since each one can move the price."""
        while True:
            restart = False
            for account in self.accounts.by_agent.values():
                if self._below_maintenance(account):
                    trades = self._liquidate(account.agent_id)
                    if trades:
                        restart = True
                        break
            if not restart:
                return

    def _charge_fees(self, trade: Trade, taker_order_id: int) -> None:
        """Take the taker fee and the maker fee of one trade from the two accounts,
        and add both to self.fees. The taker is the side whose order id is taker_order_id."""
        value = trade.price * trade.quantity
        if trade.buy_order_id == taker_order_id:
            taker_id = trade.buyer_id
            maker_id = trade.seller_id
        else:
            taker_id = trade.seller_id
            maker_id = trade.buyer_id
        taker_fee = fee(value, self.taker_fee_bps)
        maker_fee = fee(value, self.maker_fee_bps)
        taker = self.accounts.get(taker_id)
        taker.cash -= taker_fee
        maker = self.accounts.get(maker_id)
        maker.cash -= maker_fee
        self.fees += taker_fee + maker_fee
