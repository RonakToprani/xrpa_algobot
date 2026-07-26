"""
Risk manager: position sizing, circuit breakers, kill switch.
All checks must pass before a signal is acted upon.
"""

import os
import time
from dataclasses import dataclass, field
from typing import Optional
import structlog

from config.settings import RiskConfig

log = structlog.get_logger(__name__)

KILL_FILE = "/tmp/KILL_BOT"


@dataclass
class RiskState:
    equity_start_of_day: float
    peak_equity_30d: float
    daily_pnl: float = 0.0
    session_pnl: float = 0.0
    trading_halted: bool = False
    halt_reason: str = ""
    halt_until: float = 0.0  # unix timestamp
    last_day_reset: float = field(default_factory=time.time)


class RiskManager:
    def __init__(self, cfg: RiskConfig, initial_equity: float):
        self._cfg = cfg
        self._state = RiskState(
            equity_start_of_day=initial_equity,
            peak_equity_30d=initial_equity,
        )

    def check_kill_switch(self) -> bool:
        """Returns True if bot should halt (file-based kill switch)."""
        if os.path.exists(KILL_FILE):
            log.critical("kill_switch_activated", file=KILL_FILE)
            return True
        return False

    def is_trading_allowed(self, current_equity: float) -> tuple[bool, str]:
        """Returns (allowed, reason). Call before every signal."""
        if self.check_kill_switch():
            return False, "kill_switch"

        if self._state.trading_halted:
            if time.time() < self._state.halt_until:
                return False, self._state.halt_reason
            else:
                self._state.trading_halted = False
                log.info("trading_resumed")

        self._maybe_reset_daily(current_equity)

        # Daily loss check
        daily_loss_pct = (current_equity - self._state.equity_start_of_day) / self._state.equity_start_of_day
        if daily_loss_pct <= -self._cfg.daily_loss_limit:
            self._halt(f"daily_loss_limit ({daily_loss_pct:.2%})", hours=24)
            return False, "daily_loss_limit"

        # Session loss check
        session_loss_pct = self._state.session_pnl / self._state.equity_start_of_day
        if session_loss_pct <= -self._cfg.session_loss_limit:
            self._halt(f"session_loss_limit ({session_loss_pct:.2%})", hours=0, require_manual=True)
            return False, "session_loss_limit"

        # Max drawdown from 30-day peak
        if current_equity > self._state.peak_equity_30d:
            self._state.peak_equity_30d = current_equity
        dd_pct = (current_equity - self._state.peak_equity_30d) / self._state.peak_equity_30d
        if dd_pct <= -self._cfg.max_drawdown_limit:
            self._halt(f"max_drawdown ({dd_pct:.2%})", hours=0, require_manual=True)
            return False, "max_drawdown"

        return True, ""

    def calculate_position_size(
        self,
        equity: float,
        entry_price: float,
        stop_loss: float,
    ) -> float:
        """ATR-based position sizing: risk 1% of equity per trade."""
        risk_amount = equity * self._cfg.risk_per_trade
        price_risk = entry_price - stop_loss
        if price_risk <= 0:
            log.warning("invalid_stop_loss", entry=entry_price, stop=stop_loss)
            return 0.0
        qty = risk_amount / price_risk
        log.info(
            "position_sized",
            equity=equity,
            risk_amount=risk_amount,
            qty=round(qty, 4),
            entry=entry_price,
            stop=stop_loss,
        )
        return round(qty, 4)

    def record_pnl(self, pnl: float) -> None:
        self._state.daily_pnl += pnl
        self._state.session_pnl += pnl

    def check_spread_gate(self, spread_pct: Optional[float]) -> bool:
        """Returns True (allow) if spread is within acceptable range."""
        if spread_pct is None:
            return True  # Can't check, allow but log
        if spread_pct > self._cfg.max_spread_pct:
            log.warning("spread_too_wide", spread_pct=f"{spread_pct:.4%}")
            return False
        return True

    def _halt(self, reason: str, hours: float = 24, require_manual: bool = False) -> None:
        self._state.trading_halted = True
        self._state.halt_reason = reason
        self._state.halt_until = time.time() + hours * 3600
        log.critical(
            "trading_halted",
            reason=reason,
            hours=hours,
            require_manual_restart=require_manual,
        )

    def _maybe_reset_daily(self, current_equity: float) -> None:
        now = time.time()
        if now - self._state.last_day_reset >= 86400:
            self._state.equity_start_of_day = current_equity
            self._state.daily_pnl = 0.0
            self._state.last_day_reset = now
            log.info("daily_reset", equity=current_equity)
