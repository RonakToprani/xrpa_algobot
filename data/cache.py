"""
Thread-safe ring buffer for OHLCV candles.
Holds up to `maxlen` candles per symbol; oldest dropped on overflow.
RAM: ~5 MB for 500 candles × 6 fields × 8 bytes.
"""

import threading
from collections import deque
from typing import Optional
import numpy as np
import pandas as pd


class OHLCVBuffer:
    def __init__(self, maxlen: int = 500):
        self._maxlen = maxlen
        self._lock = threading.Lock()
        self._buf: deque = deque(maxlen=maxlen)

    def push(self, candle: dict) -> None:
        """Append one OHLCV row. Keys: timestamp, open, high, low, close, volume."""
        with self._lock:
            self._buf.append(candle)

    def push_many(self, candles: list[dict]) -> None:
        with self._lock:
            self._buf.extend(candles)

    def to_dataframe(self) -> pd.DataFrame:
        with self._lock:
            if not self._buf:
                return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
            df = pd.DataFrame(list(self._buf))
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df = df.set_index("timestamp").sort_index()
        df = df[~df.index.duplicated(keep="last")]
        return df.astype(float)

    def to_numpy(self) -> np.ndarray:
        """Returns shape (N, 5): open, high, low, close, volume."""
        df = self.to_dataframe()
        return df[["open", "high", "low", "close", "volume"]].to_numpy(dtype=np.float64)

    @property
    def length(self) -> int:
        with self._lock:
            return len(self._buf)

    @property
    def latest_close(self) -> Optional[float]:
        with self._lock:
            if not self._buf:
                return None
            return float(self._buf[-1]["close"])

    def last_timestamp(self) -> Optional[int]:
        with self._lock:
            if not self._buf:
                return None
            return int(self._buf[-1]["timestamp"])
