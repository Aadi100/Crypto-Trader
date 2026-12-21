from .base import Signal, Strategy
from .trend import TrendFollowing
from .meanrev import MeanReversion
from .momentum import Momentum

REGISTRY = {"trend": TrendFollowing, "meanrev": MeanReversion, "momentum": Momentum}


def build_strategies(config):
    """Create every strategy listed under config['strategies']."""
    return {name: REGISTRY[name](params) for name, params in config["strategies"].items()
            if name in REGISTRY and params.get("enabled", True)}
