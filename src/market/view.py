"""Build what an agent sees from the state of the exchange."""
from src.agents.base import MarketView
from src.exchange.exchange import Exchange


def make_view(exchange: Exchange, agent_id: str, time_ms: int, initial_price: int) -> MarketView:
    """The view of one agent at time_ms.

    last_price is the exchange's last trade price, or initial_price if nothing has traded.
    open_orders holds only this agent's resting orders, oldest first.
    """
    best_bid = exchange.book.best_bid()
    best_ask = exchange.book.best_ask()
    last_price = exchange.last_price
    if last_price is None:
        last_price = initial_price
    account = exchange.accounts.get(agent_id)
    cash = account.cash
    position = account.position
    open_orders = tuple(sorted(exchange.book.orders_of(agent_id)))
    return MarketView(time_ms, best_bid, best_ask, last_price, cash, position, open_orders)