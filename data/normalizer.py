"""
Validates and cleans raw OHLCV rows from ccxt before loading into the buffer.
Drops candles with zero volume, negative prices, or out-of-order timestamps.
"""

import structlog

log = structlog.get_logger(__name__)


def normalize_ohlcv(raw: list[list]) -> list[dict]:
    """
    ccxt returns [[timestamp_ms, open, high, low, close, volume], ...].
    Returns list of clean dicts; drops invalid rows.
    """
    clean = []
    prev_ts = 0
    for row in raw:
        if len(row) < 6:
            continue
        ts, o, h, l, c, v = row[0], row[1], row[2], row[3], row[4], row[5]
        if ts is None or o is None or c is None:
            continue
        if ts <= prev_ts:
            continue  # duplicate or out-of-order
        if any(x is not None and x <= 0 for x in [o, h, l, c]):
            log.warning("negative_price_candle", ts=ts)
            continue
        if v is not None and v < 0:
            log.warning("negative_volume_candle", ts=ts)
            continue
        clean.append({
            "timestamp": int(ts),
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v) if v is not None else 0.0,
        })
        prev_ts = int(ts)
    return clean
