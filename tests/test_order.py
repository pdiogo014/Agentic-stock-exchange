"""Tests for Order: a valid order is kept as given, a bad one is rejected."""
import pytest

from src.exchange.order import Order, Side


def test_valid_order_keeps_its_fields():
    order = Order(1, "alice", Side.BUY, 2000, 10)
    assert order.order_id == 1
    assert order.agent_id == "alice"
    assert order.side == Side.BUY
    assert order.price == 2000
    assert order.quantity == 10


@pytest.mark.parametrize("price", [0, -1])
def test_price_not_above_zero_is_rejected(price):
    with pytest.raises(ValueError, match="price"):
        Order(1, "alice", Side.BUY, price, 10)


@pytest.mark.parametrize("quantity", [0, -3])
def test_quantity_not_above_zero_is_rejected(quantity):
    with pytest.raises(ValueError, match="quantity"):
        Order(1, "alice", Side.SELL, 2000, quantity)
