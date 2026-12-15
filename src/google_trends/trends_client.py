"""Cookie-session Google Trends client supporting independent & shared scales."""

from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from google_trends.config import (
    CACHE_TTL_SECONDS,
    RAW_CACHE_DIR,
    parse_keywords,
    validate_geo,
    validate_scale,
    validate_timeframe,
)

logger = logging.getLogger(__name__)

TRENDS_HOME_URL = "https://trends.google.com/trends/?geo=US"
TRENDS_EXPLORE_URL = "https://trends.google.com/trends/api/explore"
TRENDS_MULTILINE_URL = "https://trends.google.com/trends/api/widgetdata/multiline"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://trends.google.com/trends/explore",
}

_XSSI_PREFIX_RE = re.compile(r"^\)\]\}'[,]?\s*")


class TrendsClientError(RuntimeError):
    """Raised when Google Trends data cannot be fetched or parsed."""


@dataclass
class TrendsSeriesPayload:
    """Normalized Google Trends timeline payload."""

    keywords: list[str]
    timeframe: str
    geo: str
    scale: str
    frequency: str
    fetched_at_utc: str
    dates: list[str]
    is_partial: list[bool]
    values: dict[str, list[float]]
    warnings: list[str] = field(default_factory=list)


def strip_xssi_prefix(text: str) -> str:
    """Strip Google's XSSI protection prefix (e.g. `)]}',`) safely."""
    cleaned = _XSSI_PREFIX_RE.sub("", text.lstrip())
    if not cleaned:
        raise TrendsClientError("Google Trends returned an empty response body.")
    return cleaned


