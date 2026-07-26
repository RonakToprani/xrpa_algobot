"""
Telegram alerter. Sends messages on key events without blocking the main loop.
"""

import asyncio
from typing import Optional
import aiohttp
import structlog

log = structlog.get_logger(__name__)


class TelegramAlerter:
    def __init__(self, token: Optional[str], chat_id: Optional[str], enabled: bool = True):
        self._token = token
        self._chat_id = chat_id
        self._enabled = enabled and bool(token) and bool(chat_id)
        self._queue: asyncio.Queue = asyncio.Queue()
        self._task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        if self._enabled:
            self._task = asyncio.create_task(self._send_loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    def send(self, message: str) -> None:
        """Non-blocking enqueue. Fire-and-forget."""
        if self._enabled:
            try:
                self._queue.put_nowait(message)
            except asyncio.QueueFull:
                log.warning("alert_queue_full")

    async def _send_loop(self) -> None:
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        async with aiohttp.ClientSession() as session:
            while True:
                msg = await self._queue.get()
                try:
                    await session.post(url, json={
                        "chat_id": self._chat_id,
                        "text": msg,
                        "parse_mode": "HTML",
                    }, timeout=aiohttp.ClientTimeout(total=10))
                except Exception as e:
                    log.error("telegram_send_failed", error=str(e))
                finally:
                    self._queue.task_done()
                await asyncio.sleep(0.5)  # Telegram rate limit: 30 msg/s

    def trade_opened(self, symbol: str, price: float, qty: float, stop: float, target: float) -> None:
        self.send(
            f"📈 <b>TRADE OPENED</b>\n"
            f"Symbol: {symbol}\nEntry: {price}\nQty: {qty}\n"
            f"Stop: {stop} | Target: {target}"
        )

    def trade_closed(self, symbol: str, price: float, pnl: float, reason: str) -> None:
        emoji = "✅" if pnl >= 0 else "❌"
        self.send(
            f"{emoji} <b>TRADE CLOSED</b>\n"
            f"Symbol: {symbol}\nExit: {price}\n"
            f"P&L: {pnl:+.4f}\nReason: {reason}"
        )

    def circuit_breaker(self, reason: str) -> None:
        self.send(f"🚨 <b>CIRCUIT BREAKER</b>\nReason: {reason}\nBot halted.")

    def daily_summary(self, equity: float, daily_pnl: float, trades: int) -> None:
        self.send(
            f"📊 <b>DAILY SUMMARY</b>\n"
            f"Equity: {equity:.2f}\nDaily P&L: {daily_pnl:+.4f}\nTrades: {trades}"
        )

    def bot_restart(self) -> None:
        self.send("🔄 <b>BOT RESTARTED</b>")
