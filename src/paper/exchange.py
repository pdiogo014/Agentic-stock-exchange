"""Paper trading: our agents trade against the real book, and nothing reaches the real
exchange.

The real side comes from the feed: the best levels of the book (on_book) and every
real trade (on_trade). Our orders never change the real book or the real price.

Fill rules:
- An order that crosses (a market order, or a limit order at or past the best price on
  the other side) takes the real levels, best first, at each level's price, up to the
  quantity shown there. A market order drops what the levels cannot fill.
- What is left of a limit order rests in our own book. It fills only when a real trade
  prints at a price strictly better for us than our limit (below a resting buy, above a
  resting sell). Then every real order queued at our price has been filled, so ours
  would have been too. It fills at our limit price, up to the real trade's quantity,
  shared between our orders best price first, then oldest first.
- Our agents never trade with each other.

The accounts, the checks before an order, the margins and the forced buy in are those
of Exchange. The real market is one more account, MARKET, on the other side of every
fill. It pays no fees and is never liquidated.
"""
from src.exchange.exchange import Exchange
from src.exchange.order import Order, Side
from src.exchange.trade import Trade

MARKET = "market"  # the account on the other side of every fill
REAL_ORDER_ID = 0  # order id given to the real side of a fill


class PaperBook:
    """The real book (read only) and our resting orders.

    It answers the same calls as OrderBook, so Exchange and make_view work with it.
    real: the last BookTop from the feed, or None before the first one.
    orders: our resting orders, by order id, oldest first.
    """

    def __init__(self) -> None:
        self.real = None
        self.orders = {}

    def orders_of(self, agent_id: str) -> dict[int, Order]:
        """The agent's resting orders by id, oldest first."""
        return {order_id: order for order_id, order in self.orders.items() if order.agent_id == agent_id}

    def best_bid(self) -> int | None:
        """The real best bid, or None before the first book or if it has no bids."""
        if self.real is None:
            return None
        return self.real.best_bid()

    def best_ask(self) -> int | None:
        """The real best ask, or None before the first book or if it has no asks."""
        if self.real is None:
            return None
        return self.real.best_ask()

    def _levels_against(self, side: Side) -> list:
        """The real levels an order of this side would take, best first."""
        if self.real is None:
            return []
        if side == Side.BUY:
            return self.real.asks
        return self.real.bids

    @staticmethod
    def _crosses(order: Order, level_price: int) -> bool:
        """True if the order would trade at this real level's price."""
        if order.price is None:
            return True
        if order.side == Side.BUY:
            return level_price <= order.price
        return level_price >= order.price

    def cost_to_fill(self, side: Side, quantity: int) -> tuple[int, int]:
        """What a market order of this side and quantity would get from the real
        levels now: (units, cost). Changes nothing."""
        units = 0
        cost = 0
        for price, size in self._levels_against(side):
            take = min(quantity - units, size)
            units += take
            cost += take * price
            if units == quantity:
                break
        return units, cost

    def add(self, order: Order) -> list[Trade]:
        """Take the real levels the order crosses, then rest what is left of a limit
        order. Returns the trades. The real levels are not changed: the next book from
        the feed will say what really happened to them."""
        trades = []
        for price, size in self._levels_against(order.side):
            if order.quantity == 0 or not self._crosses(order, price):
                break
            take = min(order.quantity, size)
            trades.append(_fill(order, price, take, REAL_ORDER_ID))
            order.quantity -= take
        if order.quantity > 0 and order.price is not None:
            self.orders[order.order_id] = order
        return trades

    def cancel(self, order_id: int) -> bool:
        """Remove one of our resting orders. False if it is not resting."""
        return self.orders.pop(order_id, None) is not None

    def fill_on(self, price: int, quantity: int) -> list[Trade]:
        """Fill our resting orders that a real trade at this price and quantity beats.

        Buys above the price and sells below it, best price first, then oldest first,
        until the trade's quantity is used up. Filled orders leave the book."""
        beaten = [o for o in self.orders.values()
                  if (o.side == Side.BUY and o.price > price) or (o.side == Side.SELL and o.price < price)]
        beaten.sort(key=lambda o: (-o.price if o.side == Side.BUY else o.price, o.order_id))
        trades = []
        left = quantity
        for order in beaten:
            if left == 0:
                break
            take = min(order.quantity, left)
            trades.append(_fill(order, order.price, take, REAL_ORDER_ID))
            order.quantity -= take
            left -= take
            if order.quantity == 0:
                del self.orders[order.order_id]
        return trades


def _fill(order: Order, price: int, quantity: int, real_id: int) -> Trade:
    """A trade between our order and the real market."""
    if order.side == Side.BUY:
        return Trade(order.order_id, real_id, order.agent_id, MARKET, price, quantity)
    return Trade(real_id, order.order_id, MARKET, order.agent_id, price, quantity)


class PaperExchange(Exchange):
    """Exchange with a PaperBook: our accounts and orders, the real book and trades.

    Fees default to Binance's base rate for spot, 0.1 percent (10 basis points) for
    the taker and for the maker. Only our agents pay them.
    """

    def __init__(self, initial_margin: int = 50, maintenance_margin: int = 25,
                 taker_fee_bps: int = 10, maker_fee_bps: int = 10) -> None:
        super().__init__(initial_margin, maintenance_margin, taker_fee_bps, maker_fee_bps)
        self.book = PaperBook()
        self.open_account(MARKET, 0)

    def on_book(self, book) -> None:
        """A new real book (a BookTop) from the feed."""
        self.book.real = book

    def on_trade(self, price: int, quantity: int) -> list[Trade]:
        """A real trade from the feed: it sets the last price, fills the resting
        orders it beats, then runs the forced buy ins. Returns our fills."""
        self.last_price = price
        trades = self.book.fill_on(price, quantity)
        for trade in trades:
            self.accounts.apply(trade)
            self._charge_fees(trade, REAL_ORDER_ID)
        self._liquidate_all()
        return trades

    def _charge_fees(self, trade: Trade, taker_order_id: int) -> None:
        """Take our agent's fee for one fill: the taker fee if its order crossed, the
        maker fee if it was resting. The real market pays nothing."""
        if trade.buyer_id == MARKET:
            agent_id, order_id = trade.seller_id, trade.sell_order_id
        else:
            agent_id, order_id = trade.buyer_id, trade.buy_order_id
        bps = self.taker_fee_bps if order_id == taker_order_id else self.maker_fee_bps
        amount = trade.price * trade.quantity * bps // 10000
        self.accounts.get(agent_id).cash -= amount
        self.fees += amount

    def _below_maintenance(self, account) -> bool:
        """As in Exchange, but the real market is never liquidated."""
        if account.agent_id == MARKET:
            return False
        return super()._below_maintenance(account)
