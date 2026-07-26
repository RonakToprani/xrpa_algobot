"""
Walk-forward validation entry point.
Usage: python scripts/run_walk_forward.py --start 2023-01-01 --end 2025-12-31
"""

import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import load_config
from config.logging_config import setup_logging
from backtest.engine import fetch_ohlcv_history
from backtest.walk_forward import walk_forward


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2025-12-31")
    parser.add_argument("--is-months", type=int, default=18)
    parser.add_argument("--oos-months", type=int, default=3)
    args = parser.parse_args()

    os.environ.setdefault("EXCHANGE_API_KEY", "dummy")
    os.environ.setdefault("EXCHANGE_API_SECRET", "dummy")
    os.environ.setdefault("XRPL_KEYSTORE_PASSPHRASE", "dummy")

    cfg = load_config(paper_mode=True)
    setup_logging(cfg.log_dir)

    print(f"Fetching history {args.start} → {args.end}...")
    df = fetch_ohlcv_history(
        cfg.exchange.name,
        cfg.strategy.symbol,
        cfg.strategy.timeframe,
        args.start,
        args.end,
    )

    print(f"Running walk-forward ({args.is_months}m IS / {args.oos_months}m OOS)...")
    results = walk_forward(df, cfg.strategy, args.is_months, args.oos_months)

    accepted = [r for r in results if r["accepted"]]
    print(f"\n=== WALK-FORWARD RESULTS ===")
    print(f"Windows: {len(results)} | Accepted: {len(accepted)} | Rejected: {len(results) - len(accepted)}")

    if accepted:
        avg_oos_sharpe = sum(r["oos_sharpe"] for r in accepted) / len(accepted)
        avg_oos_dd = sum(abs(r["oos_max_dd"]) for r in accepted) / len(accepted)
        print(f"Avg OOS Sharpe: {avg_oos_sharpe:.3f}")
        print(f"Avg OOS Max DD: {avg_oos_dd:.2f}%")

    print("\nDetailed results:")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
