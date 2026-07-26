"""Shared pytest fixtures."""

import numpy as np
import pandas as pd
import pytest

from config.settings import StrategyConfig, RiskConfig


@pytest.fixture
def strategy_cfg() -> StrategyConfig:
    return StrategyConfig(
        symbol="XRP/USDT",
        timeframe="4h",
        ema_fast=20,
        ema_slow=50,
        rsi_period=14,
        rsi_low=40.0,
        rsi_high=68.0,
        bb_period=20,
        bb_std=2.0,
        atr_period=14,
        atr_stop_mult=1.5,
        atr_target_mult=2.5,
        volume_mult=1.2,
    )


@pytest.fixture
def risk_cfg() -> RiskConfig:
    return RiskConfig(
        risk_per_trade=0.01,
        max_positions=2,
        daily_loss_limit=0.03,
        max_drawdown_limit=0.10,
        session_loss_limit=0.05,
        max_spread_pct=0.003,
    )


@pytest.fixture
def sample_ohlcv() -> pd.DataFrame:
    """200 candles of synthetic trending OHLCV data."""
    np.random.seed(42)
    n = 200
    closes = 2.0 + np.cumsum(np.random.randn(n) * 0.02)
    closes = np.clip(closes, 0.1, None)
    highs = closes + np.abs(np.random.randn(n) * 0.01)
    lows = closes - np.abs(np.random.randn(n) * 0.01)
    opens = np.roll(closes, 1)
    volumes = np.random.uniform(1e6, 5e6, n)
    idx = pd.date_range("2024-01-01", periods=n, freq="4h", tz="UTC")
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes},
        index=idx,
    )
