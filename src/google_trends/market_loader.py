"""Yahoo Finance v8 daily chart loader with strictly causal bar alignment."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests

from google_trends.config import CACHE_TTL_SECONDS, RAW_CACHE_DIR, validate_ticker

logger = logging.getLogger(__name__)

YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"

MARKET_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
}


class MarketLoaderError(RuntimeError):
    """Raised when Yahoo Finance market data cannot be loaded or parsed."""


@dataclass
class RawMarketHistory:
    """Raw daily Yahoo Finance price history."""

    ticker: str
    name: str
    currency: str
    fetched_at_utc: str
    dates: list[str]
    closes: list[float]


def _finite_or_none(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


class YahooMarketLoader:
    """Free Yahoo Finance v8 daily chart API loader with disk caching and causal alignment."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        cache_ttl_seconds: int = CACHE_TTL_SECONDS,
        timeout: float = 15.0,
        max_retries: int = 3,
        session: requests.Session | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else RAW_CACHE_DIR
        self.cache_ttl_seconds = cache_ttl_seconds
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = session or requests.Session()
        self.session.headers.update(MARKET_HEADERS)
        self._session_refreshed_keys: set[str] = set()

    def _cache_key(self, ticker: str) -> str:
        return hashlib.sha256(f"yahoo_v8_1d_2004:{ticker}".encode("utf-8")).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / f"market_{key[:24]}.json"

    def _read_cache(self, key: str, refresh: bool) -> dict[str, Any] | None:
        path = self._cache_path(key)
        if not path.exists():
            return None
        if refresh and key not in self._session_refreshed_keys:
            return None
        try:
            age = time.time() - path.stat().st_mtime
            if not refresh and age > self.cache_ttl_seconds:
                return None
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _write_cache(self, key: str, payload: dict[str, Any]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self._cache_path(key)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self._session_refreshed_keys.add(key)

    def fetch_history(self, ticker: str, refresh: bool = False) -> RawMarketHistory:
        """Fetch full daily close history since 2004-01-01 for `ticker` from Yahoo Finance v8."""
        symbol = validate_ticker(ticker)
        if not symbol:
            raise MarketLoaderError("Ticker symbol cannot be empty.")

        key = self._cache_key(symbol)
        cached = self._read_cache(key, refresh=refresh)
        if cached is not None:
            return RawMarketHistory(
                ticker=cached["ticker"],
                name=cached["name"],
                currency=cached["currency"],
                fetched_at_utc=cached["fetched_at_utc"],
                dates=cached["dates"],
                closes=cached["closes"],
            )

        url = YAHOO_CHART_URL.format(symbol=quote(symbol, safe=""))
        # Explicit period1=2004-01-01 UTC (start of Google Trends history) prevents Yahoo
        # Finance from silently downsampling `range=max` to monthly/quarterly bars.
        params = {
            "period1": "1072915200",
            "period2": str(int(time.time()) + 86400),
            "interval": "1d",
        }
        last_error: Exception | None = None
        payload: dict[str, Any] | None = None

        for attempt in range(self.max_retries):
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = exc
                time.sleep(1.0 * (2**attempt) + random.uniform(0.1, 0.4))
                continue

            if resp.status_code == 200:
                try:
                    payload = resp.json()
                except ValueError as exc:
                    raise MarketLoaderError(f"Invalid JSON from Yahoo Finance for {symbol}: {exc}") from exc
                break

            if resp.status_code in (429, 500, 502, 503, 504):
                last_error = MarketLoaderError(f"Yahoo Finance HTTP {resp.status_code} for {symbol}")
                time.sleep(1.2 * (2**attempt) + random.uniform(0.2, 0.5))
                continue

            raise MarketLoaderError(f"Yahoo Finance returned HTTP {resp.status_code} for '{symbol}'.")

        if payload is None:
            raise MarketLoaderError(
                f"Failed to fetch Yahoo Finance data for '{symbol}' after {self.max_retries} attempts: {last_error}"
            )

        chart = payload.get("chart") or {}
        if chart.get("error"):
            err = chart["error"]
            desc = err.get("description") if isinstance(err, dict) else str(err)
            raise MarketLoaderError(f"Yahoo Finance error for '{symbol}': {desc}")

        results = chart.get("result") or []
        if not results or not isinstance(results[0], dict):
            raise MarketLoaderError(f"Yahoo Finance returned no chart result for '{symbol}'.")

        result0 = results[0]
        meta = result0.get("meta") or {}
        name = str(meta.get("longName") or meta.get("shortName") or symbol)
        currency = str(meta.get("currency") or "USD")

        timestamps = result0.get("timestamp") or []
        indicators = result0.get("indicators") or {}
        quotes = indicators.get("quote") or []
        raw_closes = quotes[0].get("close", []) if quotes and isinstance(quotes[0], dict) else []

        date_to_close: dict[str, float] = {}
        for ts, close_val in zip(timestamps, raw_closes):
            c = _finite_or_none(close_val)
            if c is None:
                continue
            try:
                dt_str = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
            except (TypeError, ValueError, OSError):
                continue
            date_to_close[dt_str] = c

        if not date_to_close:
            raise MarketLoaderError(f"Yahoo Finance returned no valid close prices for '{symbol}'.")

        sorted_dates = sorted(date_to_close.keys())
        sorted_closes = [date_to_close[d] for d in sorted_dates]
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        record = {
            "ticker": symbol,
            "name": name,
            "currency": currency,
            "fetched_at_utc": fetched_at,
            "dates": sorted_dates,
            "closes": sorted_closes,
        }
        self._write_cache(key, record)
        return RawMarketHistory(**record)


def align_market_to_trends(
    trend_dates: list[str],
    history: RawMarketHistory,
) -> dict[str, Any]:
    """Strictly causal backward alignment of daily market closes onto Google Trends bar dates.

    Convention: Each Google Trends bar is anchored to its UTC date `pd.to_datetime(date)`.
    `pd.merge_asof(..., direction="backward")` attaches the most recent market close
    observed on or before that bar's UTC date, ensuring zero future market price leakage.
    """
    if not trend_dates:
        return {
            "ticker": history.ticker,
            "name": history.name,
            "currency": history.currency,
            "close": [],
            "indexed_100": [],
            "latest": None,
            "change_1p_pct": None,
            "change_13p_pct": None,
            "change_window_pct": None,
            "correlations": {},
        }

    trend_df = pd.DataFrame(
        {
            "order": np.arange(len(trend_dates), dtype=np.int64),
            "dt": pd.to_datetime(trend_dates, utc=False).astype("datetime64[ns]"),
        }
    ).sort_values("dt", kind="mergesort")

    market_df = pd.DataFrame(
        {
            "dt": pd.to_datetime(history.dates, utc=False).astype("datetime64[ns]"),
            "close": np.asarray(history.closes, dtype=np.float64),
        }
    ).sort_values("dt", kind="mergesort")

    merged = pd.merge_asof(
        trend_df,
        market_df,
        on="dt",
        direction="backward",
    ).sort_values("order", kind="mergesort")

    closes: list[float | None] = [_finite_or_none(v) for v in merged["close"].tolist()]

    first_valid_idx: int | None = None
    first_valid_val: float | None = None
    for idx, val in enumerate(closes):
        if val is not None and val != 0.0:
            first_valid_idx = idx
            first_valid_val = val
            break

    indexed_100: list[float | None] = []
    for val in closes:
        if val is None or first_valid_val is None:
            indexed_100.append(None)
        else:
            indexed_100.append(_finite_or_none(100.0 * val / first_valid_val))

    valid_indices = [idx for idx, val in enumerate(closes) if val is not None]
    latest: float | None = closes[valid_indices[-1]] if valid_indices else None

    def _pct_change_back(steps: int) -> float | None:
        if not valid_indices:
            return None
        last_idx = valid_indices[-1]
        prev_idx = last_idx - steps
        if prev_idx < 0:
            return None
        cur = closes[last_idx]
        prev = closes[prev_idx]
        if cur is None or prev is None or abs(prev) < 1e-12:
            return None
        return _finite_or_none((cur / prev - 1.0) * 100.0)

    change_1p_pct = _pct_change_back(1)
    change_13p_pct = _pct_change_back(13)
    change_window_pct: float | None = None
    if first_valid_idx is not None and valid_indices:
        last_val = closes[valid_indices[-1]]
        if last_val is not None and first_valid_val is not None and abs(first_valid_val) >= 1e-12:
            change_window_pct = _finite_or_none((last_val / first_valid_val - 1.0) * 100.0)

    return {
        "ticker": history.ticker,
        "name": history.name,
        "currency": history.currency,
        "close": closes,
        "indexed_100": indexed_100,
        "latest": latest,
        "change_1p_pct": change_1p_pct,
        "change_13p_pct": change_13p_pct,
        "change_window_pct": change_window_pct,
        "correlations": {},
    }
