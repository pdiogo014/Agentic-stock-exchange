"""Agent accounts: cash and position, changed by trades."""
from dataclasses import dataclass

from src.exchange.trade import Trade


@dataclass
class Account: 
    """Cash and position of one agent.

    cash: money, in ticks (price in ticks times units). Can go negative.
    position: units of the asset held. Negative means sold more than held (short).
    """

    agent_id: str 
    cash: int 
    position: int = 0


class Accounts: 
    """Every agent's account, by agent_id."""

    def __init__(self) -> None: 
        """Start with no accounts."""
        self.by_agent = {}

    def open(self, agent_id: str, cash: int) -> Account:
        """Create an account with this cash and no position, and return it.

        Raise ValueError if the agent already has an account.
        """
        if agent_id in self.by_agent:
            raise ValueError(f"agent {agent_id!r} already has an account")
        account = Account(agent_id=agent_id, cash=cash)
        self.by_agent[agent_id] = account 
        return account

    def get(self, agent_id: str) -> Account:
        """The agent's account. Raise KeyError if there is none."""
        return self.by_agent[agent_id]

    def apply(self, trade: Trade) -> None:
        """Move cash and units between the buyer and the seller of a trade.

        The buyer pays price * quantity and gets quantity units. The seller gets the cash
        and gives the units. Raise KeyError, and change nothing, if either agent has no
        account.
        """
        buyer = self.get(trade.buyer_id)
        seller = self.get(trade.seller_id)
        amount = trade.price * trade.quantity
        buyer.cash -= amount
        buyer.position += trade.quantity
        seller.cash += amount
        seller.position -= trade.quantity
