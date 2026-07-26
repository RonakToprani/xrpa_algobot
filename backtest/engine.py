"""
Backtesting engine wrapping vectorbt.
Downloads OHLCV from ccxt REST, runs the EMA strategy signals over full history,
and produces a QuantStats tearsheet.
"""

import os
import numpy as np
import pandas as pd
import ccxt
import structlog

log = structlog.get_logger(__name__)

TAKER_FEE = 0.0026
SLIPPAGE = 0.0005


def fetch_ohlcv_history(
    exchange_name: str,
    symbol: str,
    timeframe: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    """Fetch full history via ccxt REST pagination."""
    exchange = getattr(ccxt, exchange_name)({"enableRateLimit": True})
    since = int(pd.Timestamp(start_date, tz="UTC").timestamp() * 1000)
    end_ms = int(pd.Timestamp(end_date, tz="UTC").timestamp() * 1000)
    all_rows = []

    tf_map = {"1m": 60000, "5m": 300000, "15m": 900000, "1h": 3600000,
              "4h": 14400000, "1d": 86400000}
    tf_ms = tf_map.get(timeframe, 14400000)

    while since < end_ms:
        rows = exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=500)
        if not rows:
            break
        all_rows.extend(rows)
        since = rows[-1][0] + tf_ms
        if len(rows) < 500:
            break

    exchange.close()
    df = pd.DataFrame(all_rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df.set_index("timestamp").drop_duplicates().sort_index()
    df = df[(df.index >= pd.Timestamp(start_date, tz="UTC")) &
            (df.index <= pd.Timestamp(end_date, tz="UTC"))]
    log.info("history_fetched", rows=len(df), symbol=symbol, timeframe=timeframe)
    return df.astype(float)


def compute_signals(df: pd.DataFrame, cfg) -> pd.DataFrame:
    """Compute entry/exit signals on the full DataFrame (vectorised)."""
    from strategy.indicators import ema, rsi, bollinger_bands, atr, volume_sma

    closes = df["close"].to_numpy()
    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    vols = df["volume"].to_numpy()

    ema_f = ema(closes, cfg.ema_fast)
    ema_s = ema(closes, cfg.ema_slow)
    rsi_v = rsi(closes, cfg.rsi_period)
    _, bb_upper, _ = bollinger_bands(closes, cfg.bb_period, cfg.bb_std)
    atr_v = atr(highs, lows, closes, cfg.atr_period)
    vol_sma = volume_sma(vols, 20)

    n = len(closes)
    entries = np.zeros(n, dtype=bool)
    stop_losses = np.full(n, np.nan)
    take_profits = np.full(n, np.nan)

    for i in range(max(cfg.ema_slow + 5, 25), n):
        if any(np.isnan(x) for x in [ema_f[i], ema_s[i], rsi_v[i], atr_v[i], bb_upper[i], vol_sma[i]]):
            continue
        if not (ema_f[i] > ema_s[i] and ema_f[i] > ema_f[i - 1]):
            continue
        if not (cfg.rsi_low <= rsi_v[i] <= cfg.rsi_high):
            continue
        if closes[i] <= bb_upper[i]:
            continue
        lookback = min(4, i)
        if not np.all(closes[i - lookback: i] < bb_upper[i - lookback: i]):
            continue
        if vols[i] < cfg.volume_mult * vol_sma[i]:
            continue
        entries[i] = True
        stop_losses[i] = closes[i] - cfg.atr_stop_mult * atr_v[i]
        take_profits[i] = closes[i] + cfg.atr_target_mult * atr_v[i]

    df = df.copy()
    df["entry"] = entries
    df["stop_loss"] = stop_losses
    df["take_profit"] = take_profits
    df["atr"] = atr_v
    return df


def run_backtest(df: pd.DataFrame, cfg, initial_cash: float = 10_000.0) -> dict:
    """
    Simple event-driven backtest (does not require vectorbt install).
    Returns performance statistics dict.
    """
    cash = initial_cash
    equity_curve = []
    trades = []
    in_trade = False
    entry_price = 0.0
    stop = 0.0
    target = 0.0
    candles_held = 0
    breakeven_moved = False

    for i, row in df.iterrows():
        if in_trade:
            candles_held += 1
            close = row["close"]

            # Move to breakeven
            if not breakeven_moved and close >= entry_price + 1.5 * row.get("atr", 0):
                stop = entry_price
                breakeven_moved = True

            exit_reason = None
            exit_price = close
            if close <= stop:
                exit_reason = "stop"
                exit_price = stop
            elif close >= target:
                exit_reason = "target"
                exit_price = target
            elif candles_held >= 10:
                exit_reason = "time"

            if exit_reason:
                gross = (exit_price - entry_price) * qty
                fees = (entry_price + exit_price) * qty * (TAKER_FEE + SLIPPAGE)
                pnl = gross - fees
                cash += entry_price * qty + pnl
                trades.append({"pnl": pnl, "reason": exit_reason, "held": candles_held})
                in_trade = False

        elif not in_trade and row["entry"]:
            entry_price = row["close"] * (1 + SLIPPAGE)
            stop = row["stop_loss"]
            target = row["take_profit"]
            risk = entry_price - stop
            if risk <= 0:
                equity_curve.append(cash)
                continue
            risk_amount = cash * 0.01  # 1% risk per trade
            qty = risk_amount / risk
            cost = entry_price * qty
            if cost > cash:
                qty = cash * 0.9 / entry_price
                cost = entry_price * qty
            cash -= cost
            candles_held = 0
            breakeven_moved = False
            in_trade = True

        equity_curve.append(cash if not in_trade else cash + entry_price * qty)

    equity_arr = np.array(equity_curve)
    returns = np.diff(equity_arr) / equity_arr[:-1]
    pnls = [t["pnl"] for t in trades]

    sharpe = (np.mean(returns) / np.std(returns) * np.sqrt(6 * 365)) if np.std(returns) > 0 else 0
    max_dd = _max_drawdown(equity_arr)
    win_rate = sum(1 for p in pnls if p > 0) / len(pnls) if pnls else 0

    stats = {
        "total_trades": len(trades),
        "win_rate": round(win_rate, 3),
        "total_return_pct": round((equity_arr[-1] - initial_cash) / initial_cash * 100, 2),
        "sharpe_ratio": round(sharpe, 3),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "final_equity": round(equity_arr[-1], 2),
    }
    log.info("backtest_complete", **stats)
    return stats


def _max_drawdown(equity: np.ndarray) -> float:
    peak = np.maximum.accumulate(equity)
    drawdown = (equity - peak) / peak
    return float(np.min(drawdown))
