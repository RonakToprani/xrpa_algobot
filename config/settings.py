"""
Central config loader. All secrets come from environment variables.
Never hardcode credentials here.
"""

import os
from dataclasses import dataclass, field
from typing import Optional
from dotenv import load_dotenv

load_dotenv()


def _req(key: str) -> str:
    val = os.getenv(key)
    if not val:
        raise RuntimeError(f"Required env var '{key}' is missing. See .env.example.")
    return val


def _opt(key: str, default: str = "") -> str:
    return os.getenv(key, default)


@dataclass
class ExchangeConfig:
    name: str
    api_key: str
    api_secret: str
    sandbox: bool = False
    rate_limit: bool = True


@dataclass
class XRPLConfig:
    node_url: str
    fallback_node_url: str
    keystore_path: str
    keystore_passphrase: str
    hot_wallet_cap_xrp: float = 500.0


@dataclass
class StrategyConfig:
    symbol: str
    timeframe: str
    ema_fast: int
    ema_slow: int
    rsi_period: int
    rsi_low: float
    rsi_high: float
    bb_period: int
    bb_std: float
    atr_period: int
    atr_stop_mult: float
    atr_target_mult: float
    volume_mult: float
    lookback_candles: int = 500


@dataclass
class RiskConfig:
    risk_per_trade: float        # fraction of equity, e.g. 0.01
    max_positions: int
    daily_loss_limit: float      # fraction, e.g. 0.03
    max_drawdown_limit: float    # fraction from peak, e.g. 0.10
    session_loss_limit: float    # fraction, e.g. 0.05
    max_spread_pct: float        # skip trade if spread > this, e.g. 0.003


@dataclass
class AlertConfig:
    telegram_token: Optional[str]
    telegram_chat_id: Optional[str]
    enabled: bool = True


@dataclass
class BotConfig:
    exchange: ExchangeConfig
    xrpl: XRPLConfig
    strategy: StrategyConfig
    risk: RiskConfig
    alerts: AlertConfig
    log_dir: str
    paper_mode: bool


def load_config(paper_mode: bool = False) -> BotConfig:
    exchange = ExchangeConfig(
        name=_opt("EXCHANGE", "kraken"),
        api_key=_req("EXCHANGE_API_KEY"),
        api_secret=_req("EXCHANGE_API_SECRET"),
        sandbox=_opt("EXCHANGE_SANDBOX", "false").lower() == "true",
        rate_limit=True,
    )

    xrpl = XRPLConfig(
        node_url=_opt("XRPL_NODE_URL", "wss://xrplcluster.com"),
        fallback_node_url=_opt("XRPL_FALLBACK_NODE", "wss://s1.ripple.com"),
        keystore_path=_opt("XRPL_KEYSTORE_PATH", ".keystore/wallet.enc"),
        keystore_passphrase=_req("XRPL_KEYSTORE_PASSPHRASE"),
        hot_wallet_cap_xrp=float(_opt("XRPL_HOT_WALLET_CAP", "500")),
    )

    strategy = StrategyConfig(
        symbol=_opt("SYMBOL", "XRP/USDT"),
        timeframe=_opt("TIMEFRAME", "4h"),
        ema_fast=int(_opt("EMA_FAST", "20")),
        ema_slow=int(_opt("EMA_SLOW", "50")),
        rsi_period=int(_opt("RSI_PERIOD", "14")),
        rsi_low=float(_opt("RSI_LOW", "40")),
        rsi_high=float(_opt("RSI_HIGH", "68")),
        bb_period=int(_opt("BB_PERIOD", "20")),
        bb_std=float(_opt("BB_STD", "2.0")),
        atr_period=int(_opt("ATR_PERIOD", "14")),
        atr_stop_mult=float(_opt("ATR_STOP_MULT", "1.5")),
        atr_target_mult=float(_opt("ATR_TARGET_MULT", "2.5")),
        volume_mult=float(_opt("VOLUME_MULT", "1.2")),
    )

    risk = RiskConfig(
        risk_per_trade=float(_opt("RISK_PER_TRADE", "0.01")),
        max_positions=int(_opt("MAX_POSITIONS", "2")),
        daily_loss_limit=float(_opt("DAILY_LOSS_LIMIT", "0.03")),
        max_drawdown_limit=float(_opt("MAX_DRAWDOWN_LIMIT", "0.10")),
        session_loss_limit=float(_opt("SESSION_LOSS_LIMIT", "0.05")),
        max_spread_pct=float(_opt("MAX_SPREAD_PCT", "0.003")),
    )

    alerts = AlertConfig(
        telegram_token=_opt("TELEGRAM_TOKEN") or None,
        telegram_chat_id=_opt("TELEGRAM_CHAT_ID") or None,
        enabled=_opt("ALERTS_ENABLED", "true").lower() == "true",
    )

    return BotConfig(
        exchange=exchange,
        xrpl=xrpl,
        strategy=strategy,
        risk=risk,
        alerts=alerts,
        log_dir=_opt("LOG_DIR", "logs"),
        paper_mode=paper_mode,
    )
