"""
4H EMA Trend-Following Strategy.

Entry conditions (all must be true):
  1. EMA(fast) > EMA(slow) — uptrend
  2. Both EMAs are rising (current > previous)
  3. RSI between rsi_low and rsi_high
  4. Close breaks above Bollinger upper after >=3 candles of consolidation below it
  5. Volume > volume_mult × 20-period average

Exit conditions (any):
  - Stop loss hit (ATR-based)
  - Take profit hit (partial at 1.5×ATR, full at 2.5×ATR)
  - Trailing stop at breakeven after 1.5×ATR profit
  - EMA(fast) crosses below EMA(slow)
  - Time-based: 10 candles without progress
"""

import numpy as np
import pandas as pd
import structlog

from strategy.base import BaseStrategy, Signal, SignalType
from strategy.indicators import ema, rsi, bollinger_bands, atr, volume_sma
from config.settings import StrategyConfig

log = structlog.get_logger(__name__)


class EMABreakoutStrategy(BaseStrategy):
    def __init__(self, cfg: StrategyConfig):
        self._cfg = cfg

    def generate_signal(self, df: pd.DataFrame) -> Signal:
        _none = Signal(SignalType.NONE, None, None, None, None)

        cfg = self._cfg
        min_len = max(cfg.ema_slow, cfg.bb_period, cfg.atr_period, cfg.rsi_period) + 5
        if len(df) < min_len:
            return _none

        closes = df["close"].to_numpy(dtype=np.float64)
        highs = df["high"].to_numpy(dtype=np.float64)
        lows = df["low"].to_numpy(dtype=np.float64)
        vols = df["volume"].to_numpy(dtype=np.float64)

        ema_f = ema(closes, cfg.ema_fast)
        ema_s = ema(closes, cfg.ema_slow)
        rsi_v = rsi(closes, cfg.rsi_period)
        _, bb_upper, _ = bollinger_bands(closes, cfg.bb_period, cfg.bb_std)
        atr_v = atr(highs, lows, closes, cfg.atr_period)
        vol_sma = volume_sma(vols, 20)

        i = len(closes) - 1  # latest candle index

        # Check for NaN in required indicators
        if any(np.isnan(x) for x in [ema_f[i], ema_s[i], rsi_v[i], atr_v[i], bb_upper[i], vol_sma[i]]):
            return _none

        current_atr = atr_v[i]
        current_close = closes[i]

        # --- Trend filter ---
        if not (ema_f[i] > ema_s[i] and ema_f[i] > ema_f[i - 1] and ema_s[i] > ema_s[i - 1]):
            return _none

        # --- RSI momentum ---
        if not (cfg.rsi_low <= rsi_v[i] <= cfg.rsi_high):
            return _none

        # --- Bollinger breakout: current close above upper, last 3 were below ---
        if current_close <= bb_upper[i]:
            return _none
        lookback = min(4, i)
        prev_closes = closes[i - lookback: i]
        prev_bb = bb_upper[i - lookback: i]
        if not np.all(prev_closes < prev_bb):
            return _none  # no consolidation before breakout

        # --- Volume confirmation ---
        if vols[i] < cfg.volume_mult * vol_sma[i]:
            return _none

        stop = current_close - cfg.atr_stop_mult * current_atr
        target = current_close + cfg.atr_target_mult * current_atr

        log.info(
            "signal_generated",
            signal="LONG",
            close=current_close,
            stop=round(stop, 5),
            target=round(target, 5),
            atr=round(current_atr, 5),
            rsi=round(rsi_v[i], 2),
        )
        return Signal(
            signal=SignalType.LONG,
            entry_price=current_close,
            stop_loss=round(stop, 6),
            take_profit=round(target, 6),
            atr=round(current_atr, 6),
            reason="ema_bb_breakout",
        )

    def check_exit_conditions(
        self,
        df: pd.DataFrame,
        entry_price: float,
        stop_loss: float,
        candles_held: int,
        cfg: StrategyConfig,
    ) -> Signal:
        """Check whether an open long position should be closed."""
        closes = df["close"].to_numpy(dtype=np.float64)
        ema_f = ema(closes, cfg.ema_fast)
        ema_s = ema(closes, cfg.ema_slow)
        i = len(closes) - 1
        current_close = closes[i]

        # EMA crossover reversal
        if ema_f[i] < ema_s[i]:
            return Signal(SignalType.EXIT_LONG, current_close, None, None, None, "ema_reversal")

        # Stop loss
        if current_close <= stop_loss:
            return Signal(SignalType.EXIT_LONG, current_close, None, None, None, "stop_loss")

        # Time-based exit (stale position)
        if candles_held >= 10:
            return Signal(SignalType.EXIT_LONG, current_close, None, None, None, "time_exit")

        return Signal(SignalType.NONE, None, None, None, None)
