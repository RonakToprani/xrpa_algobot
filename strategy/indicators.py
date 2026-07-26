"""
Pure numpy/pandas technical indicators. No external TA library dependency.
All functions accept numpy arrays and return numpy arrays for speed.
"""

import numpy as np


def ema(values: np.ndarray, period: int) -> np.ndarray:
    result = np.full_like(values, np.nan, dtype=np.float64)
    if len(values) < period:
        return result
    k = 2.0 / (period + 1)
    result[period - 1] = np.mean(values[:period])
    for i in range(period, len(values)):
        result[i] = values[i] * k + result[i - 1] * (1 - k)
    return result


def rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    delta = np.diff(closes)
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)
    result = np.full(len(closes), np.nan)
    if len(delta) < period:
        return result
    avg_gain = np.mean(gain[:period])
    avg_loss = np.mean(loss[:period])
    for i in range(period, len(delta)):
        avg_gain = (avg_gain * (period - 1) + gain[i]) / period
        avg_loss = (avg_loss * (period - 1) + loss[i]) / period
        rs = avg_gain / avg_loss if avg_loss != 0 else np.inf
        result[i + 1] = 100 - (100 / (1 + rs))
    return result


def bollinger_bands(closes: np.ndarray, period: int = 20, std_mult: float = 2.0):
    """Returns (middle, upper, lower) arrays."""
    n = len(closes)
    middle = np.full(n, np.nan)
    upper = np.full(n, np.nan)
    lower = np.full(n, np.nan)
    for i in range(period - 1, n):
        window = closes[i - period + 1: i + 1]
        m = np.mean(window)
        s = np.std(window, ddof=0)
        middle[i] = m
        upper[i] = m + std_mult * s
        lower[i] = m - std_mult * s
    return middle, upper, lower


def atr(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(closes)
    tr = np.full(n, np.nan)
    for i in range(1, n):
        tr[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
    result = np.full(n, np.nan)
    if n <= period:
        return result
    result[period] = np.mean(tr[1: period + 1])
    for i in range(period + 1, n):
        result[i] = (result[i - 1] * (period - 1) + tr[i]) / period
    return result


def volume_sma(volumes: np.ndarray, period: int = 20) -> np.ndarray:
    result = np.full(len(volumes), np.nan)
    for i in range(period - 1, len(volumes)):
        result[i] = np.mean(volumes[i - period + 1: i + 1])
    return result


def bb_width(upper: np.ndarray, lower: np.ndarray, middle: np.ndarray) -> np.ndarray:
    """Normalised BB width: (upper - lower) / middle."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(middle != 0, (upper - lower) / middle, np.nan)
