"""Unit tests for risk manager."""

import os
import pytest
from risk.risk_manager import RiskManager, KILL_FILE


def test_position_sizing(risk_cfg):
    rm = RiskManager(risk_cfg, initial_equity=10_000.0)
    # 1% of 10k = 100 at risk; price_risk = 2.0 - 1.85 = 0.15
    qty = rm.calculate_position_size(10_000.0, 2.0, 1.85)
    expected = 100 / 0.15
    assert abs(qty - expected) < 1.0


def test_zero_risk_when_stop_above_entry(risk_cfg):
    rm = RiskManager(risk_cfg, initial_equity=10_000.0)
    qty = rm.calculate_position_size(10_000.0, 2.0, 2.5)  # stop > entry
    assert qty == 0.0


def test_daily_loss_halts_trading(risk_cfg):
    rm = RiskManager(risk_cfg, initial_equity=10_000.0)
    allowed, _ = rm.is_trading_allowed(9_650.0)  # -3.5% > limit
    assert not allowed


def test_trading_allowed_within_limits(risk_cfg):
    rm = RiskManager(risk_cfg, initial_equity=10_000.0)
    allowed, reason = rm.is_trading_allowed(9_990.0)
    assert allowed
    assert reason == ""


def test_kill_switch(risk_cfg, tmp_path):
    kill = tmp_path / "KILL_BOT"
    kill.touch()
    import risk.risk_manager as rmod
    original = rmod.KILL_FILE
    rmod.KILL_FILE = str(kill)
    try:
        rm = RiskManager(risk_cfg, initial_equity=10_000.0)
        assert rm.check_kill_switch()
    finally:
        rmod.KILL_FILE = original


def test_spread_gate_wide(risk_cfg):
    rm = RiskManager(risk_cfg, initial_equity=10_000.0)
    assert not rm.check_spread_gate(0.005)  # 0.5% > 0.3% limit


def test_spread_gate_ok(risk_cfg):
    rm = RiskManager(risk_cfg, initial_equity=10_000.0)
    assert rm.check_spread_gate(0.001)
