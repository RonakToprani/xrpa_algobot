"""
Async data fetcher using ccxt.pro (WebSocket) for live OHLCV + REST fallback.
Populates an OHLCVBuffer and calls a callback when a new confirmed candle closes.
"""

import asyncio
import time
from typing import Callable, Awaitable, Optional
import ccxt.pro as ccxtpro
import ccxt
import structlog

from data.cache import OHLCVBuffer
from data.normalizer import normalize_ohlcv
from config.settings import ExchangeConfig, StrategyConfig

log = structlog.get_logger(__name__)

_TIMEFRAME_SECONDS = {
    "1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400
}

OnCandleCallback = Callable[[OHLCVBuffer], Awaitable[None]]


class OHLCVFetcher:
    def __init__(
        self,
        exchange_cfg: ExchangeConfig,
        strategy_cfg: StrategyConfig,
        buffer: OHLCVBuffer,
        on_closed_candle: OnCandleCallback,
    ):
        self._cfg = exchange_cfg
        self._sym = strategy_cfg.symbol
        self._tf = strategy_cfg.timeframe
        self._lookback = strategy_cfg.lookback_candles
        self._buffer = buffer
        self._on_closed = on_closed_candle
        self._exchange: Optional[ccxtpro.Exchange] = None
        self._last_candle_ts = 0
        self._running = False

    async def start(self) -> None:
        self._exchange = getattr(ccxtpro, self._cfg.name)({
            "apiKey": self._cfg.api_key,
            "secret": self._cfg.api_secret,
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
        })
        if self._cfg.sandbox:
            self._exchange.set_sandbox_mode(True)

        await self._load_history()
        self._running = True
        await self._watch_loop()

    async def stop(self) -> None:
        self._running = False
        if self._exchange:
            await self._exchange.close()

    async def _load_history(self) -> None:
        """Bootstrap buffer with recent candles via REST."""
        rest = getattr(ccxt, self._cfg.name)({
            "apiKey": self._cfg.api_key,
            "secret": self._cfg.api_secret,
            "enableRateLimit": True,
        })
        try:
            raw = rest.fetch_ohlcv(self._sym, self._tf, limit=self._lookback)
            candles = normalize_ohlcv(raw)
            self._buffer.push_many(candles)
            if candles:
                self._last_candle_ts = candles[-1]["timestamp"]
            log.info("history_loaded", count=len(candles), symbol=self._sym)
        except Exception as e:
            log.error("history_load_failed", error=str(e))
        finally:
            rest.close()

    async def _watch_loop(self) -> None:
        tf_ms = _TIMEFRAME_SECONDS.get(self._tf, 14400) * 1000
        consecutive_errors = 0

        while self._running:
            try:
                candles = await self._exchange.watch_ohlcv(self._sym, self._tf)
                if not candles:
                    continue

                # ccxt returns most recent candle last; [0] may be the in-progress bar
                for raw_row in candles:
                    ts = raw_row[0]
                    is_closed = (time.time() * 1000) >= (ts + tf_ms)
                    if is_closed and ts > self._last_candle_ts:
                        clean = normalize_ohlcv([raw_row])
                        if clean:
                            self._buffer.push(clean[0])
                            self._last_candle_ts = ts
                            log.debug("candle_closed", ts=ts, close=raw_row[4])
                            await self._on_closed(self._buffer)

                consecutive_errors = 0

            except asyncio.CancelledError:
                break
            except Exception as e:
                consecutive_errors += 1
                log.error("ws_error", error=str(e), consecutive=consecutive_errors)
                if consecutive_errors >= 5:
                    log.warning("too_many_errors_backing_off", seconds=60)
                    await asyncio.sleep(60)
                    consecutive_errors = 0
                else:
                    wait = 2 ** consecutive_errors
                    await asyncio.sleep(wait)

    async def get_order_book(self) -> Optional[dict]:
        try:
            return await self._exchange.fetch_order_book(self._sym, limit=5)
        except Exception as e:
            log.error("orderbook_fetch_failed", error=str(e))
            return None

    async def get_spread_pct(self) -> Optional[float]:
        ob = await self.get_order_book()
        if ob and ob.get("bids") and ob.get("asks"):
            bid = ob["bids"][0][0]
            ask = ob["asks"][0][0]
            return (ask - bid) / ask
        return None