def parse_trends_json(text: str) -> dict[str, Any]:
    """Strip Google's XSSI prefix and decode JSON response."""
    cleaned = strip_xssi_prefix(text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        preview = cleaned[:160].replace("\n", " ")
        raise TrendsClientError(
            f"Failed to parse Google Trends JSON response: {exc} (preview: {preview!r})"
        ) from exc
    if not isinstance(data, dict):
        raise TrendsClientError("Unexpected Google Trends response structure (expected JSON object).")
    return data


def infer_frequency(timeframe: str, dates: list[str] | None = None) -> str:
    """Infer bar frequency ('daily', 'weekly', 'monthly') from timeframe and dates."""
    if dates and len(dates) >= 2:
        try:
            stamps = [datetime.strptime(d, "%Y-%m-%d") for d in dates]
            diffs = sorted((stamps[i + 1] - stamps[i]).days for i in range(len(stamps) - 1))
            median_days = diffs[len(diffs) // 2]
            if median_days <= 2:
                return "daily"
            if median_days <= 14:
                return "weekly"
            return "monthly"
        except ValueError:
            pass
    if timeframe == "today 3-m":
        return "daily"
    if timeframe == "all":
        return "monthly"
    return "weekly"


def _parse_numeric_point(raw_value: Any, formatted_value: Any) -> float:
    """Convert a Google Trends value/formattedValue pair to float (`<1` -> 0.5)."""
    if isinstance(formatted_value, str) and formatted_value.strip() == "<1":
        if raw_value in (0, 0.0, "0", None, ""):
            return 0.5
    try:
        val = float(raw_value)
    except (TypeError, ValueError):
        return 0.0
    if val < 0.0:
        return 0.0
    return val


def _extract_timeline_rows(
    multiline_json: dict[str, Any],
    keywords: list[str],
) -> tuple[list[str], list[bool], dict[str, list[float]]]:
    """Parse Google Trends `widgetdata/multiline` JSON into dates, partial flags, and values."""
    default_obj = multiline_json.get("default")
    if not isinstance(default_obj, dict):
        raise TrendsClientError("Google Trends multiline response missing 'default' payload.")

    timeline = default_obj.get("timelineData")
    if not isinstance(timeline, list):
        raise TrendsClientError("Google Trends multiline response missing 'timelineData'.")

    dates: list[str] = []
    is_partial: list[bool] = []
    values: dict[str, list[float]] = {kw: [] for kw in keywords}

    for entry in timeline:
        if not isinstance(entry, dict):
            continue
        ts_raw = entry.get("time")
        if ts_raw is None:
            continue
        try:
            dt = datetime.fromtimestamp(int(ts_raw), tz=timezone.utc).strftime("%Y-%m-%d")
        except (TypeError, ValueError, OSError):
            continue

        val_arr = entry.get("value") or []
        fmt_arr = entry.get("formattedValue") or []
        dates.append(dt)
        is_partial.append(bool(entry.get("isPartial", False)))

        for idx, kw in enumerate(keywords):
            raw_v = val_arr[idx] if idx < len(val_arr) else 0.0
            fmt_v = fmt_arr[idx] if idx < len(fmt_arr) else None
            values[kw].append(_parse_numeric_point(raw_v, fmt_v))

    return dates, is_partial, values


class GoogleTrendsClient:
    """Resilient Google Trends HTTP client with NID cookie session, retries, and disk cache."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        cache_ttl_seconds: int = CACHE_TTL_SECONDS,
        timeout: float = 20.0,
        max_retries: int = 4,
        pacing_range: tuple[float, float] = (0.4, 0.9),
        session: requests.Session | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else RAW_CACHE_DIR
        self.cache_ttl_seconds = cache_ttl_seconds
        self.timeout = timeout
        self.max_retries = max_retries
        self.pacing_range = pacing_range
        self.session = session or requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self._cookie_warmed = False
        self._last_network_ts: float = 0.0
        self._session_refreshed_keys: set[str] = set()

    def _cache_key(self, keywords: list[str], timeframe: str, geo: str, scale: str) -> str:
        payload = json.dumps(
            {
                "keywords": keywords,
                "timeframe": timeframe,
                "geo": geo,
                "scale": scale,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / f"trends_{key[:24]}.json"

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

    def _polite_pace(self) -> None:
        if self._last_network_ts > 0 and self.pacing_range[1] > 0:
            target_gap = random.uniform(*self.pacing_range)
            elapsed = time.monotonic() - self._last_network_ts
            if elapsed < target_gap:
                time.sleep(target_gap - elapsed)
        self._last_network_ts = time.monotonic()

    def _warm_cookie(self, force: bool = False) -> None:
        if self._cookie_warmed and not force:
            return
        try:
            self._polite_pace()
            resp = self.session.get(TRENDS_HOME_URL, timeout=self.timeout)
            logger.debug("Warmed Google Trends session cookie (status=%s).", resp.status_code)
            self._cookie_warmed = True
        except requests.RequestException as exc:
            logger.warning("Failed to warm Google Trends cookie: %s", exc)

    def _request_with_retry(self, url: str, params: dict[str, str]) -> requests.Response:
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            if attempt == 0:
                self._warm_cookie(force=False)
            self._polite_pace()
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = exc
                backoff = (1.5 * (2**attempt)) + random.uniform(0.2, 0.7)
                logger.warning(
                    "Google Trends network error (attempt %d/%d): %s; retrying in %.2fs",
                    attempt + 1,
                    self.max_retries,
                    exc,
                    backoff,
                )
                time.sleep(backoff)
                continue

            if resp.status_code == 200:
                return resp

            if resp.status_code in (429, 500, 502, 503, 504):
                last_error = TrendsClientError(
                    f"Google Trends returned HTTP {resp.status_code} for {url}"
                )
                backoff = (1.8 * (2**attempt)) + random.uniform(0.3, 0.9)
                logger.warning(
                    "Google Trends HTTP %d (attempt %d/%d); re-warming cookie & sleeping %.2fs",
                    resp.status_code,
                    attempt + 1,
                    self.max_retries,
                    backoff,
                )
                time.sleep(backoff)
                self._warm_cookie(force=True)
                continue

            raise TrendsClientError(
                f"Google Trends request failed with HTTP {resp.status_code}: {resp.text[:200]}"
            )

        raise TrendsClientError(
            f"Google Trends request failed after {self.max_retries} attempts: {last_error}"
        )

    def _fetch_raw_batch(
        self,
        keywords: list[str],
        timeframe: str,
        geo: str,
        scale: str,
        refresh: bool = False,
    ) -> dict[str, Any]:
        """Fetch and cache a single Google Trends query (1 keyword or shared multi-keyword)."""
        key = self._cache_key(keywords, timeframe, geo, scale)
        cached = self._read_cache(key, refresh=refresh)
        if cached is not None:
            return cached

        comparison_items = [
            {"keyword": kw, "geo": geo, "time": timeframe}
            for kw in keywords
        ]
        explore_req = {
            "comparisonItem": comparison_items,
            "category": 0,
            "property": "",
        }
        explore_params = {
            "hl": "en-US",
            "tz": "0",
            "req": json.dumps(explore_req, separators=(",", ":")),
        }
        explore_resp = self._request_with_retry(TRENDS_EXPLORE_URL, explore_params)
        explore_data = parse_trends_json(explore_resp.text)

        widgets = explore_data.get("widgets") or []
        ts_widget = next(
            (w for w in widgets if isinstance(w, dict) and w.get("id") == "TIMESERIES"),
            None,
        )
        if ts_widget is None or "token" not in ts_widget or "request" not in ts_widget:
            raise TrendsClientError(
                f"Google Trends explore response did not include a TIMESERIES widget for {keywords!r}."
            )

        multiline_params = {
            "hl": "en-US",
            "tz": "0",
            "req": json.dumps(ts_widget["request"], separators=(",", ":")),
            "token": str(ts_widget["token"]),
        }
        multiline_resp = self._request_with_retry(TRENDS_MULTILINE_URL, multiline_params)
        multiline_data = parse_trends_json(multiline_resp.text)

        dates, is_partial, values = _extract_timeline_rows(multiline_data, keywords)
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        record = {
            "keywords": keywords,
            "timeframe": timeframe,
            "geo": geo,
            "scale": scale,
            "fetched_at_utc": fetched_at,
            "dates": dates,
            "is_partial": is_partial,
            "values": values,
        }
        self._write_cache(key, record)
        return record

    def fetch(
        self,
        keywords: list[str] | str,
        timeframe: str = "today 5-y",
        geo: str = "",
        scale: str = "independent",
        refresh: bool = False,
    ) -> TrendsSeriesPayload:
        """Fetch Google Trends time series in either 'independent' or 'shared' scale mode."""
        kw_list = parse_keywords(keywords)
        tf = validate_timeframe(timeframe)
        geo_code = validate_geo(geo)
        scale_mode = validate_scale(scale)

        warnings: list[str] = []

        if scale_mode == "shared" or len(kw_list) == 1:
            batch_scale = "independent" if len(kw_list) == 1 else "shared"
            record = self._fetch_raw_batch(
                keywords=kw_list,
                timeframe=tf,
                geo=geo_code,
                scale=batch_scale,
                refresh=refresh,
            )
            dates = list(record["dates"])
            is_partial = [bool(p) for p in record["is_partial"]]
            values = {kw: [float(v) for v in record["values"].get(kw, [])] for kw in kw_list}
            if not dates:
                raise TrendsClientError(
                    f"Google Trends returned an empty timeline for {kw_list!r} "
                    f"(timeframe={tf!r}, geo={geo_code or 'Worldwide'})."
                )
            frequency = infer_frequency(tf, dates)
            return TrendsSeriesPayload(
                keywords=kw_list,
                timeframe=tf,
                geo=geo_code,
                scale=scale_mode,
                frequency=frequency,
                fetched_at_utc=record["fetched_at_utc"],
                dates=dates,
                is_partial=is_partial,
                values=values,
                warnings=warnings,
            )

        # scale == "independent" with multiple keywords: fetch individually & align by ISO date
        records: dict[str, dict[str, Any]] = {}
        all_dates_set: set[str] = set()
        latest_fetched = ""

        for kw in kw_list:
            rec = self._fetch_raw_batch(
                keywords=[kw],
                timeframe=tf,
                geo=geo_code,
                scale="independent",
                refresh=refresh,
            )
            records[kw] = rec
            if rec["dates"]:
                all_dates_set.update(rec["dates"])
            else:
                warnings.append(
                    f"Keyword '{kw}' returned no timeline points from Google Trends; filled with zeros."
                )
            if rec["fetched_at_utc"] > latest_fetched:
                latest_fetched = rec["fetched_at_utc"]

        if not all_dates_set:
            raise TrendsClientError(
                f"Google Trends returned empty timelines for all keywords {kw_list!r} "
                f"(timeframe={tf!r}, geo={geo_code or 'Worldwide'})."
            )

        aligned_dates = sorted(all_dates_set)
        aligned_partial = [False] * len(aligned_dates)
        aligned_values: dict[str, list[float]] = {}

        for kw in kw_list:
            rec = records[kw]
            date_to_val = dict(zip(rec["dates"], rec["values"].get(kw, [])))
            date_to_partial = dict(zip(rec["dates"], rec["is_partial"]))

            kw_vals: list[float] = []
            missing_count = 0
            for idx, d in enumerate(aligned_dates):
                if d in date_to_val:
                    kw_vals.append(float(date_to_val[d]))
                else:
                    kw_vals.append(0.0)
                    missing_count += 1
                if date_to_partial.get(d, False):
                    aligned_partial[idx] = True

            if missing_count > 0 and rec["dates"]:
                warnings.append(
                    f"Keyword '{kw}' was missing {missing_count} bar(s) relative to the aligned date grid; filled with 0.0."
                )
            aligned_values[kw] = kw_vals

        frequency = infer_frequency(tf, aligned_dates)
        return TrendsSeriesPayload(
            keywords=kw_list,
            timeframe=tf,
            geo=geo_code,
            scale="independent",
            frequency=frequency,
            fetched_at_utc=latest_fetched or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            dates=aligned_dates,
            is_partial=aligned_partial,
            values=aligned_values,
            warnings=warnings,
        )
