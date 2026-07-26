"""
Structured JSON logging via structlog. Call setup_logging() once at startup.
"""

import logging
import logging.handlers
import os
import structlog


def setup_logging(log_dir: str = "logs", level: str = "INFO") -> None:
    os.makedirs(log_dir, exist_ok=True)

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    structlog.configure(
        processors=shared_processors + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.processors.JSONRenderer(),
        foreign_pre_chain=shared_processors,
    )

    # Console handler
    console = logging.StreamHandler()
    console.setFormatter(formatter)

    # Rotating file handler — 10 MB per file, 7 backups
    file_handler = logging.handlers.RotatingFileHandler(
        os.path.join(log_dir, "bot.jsonl"),
        maxBytes=10 * 1024 * 1024,
        backupCount=7,
    )
    file_handler.setFormatter(formatter)

    trade_handler = logging.handlers.RotatingFileHandler(
        os.path.join(log_dir, "trades.jsonl"),
        maxBytes=10 * 1024 * 1024,
        backupCount=30,
    )
    trade_handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = []
    root.addHandler(console)
    root.addHandler(file_handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    trade_logger = logging.getLogger("trades")
    trade_logger.addHandler(trade_handler)
    trade_logger.propagate = False
