from dataclasses import dataclass
from typing import Optional

import pandas as pd


@dataclass
class Signal:
    action: str                 # "buy", "sell" or "hold"
    reason: str
    stop: Optional[float] = None
    trailing: bool = False


class Strategy:
    """A strategy adds its indicator columns once, then answers per row."""
    name = "base"

    def __init__(self, params: dict):
        self.p = dict(params)

    def prepare(self, df: pd.DataFrame) -> pd.DataFrame:
        raise NotImplementedError

    def entry(self, row) -> Signal:
        raise NotImplementedError

    def exit(self, row, position) -> Signal:
        raise NotImplementedError

    def col(self, key):
        return f"{self.name}_{key}"
