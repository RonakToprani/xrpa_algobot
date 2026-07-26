"""
Walk-forward validation: rolling in-sample (IS) optimization + out-of-sample (OOS) testing.
Accepts parameter set only if OOS Sharpe > 1.0 and OOS Max DD < 15%.
"""

import itertools
from dataclasses import replace
import pandas as pd
import structlog

from backtest.engine import compute_signals, run_backtest
from config.settings import StrategyConfig

log = structlog.get_logger(__name__)

# Parameter grid — kept small to avoid overfitting
PARAM_GRID = {
    "ema_fast": [15, 20, 25],
    "ema_slow": [40, 50, 60],
    "atr_stop_mult": [1.2, 1.5, 1.8],
    "atr_target_mult": [2.0, 2.5, 3.0],
}

OOS_MIN_SHARPE = 1.0
OOS_MAX_DD = 15.0


def walk_forward(
    df: pd.DataFrame,
    base_cfg: StrategyConfig,
    is_months: int = 18,
    oos_months: int = 3,
) -> list[dict]:
    """
    Slide a window across the DataFrame.
    For each window: optimize on IS, validate on OOS.
    Returns list of OOS results.
    """
    results = []
    dates = df.index
    start = dates[0]
    end = dates[-1]

    window_start = start
    while True:
        is_end = window_start + pd.DateOffset(months=is_months)
        oos_end = is_end + pd.DateOffset(months=oos_months)
        if oos_end > end:
            break

        is_df = df[(df.index >= window_start) & (df.index < is_end)]
        oos_df = df[(df.index >= is_end) & (df.index < oos_end)]

        if len(is_df) < 100 or len(oos_df) < 20:
            window_start += pd.DateOffset(months=1)
            continue

        # --- In-sample optimization ---
        best_params = None
        best_is_sharpe = -999.0

        for combo in _param_combinations():
            cfg = _apply_params(base_cfg, combo)
            sig_df = compute_signals(is_df.copy(), cfg)
            stats = run_backtest(sig_df, cfg)
            if stats["sharpe_ratio"] > best_is_sharpe:
                best_is_sharpe = stats["sharpe_ratio"]
                best_params = combo

        if best_params is None:
            window_start += pd.DateOffset(months=1)
            continue

        # --- OOS validation ---
        best_cfg = _apply_params(base_cfg, best_params)
        oos_sig_df = compute_signals(oos_df.copy(), best_cfg)
        oos_stats = run_backtest(oos_sig_df, best_cfg)

        accepted = (
            oos_stats["sharpe_ratio"] >= OOS_MIN_SHARPE
            and abs(oos_stats["max_drawdown_pct"]) <= OOS_MAX_DD
        )

        result = {
            "is_start": str(window_start.date()),
            "is_end": str(is_end.date()),
            "oos_start": str(is_end.date()),
            "oos_end": str(oos_end.date()),
            "best_params": best_params,
            "is_sharpe": best_is_sharpe,
            "oos_sharpe": oos_stats["sharpe_ratio"],
            "oos_max_dd": oos_stats["max_drawdown_pct"],
            "oos_trades": oos_stats["total_trades"],
            "accepted": accepted,
        }
        results.append(result)
        log.info("wf_window_done", **{k: v for k, v in result.items() if k != "best_params"})

        window_start += pd.DateOffset(months=1)

    accepted_count = sum(1 for r in results if r["accepted"])
    log.info("walk_forward_complete", windows=len(results), accepted=accepted_count)
    return results


def _param_combinations() -> list[dict]:
    keys = list(PARAM_GRID.keys())
    values = list(PARAM_GRID.values())
    return [dict(zip(keys, combo)) for combo in itertools.product(*values)]


def _apply_params(cfg: StrategyConfig, params: dict) -> StrategyConfig:
    return replace(cfg, **params)
