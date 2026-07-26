"""
Paper trading broker. Simulates fills with realistic slippage and taker fees.
Maintains a virtual portfolio and trade history.
"""

import time
import uuid
from dataclasses import dataclass, field
from typing import Optional
import structlog

log = structlog.get_logger(__name__)

_TRADE_LOG = structlog.get_logger("trades")

TAKER_FEE = 0.0026      # Kraken taker fee
SLIPPAGE = 0.0005        # 0.05% per side


@dataclass
class PaperTrade:
    id: str
    symbol: str
    side: str
    entry_price: float
    quantity: float
    stop_loss: float
    take_profit: float
    atr: float
    entry_time: float = field(default_factory=time.time)
    exit_price: Optional[float] = None
    exit_time: Optional[float] = None
    exit_reason: str = ""
    candles_held: int = 0

    @property
    def is_open(self) -> bool:
        return self.exit_price is None

    @property
    def realised_pnl(self) -> Optional[float]:
        if self.exit_price is None:
            return None
        gross = (self.exit_price - self.entry_price) * self.quantity
        fees = (self.entry_price + self.exit_price) * self.quantity * (TAKER_FEE + SLIPPAGE)
        return gross - fees

    def effective_entry(self) -> float:
        return self.entry_price * (1 + SLIPPAGE + TAKER_FEE)

    def effective_exit(self) -> float:
        if self.exit_price is None:
            return 0.0
        return self.exit_price * (1 - SLIPPAGE - TAKER_FEE)


class PaperBroker:
    def __init__(self, initial_cash: float = 10_000.0, max_positions: int = 2):
        self._cash = initial_cash
        self._initial_cash = initial_cash
        self._max = max_positions
        self._trades: list[PaperTrade] = []

    @property
    def equity(self) -> float:
        open_value = sum(
            t.quantity * t.entry_price for t in self._trades if t.is_open
        )
        return self._cash + open_value

    @property
    def open_count(self) -> int:
        return sum(1 for t in self._trades if t.is_open)

    def open_trade(
        self,
        symbol: str,
        entry_price: float,
        quantity: float,
        stop_loss: float,
        take_profit: float,
        atr: float,
    ) -> Optional[PaperTrade]:
        if self.open_count >= self._max:
            log.warning("paper_max_positions_reached")
            return None
        cost = entry_price * (1 + SLIPPAGE + TAKER_FEE) * quantity
        if cost > self._cash:
            log.warning("paper_insufficient_cash", needed=cost, available=self._cash)
            return None
        self._cash -= cost
        trade = PaperTrade(
            id=str(uuid.uuid4())[:8],
            symbol=symbol,
            side="buy",
            entry_price=entry_price,
            quantity=quantity,
            stop_loss=stop_loss,
            take_profit=take_profit,
            atr=atr,
        )
        self._trades.append(trade)
        _TRADE_LOG.info("paper_trade_opened", **{k: v for k, v in trade.__dict__.items()})
        return trade

    def update_open_trades(self, current_price: float) -> list[PaperTrade]:
        """Check stop/target hits on each candle close. Returns closed trades."""
        closed = []
        for t in self._trades:
            if not t.is_open:
                continue
            t.candles_held += 1
            reason = None
            exit_price = current_price
            if current_price <= t.stop_loss:
                reason = "stop_loss"
                exit_price = t.stop_loss
            elif current_price >= t.take_profit:
                reason = "take_profit"
                exit_price = t.take_profit
            elif t.candles_held >= 10:
                reason = "time_exit"
            if reason:
                self._close(t, exit_price, reason)
                closed.append(t)
        return closed

    def _close(self, trade: PaperTrade, exit_price: float, reason: str) -> None:
        trade.exit_price = exit_price
        trade.exit_time = time.time()
        trade.exit_reason = reason
        proceeds = exit_price * (1 - SLIPPAGE - TAKER_FEE) * trade.quantity
        self._cash += proceeds
        _TRADE_LOG.info(
            "paper_trade_closed",
            id=trade.id,
            pnl=round(trade.realised_pnl, 4),
            reason=reason,
        )

    def summary(self) -> dict:
        closed = [t for t in self._trades if not t.is_open]
        pnls = [t.realised_pnl for t in closed if t.realised_pnl is not None]
        total_pnl = sum(pnls)
        win_rate = len([p for p in pnls if p > 0]) / len(pnls) if pnls else 0.0
        return {
            "initial_cash": self._initial_cash,
            "current_equity": self.equity,
            "total_pnl": total_pnl,
            "total_return_pct": total_pnl / self._initial_cash,
            "closed_trades": len(closed),
            "win_rate": win_rate,
            "open_trades": self.open_count,
        }
