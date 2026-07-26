"""
Abstract strategy interface. All concrete strategies must implement generate_signal().
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional
import pandas as pd


class SignalType(Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    EXIT_LONG = "EXIT_LONG"
    EXIT_SHORT = "EXIT_SHORT"
    NONE = "NONE"


@dataclass
class Signal:
    signal: SignalType
    entry_price: Optional[float]
    stop_loss: Optional[float]
    take_profit: Optional[float]
    atr: Optional[float]
    reason: str = ""


class BaseStrategy(ABC):
    @abstractmethod
    def generate_signal(self, df: pd.DataFrame) -> Signal:
        """
        Given a DataFrame of OHLCV with DatetimeIndex,
        return a Signal for the latest candle.
        """
        ...
