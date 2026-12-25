"""An experiment: one TOML file in experiments/, read and checked here.

Every strategy is run at every delay in four conditions, on the same seeds:

A  the trader alone, with no delay
B  the trader alone, with the delay
C  the trader and its rivals, all with the delay
D  the trader with the delay, its rivals with none

The rivals use the same strategy as the trader. B less A is the effect of being
slow, C less B of having rivals, and D less C of the rivals being faster. With delay 0 only A and C exist: B is A, and D is C.
"""
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

from src.agents.market_maker import MarketMakerAgent
from src.agents.mean_reversion import MeanReversionAgent
from src.agents.momentum import MomentumAgent
from src.market.scenario import MAKER, MOMENTUM, REVERSION

# kind -> (class, settings it has unless the experiment says otherwise)
KINDS = {
    "maker": (MarketMakerAgent, MAKER),
    "momentum": (MomentumAgent, MOMENTUM),
    "reversion": (MeanReversionAgent, REVERSION),
}


@dataclass(frozen=True)
class Point:
    """One combination to run on every seed."""

    strategy: str
    condition: str
    delay_ms: int


@dataclass(frozen=True)
class Experiment:
    """name: the name of the file, and of the folder of the results.
    question: what it should answer, in one sentence.
    market: the market it was written for (scenario.MARKET).
    hours: length of each run, after warmup_minutes with only the crowd.
    seeds: the first and the last seed.
    delays_ms: total delays. Half is to see the market, half to send orders.
    rivals: how many, in conditions C and D.
    strategies: name -> {"kind": one of KINDS, and any settings of that agent}.
    """

    name: str
    question: str
    market: str
    hours: float
    warmup_minutes: float
    seeds: tuple[int, int]
    delays_ms: tuple[int, ...]
    rivals: int
    strategies: dict

    def __post_init__(self):
        if self.hours <= 0 or self.warmup_minutes < 0:
            raise ValueError("hours must be positive and warmup_minutes not negative")
        if len(self.seeds) != 2 or self.seeds[0] > self.seeds[1]:
            raise ValueError("seeds must be the first and the last")
        if self.rivals < 1:
            raise ValueError("rivals must be 1 or more")
        if not self.strategies:
            raise ValueError("no strategies")
        if not self.delays_ms or len(set(self.delays_ms)) != len(self.delays_ms):
            raise ValueError("delays_ms must have one or more delays, each one once")
        for delay in self.delays_ms:
            if delay < 0 or delay % 200:
                raise ValueError(f"delay {delay}: the market moves every 100 ms and half goes each way, so use multiples of 200")
        for name in self.strategies:
            self.make_agent(name, "check")

    def make_agent(self, strategy, agent_id):
        """A new agent of this strategy."""
        settings = dict(self.strategies[strategy])
        kind = settings.pop("kind", None)
        if kind not in KINDS:
            raise ValueError(f"strategy {strategy}: kind must be one of {', '.join(KINDS)}")
        cls, base = KINDS[kind]
        try:
            return cls(agent_id, **{**base, **settings})
        except TypeError as error:
            raise ValueError(f"strategy {strategy}: {error}") from None

    def points(self):
        """Every combination, in the order they run."""
        out = []
        for strategy in self.strategies:
            out.append(Point(strategy, "A", 0))
            for delay in sorted(self.delays_ms):
                conditions = "BCD" if delay else "C"
                out.extend(Point(strategy, c, delay) for c in conditions)
        return out

    def all_seeds(self):
        return range(self.seeds[0], self.seeds[1] + 1)

    def as_dict(self):
        """For the result file: only what JSON has."""
        out = asdict(self)
        out["seeds"] = list(self.seeds)
        out["delays_ms"] = list(self.delays_ms)
        return out


def load(path):
    """The experiment in a TOML file."""
    path = Path(path)
    with path.open("rb") as f:
        data = tomllib.load(f)
    try:
        data["seeds"] = tuple(data["seeds"])
        data["delays_ms"] = tuple(data["delays_ms"])
        return Experiment(name=path.stem, **data)
    except KeyError as error:
        raise ValueError(f"{path}: {error} is missing") from None
    except TypeError as error:
        raise ValueError(f"{path}: {error}") from None
