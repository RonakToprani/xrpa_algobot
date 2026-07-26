"""Unit tests for paper broker and order manager."""

import pytest
from paper_trading.paper_broker import PaperBroker
from execution.order_manager import OrderManager, Position, OrderState


def test_paper_broker_open_trade():
    broker = PaperBroker(initial_cash=10_000.0)
    t = broker.open_trade("XRP/USDT", 2.0, 100.0, 1.8, 2.5, 0.1)
    assert t is not None
    assert broker.open_count == 1


def test_paper_broker_insufficient_cash():
    broker = PaperBroker(initial_cash=100.0)
    t = broker.open_trade("XRP/USDT", 2.0, 1000.0, 1.8, 2.5, 0.1)
    assert t is None


def test_paper_broker_stop_loss():
    broker = PaperBroker(initial_cash=10_000.0)
    t = broker.open_trade("XRP/USDT", 2.0, 100.0, 1.85, 2.50, 0.1)
    closed = broker.update_open_trades(1.84)  # below stop
    assert len(closed) == 1
    assert closed[0].exit_reason == "stop_loss"


def test_paper_broker_take_profit():
    broker = PaperBroker(initial_cash=10_000.0)
    broker.open_trade("XRP/USDT", 2.0, 100.0, 1.85, 2.50, 0.1)
    closed = broker.update_open_trades(2.55)  # above target
    assert closed[0].exit_reason == "take_profit"


def test_paper_broker_max_positions():
    broker = PaperBroker(initial_cash=50_000.0, max_positions=2)
    broker.open_trade("XRP/USDT", 2.0, 10.0, 1.8, 2.5, 0.1)
    broker.open_trade("XRP/USDT", 2.0, 10.0, 1.8, 2.5, 0.1)
    t = broker.open_trade("XRP/USDT", 2.0, 10.0, 1.8, 2.5, 0.1)
    assert t is None


def test_order_manager_state_transitions():
    mgr = OrderManager(max_positions=2)
    pos = Position(
        id="abc123", symbol="XRP/USDT", side="buy",
        entry_price=2.0, quantity=100.0,
        stop_loss=1.85, take_profit=2.50, atr=0.1,
    )
    mgr.add(pos)
    assert mgr.open_count == 1
    mgr.update_state("abc123", OrderState.OPEN)
    assert mgr.get("abc123").state == OrderState.OPEN
    mgr.close_position("abc123", 2.4, "take_profit")
    assert mgr.get("abc123").state == OrderState.CLOSED


def test_order_manager_can_open():
    mgr = OrderManager(max_positions=1)
    assert mgr.can_open_new
    pos = Position("p1", "XRP/USDT", "buy", 2.0, 10.0, 1.8, 2.5, 0.1, OrderState.OPEN)
    mgr.add(pos)
    assert not mgr.can_open_new
