"""Unit tests for strategy components."""

import numpy as np
import pytest
from strategy.indicators import ema, rsi, bollinger_bands, atr, volume_sma
from strategy.trend_ema import EMABreakoutStrategy
from strategy.base import SignalType


def test_ema_length():
    closes = np.linspace(1, 2, 100)
    result = ema(closes, 20)
    assert len(result) == 100
    assert np.isnan(result[0])
    assert not np.isnan(result[99])


def test_ema_trending():
    closes = np.linspace(1.0, 2.0, 100)
    fast = ema(closes, 10)
    slow = ema(closes, 20)
    assert fast[-1] > slow[-1], "Fast EMA should be above slow in uptrend"


def test_rsi_bounds():
    closes = np.random.rand(200) * 2 + 1
    r = rsi(closes, 14)
    valid = r[~np.isnan(r)]
    assert np.all(valid >= 0) and np.all(valid <= 100)


def test_bollinger_width():
    closes = np.random.rand(100) * 2 + 1
    mid, upper, lower = bollinger_bands(closes, 20, 2.0)
    valid = ~np.isnan(mid)
    assert np.all(upper[valid] >= mid[valid])
    assert np.all(lower[valid] <= mid[valid])


def test_atr_positive():
    n = 100
    closes = np.linspace(1, 2, n)
    highs = closes + 0.05
    lows = closes - 0.05
    result = atr(highs, lows, closes, 14)
    valid = result[~np.isnan(result)]
    assert np.all(valid > 0)


def test_strategy_no_signal_on_short_data(strategy_cfg, sample_ohlcv):
    strat = EMABreakoutStrategy(strategy_cfg)
    short_df = sample_ohlcv.iloc[:10]
    sig = strat.generate_signal(short_df)
    assert sig.signal == SignalType.NONE


def test_strategy_returns_signal_type(strategy_cfg, sample_ohlcv):
    strat = EMABreakoutStrategy(strategy_cfg)
    sig = strat.generate_signal(sample_ohlcv)
    assert sig.signal in SignalType


def test_strategy_stop_below_entry(strategy_cfg, sample_ohlcv):
    strat = EMABreakoutStrategy(strategy_cfg)
    sig = strat.generate_signal(sample_ohlcv)
    if sig.signal == SignalType.LONG:
        assert sig.stop_loss < sig.entry_price
        assert sig.take_profit > sig.entry_price
