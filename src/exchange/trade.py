"""Trades made by the matching engine."""
from dataclasses import dataclass


@dataclass
class Trade: 
    """One trade between a resting order and an incoming order.

    price is the price of the resting order, in ticks.
    """
    buy_order_id: int
    sell_order_id: int 
    buyer_id: str
    seller_id: str 
    price: int 
    quantity: int

    