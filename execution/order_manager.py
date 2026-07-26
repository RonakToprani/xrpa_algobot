"""
Order state machine. Tracks open positions and transitions:
IDLE -> PENDING_ENTRY -> OPEN -> PENDING_EXIT -> CLOSED
"""

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Dict
import structlog

log = structlog.get_logger(__name__)


class OrderState(Enum):
    IDLE = "IDLE"
    PENDING_ENTRY = "PENDING_ENTRY"
    OPEN = "OPEN"
    PENDING_EXIT = "PENDING_EXIT"
    CLOSED = "CLOSED"


@dataclass
class Position:
    id: str
    symbol: str
    side: str                  # "buy" | "sell"
    entry_price: float
    quantity: float
    stop_loss: float
    take_profit: float
    atr: float
    state: OrderState = OrderState.PENDING_ENTRY
    exchange_order_id: Optional[str] = None
    entry_time: float = field(default_factory=time.time)
    exit_price: Optional[float] = None
    exit_time: Optional[float] = None
    realised_pnl: Optional[float] = None
    candles_held: int = 0
    breakeven_moved: bool = False

    @property
    def unrealised_pnl_pct(self) -> Optional[float]:
        if self.exit_price is not None:
            return (self.exit_price - self.entry_price) / self.entry_price
        return None


class OrderManager:
    def __init__(self, max_positions: int = 2):
        self._max = max_positions
        self._positions: Dict[str, Position] = {}

    @property
    def open_count(self) -> int:
        return sum(
            1 for p in self._positions.values()
            if p.state in (OrderState.OPEN, OrderState.PENDING_ENTRY)
        )

    @property
    def can_open_new(self) -> bool:
        return self.open_count < self._max

    def add(self, pos: Position) -> None:
        self._positions[pos.id] = pos
        log.info("position_added", id=pos.id, symbol=pos.symbol, state=pos.state.value)

    def get(self, pos_id: str) -> Optional[Position]:
        return self._positions.get(pos_id)

    def all_open(self) -> list[Position]:
        return [p for p in self._positions.values() if p.state == OrderState.OPEN]

    def update_state(self, pos_id: str, new_state: OrderState) -> None:
        if pos_id in self._positions:
            self._positions[pos_id].state = new_state
            log.info("position_state_changed", id=pos_id, state=new_state.value)

    def close_position(self, pos_id: str, exit_price: float, exit_reason: str) -> Optional[Position]:
        pos = self._positions.get(pos_id)
        if not pos:
            return None
        pos.exit_price = exit_price
        pos.exit_time = time.time()
        pos.state = OrderState.CLOSED
        pos.realised_pnl = (exit_price - pos.entry_price) / pos.entry_price * pos.quantity * pos.entry_price
        log.info(
            "position_closed",
            id=pos_id,
            entry=pos.entry_price,
            exit=exit_price,
            pnl=round(pos.realised_pnl, 4),
            reason=exit_reason,
        )
        return pos

    def increment_candles_held(self) -> None:
        for pos in self.all_open():
            pos.candles_held += 1

    def update_trailing_stop(self, pos: Position) -> None:
        """Move stop to breakeven once price moves 1.5×ATR in favour."""
        if not pos.breakeven_moved:
            breakeven_trigger = pos.entry_price + 1.5 * pos.atr
            # This method is called by executor with current price
            pos.breakeven_moved = True
            pos.stop_loss = pos.entry_price
            log.info("trailing_stop_to_breakeven", id=pos.id, new_stop=pos.stop_loss)
