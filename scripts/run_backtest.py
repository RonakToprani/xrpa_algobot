"""
Backtest entry point.
Usage: python scripts/run_backtest.py --start 2023-01-01 --end 2025-12-31
"""

import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import load_config
from config.logging_config import setup_logging
from backtest.engine import fetch_ohlcv_history, compute_signals, run_backtest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2025-12-31")
    parser.add_argument("--cash", type=float, default=10_000.0)
    args = parser.parse_args()

    # Load config with dummy keys (backtest doesn't need live API)
    os.environ.setdefault("EXCHANGE_API_KEY", "dummy")
    os.environ.setdefault("EXCHANGE_API_SECRET", "dummy")
    os.environ.setdefault("XRPL_KEYSTORE_PASSPHRASE", "dummy")

    cfg = load_config(paper_mode=True)
    setup_logging(cfg.log_dir)

    print(f"Fetching {cfg.strategy.symbol} {cfg.strategy.timeframe} from {args.start} to {args.end}...")
    df = fetch_ohlcv_history(
        cfg.exchange.name,
        cfg.strategy.symbol,
        cfg.strategy.timeframe,
        args.start,
        args.end,
    )

    print(f"Computing signals on {len(df)} candles...")
    sig_df = compute_signals(df, cfg.strategy)

    stats = run_backtest(sig_df, cfg.strategy, initial_cash=args.cash)

    print("\n=== BACKTEST RESULTS ===")
    print(json.dumps(stats, indent=2))
    print("\nWARNING: These are in-sample results. Run walk_forward.py for OOS validation.")


if __name__ == "__main__":
    main()
