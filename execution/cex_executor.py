"""
CEX order execution via ccxt.
Uses limit orders (maker fee) where possible; falls back to market if spread widens.
"""

import asyncio
import uuid
from typing import Optional
import ccxt.pro as ccxtpro
import ccxt
import structlog

from config.settings import ExchangeConfig, RiskConfig
from execution.order_manager import OrderManager, Position, OrderState

log = structlog.get_logger(__name__)

_TRADE_LOG = structlog.get_logger("trades")


class CEXExecutor:
    def __init__(self, exchange_cfg: ExchangeConfig, risk_cfg: RiskConfig, order_mgr: OrderManager):
        self._cfg = exchange_cfg
        self._risk = risk_cfg
        self._order_mgr = order_mgr
        self._exchange: Optional[ccxt.Exchange] = None

    async def connect(self) -> None:
        self._exchange = getattr(ccxt, self._cfg.name)({
            "apiKey": self._cfg.api_key,
            "secret": self._cfg.api_secret,
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
        })
        if self._cfg.sandbox:
            self._exchange.set_sandbox_mode(True)
        log.info("cex_executor_connected", exchange=self._cfg.name)

    async def disconnect(self) -> None:
        if self._exchange:
            self._exchange.close()

    async def get_balance(self, currency: str = "USDT") -> float:
        try:
            bal = self._exchange.fetch_balance()
            return float(bal["free"].get(currency, 0.0))
        except Exception as e:
            log.error("balance_fetch_failed", error=str(e))
            return 0.0

    async def place_limit_buy(
        self,
        symbol: str,
        quantity: float,
        price: float,
        stop_loss: float,
        take_profit: float,
        atr: float,
    ) -> Optional[Position]:
        pos_id = str(uuid.uuid4())[:8]
        try:
            order = self._exchange.create_limit_buy_order(symbol, quantity, price)
            order_id = order.get("id")
            pos = Position(
                id=pos_id,
                symbol=symbol,
                side="buy",
                entry_price=price,
                quantity=quantity,
                stop_loss=stop_loss,
                take_profit=take_profit,
                atr=atr,
                state=OrderState.PENDING_ENTRY,
                exchange_order_id=order_id,
            )
            self._order_mgr.add(pos)
            _TRADE_LOG.info(
                "order_placed",
                type="limit_buy",
                symbol=symbol,
                qty=quantity,
                price=price,
                stop=stop_loss,
                target=take_profit,
                order_id=order_id,
            )
            # Poll for fill (up to 2 candles / ~30s)
            filled = await self._wait_for_fill(order_id, symbol, timeout=30)
            if filled:
                pos.state = OrderState.OPEN
                pos.entry_price = filled.get("average", price)
                self._order_mgr.update_state(pos_id, OrderState.OPEN)
            else:
                # Cancel unfilled limit and escalate to market
                await self._cancel_order(order_id, symbol)
                market_order = self._exchange.create_market_buy_order(symbol, quantity)
                pos.exchange_order_id = market_order.get("id")
                pos.entry_price = market_order.get("average", price)
                pos.state = OrderState.OPEN
                self._order_mgr.update_state(pos_id, OrderState.OPEN)
                log.info("limit_escalated_to_market", pos_id=pos_id)
            return pos
        except Exception as e:
            log.error("place_buy_failed", error=str(e), symbol=symbol)
            return None

    async def close_position(self, pos: Position, reason: str) -> bool:
        try:
            order = self._exchange.create_market_sell_order(pos.symbol, pos.quantity)
            exit_price = order.get("average") or order.get("price") or pos.entry_price
            self._order_mgr.close_position(pos.id, float(exit_price), reason)
            _TRADE_LOG.info(
                "position_closed",
                pos_id=pos.id,
                symbol=pos.symbol,
                exit_price=exit_price,
                reason=reason,
            )
            return True
        except Exception as e:
            log.error("close_position_failed", error=str(e), pos_id=pos.id)
            return False

    async def cancel_all_open_orders(self, symbol: str) -> None:
        try:
            self._exchange.cancel_all_orders(symbol)
            log.info("all_orders_cancelled", symbol=symbol)
        except Exception as e:
            log.error("cancel_all_failed", error=str(e))

    async def _wait_for_fill(self, order_id: str, symbol: str, timeout: int = 30) -> Optional[dict]:
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            try:
                order = self._exchange.fetch_order(order_id, symbol)
                if order.get("status") == "closed":
                    return order
            except Exception:
                pass
            await asyncio.sleep(2)
        return None

    async def _cancel_order(self, order_id: str, symbol: str) -> None:
        try:
            self._exchange.cancel_order(order_id, symbol)
        except Exception as e:
            log.warning("cancel_order_failed", order_id=order_id, error=str(e))
