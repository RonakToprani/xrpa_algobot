"""
Live trading entry point.
Usage: python scripts/run_bot.py [--paper]

DO NOT run with real capital until:
  1. Backtests show OOS Sharpe > 1.3
  2. Paper trading runs 30 days with satisfactory results
  3. Security checklist completed (see PLAN.md Section 7)
"""

import asyncio
import argparse
import signal
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import structlog

from config.settings import load_config
from config.logging_config import setup_logging
from data.cache import OHLCVBuffer
from data.fetcher import OHLCVFetcher
from strategy.trend_ema import EMABreakoutStrategy
from strategy.base import SignalType
from execution.order_manager import OrderManager
from execution.cex_executor import CEXExecutor
from risk.risk_manager import RiskManager
from monitoring.alerter import TelegramAlerter
from paper_trading.paper_broker import PaperBroker

log = structlog.get_logger(__name__)


async def main(paper_mode: bool = False) -> None:
    cfg = load_config(paper_mode=paper_mode)
    setup_logging(cfg.log_dir)

    log.info("bot_starting", paper_mode=paper_mode, symbol=cfg.strategy.symbol)

    alerter = TelegramAlerter(
        cfg.alerts.telegram_token,
        cfg.alerts.telegram_chat_id,
        cfg.alerts.enabled,
    )
    await alerter.start()
    alerter.bot_restart()

    buffer = OHLCVBuffer(maxlen=cfg.strategy.lookback_candles)
    strategy = EMABreakoutStrategy(cfg.strategy)
    order_mgr = OrderManager(max_positions=cfg.risk.max_positions)

    if paper_mode:
        broker = PaperBroker(initial_cash=10_000.0)
        executor = None
        initial_equity = 10_000.0
    else:
        executor = CEXExecutor(cfg.exchange, cfg.risk, order_mgr)
        await executor.connect()
        initial_equity = await executor.get_balance("USDT")
        broker = None

    risk_mgr = RiskManager(cfg.risk, initial_equity)

    async def on_closed_candle(buf: OHLCVBuffer) -> None:
        df = buf.to_dataframe()
        if len(df) < 60:
            return

        # Current equity
        if paper_mode:
            equity = broker.equity
        else:
            equity = await executor.get_balance("USDT")

        allowed, reason = risk_mgr.is_trading_allowed(equity)
        if not allowed:
            log.warning("trading_blocked", reason=reason)
            alerter.circuit_breaker(reason)
            return

        # Check spread gate
        spread = await fetcher.get_spread_pct() if not paper_mode else None
        if not risk_mgr.check_spread_gate(spread):
            return

        # --- Check exits for open positions ---
        if paper_mode and broker:
            closed = broker.update_open_trades(df["close"].iloc[-1])
            for t in closed:
                risk_mgr.record_pnl(t.realised_pnl or 0)
                alerter.trade_closed(t.symbol, t.exit_price, t.realised_pnl or 0, t.exit_reason)
        elif executor:
            for pos in order_mgr.all_open():
                exit_sig = strategy.check_exit_conditions(
                    df, pos.entry_price, pos.stop_loss, pos.candles_held, cfg.strategy
                )
                if exit_sig.signal == SignalType.EXIT_LONG:
                    success = await executor.close_position(pos, exit_sig.reason)
                    if success:
                        risk_mgr.record_pnl(pos.realised_pnl or 0)
                        alerter.trade_closed(pos.symbol, pos.exit_price or 0, pos.realised_pnl or 0, exit_sig.reason)
            order_mgr.increment_candles_held()

        # --- Check for new entries ---
        can_enter = broker.open_count < cfg.risk.max_positions if paper_mode else order_mgr.can_open_new
        if not can_enter:
            return

        signal = strategy.generate_signal(df)
        if signal.signal != SignalType.LONG:
            return

        qty = risk_mgr.calculate_position_size(equity, signal.entry_price, signal.stop_loss)
        if qty <= 0:
            return

        if paper_mode and broker:
            t = broker.open_trade(
                cfg.strategy.symbol, signal.entry_price, qty,
                signal.stop_loss, signal.take_profit, signal.atr,
            )
            if t:
                alerter.trade_opened(cfg.strategy.symbol, signal.entry_price, qty,
                                     signal.stop_loss, signal.take_profit)
        elif executor:
            pos = await executor.place_limit_buy(
                cfg.strategy.symbol, qty, signal.entry_price,
                signal.stop_loss, signal.take_profit, signal.atr,
            )
            if pos:
                alerter.trade_opened(cfg.strategy.symbol, signal.entry_price, qty,
                                     signal.stop_loss, signal.take_profit)

    fetcher = OHLCVFetcher(cfg.exchange, cfg.strategy, buffer, on_closed_candle)

    # Graceful shutdown on SIGINT/SIGTERM
    loop = asyncio.get_event_loop()
    stop_event = asyncio.Event()

    def _handle_signal():
        log.info("shutdown_signal_received")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _handle_signal)

    try:
        fetcher_task = asyncio.create_task(fetcher.start())
        await stop_event.wait()
    finally:
        await fetcher.stop()
        if executor:
            await executor.cancel_all_open_orders(cfg.strategy.symbol)
            await executor.disconnect()
        await alerter.stop()
        if paper_mode and broker:
            log.info("paper_summary", **broker.summary())
        log.info("bot_stopped")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--paper", action="store_true", help="Run in paper trading mode")
    args = parser.parse_args()
    asyncio.run(main(paper_mode=args.paper))
