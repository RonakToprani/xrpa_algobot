"""
Convenience helpers for structured event logging.
Import log = get_logger() in each module instead of using this directly.
"""

import structlog


def get_logger(name: str = __name__):
    return structlog.get_logger(name)


def log_trade(event: str, **kwargs) -> None:
    structlog.get_logger("trades").info(event, **kwargs)
