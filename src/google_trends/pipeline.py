"""Unified query runner, presets payload builder, custom query persistence, and CSV formatter."""

from __future__ import annotations

import csv
import io
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google_trends.analytics import (
    clean_float,
    compute_keyword_analytics,
    compute_market_correlations,
)
from google_trends.config import (
    CUSTOM_QUERIES_PATH,
    DEFAULT_PRESET_ID,
    FLAGSHIP_PRESETS,
    PRESETS_PAYLOAD_PATH,
    QUICK_TICKERS,
    REPO_SLUG,
    SUPPORTED_GEOS,
    SUPPORTED_TIMEFRAMES,
    geo_label,
    parse_keywords,
    slugify,
    validate_geo,
    validate_scale,
    validate_ticker,
    validate_timeframe,
)
from google_trends.market_loader import (
    MarketLoaderError,
    YahooMarketLoader,
    align_market_to_trends,
)
from google_trends.sentiment import (
    SENTIMENT_SOURCE_LABEL,
    GoogleNewsSentimentClient,
    SentimentClientError,
    align_sentiment_to_bars,
    classify_sentiment,
    select_evidence_headlines,
)
from google_trends.trends_client import GoogleTrendsClient

logger = logging.getLogger(__name__)


def _empty_sentiment_series(n: int) -> tuple[list[float | None], list[float | None], list[int]]:
    return [None] * n, [None] * n, [0] * n


def _attach_sentiment(
    keywords: list[str],
    dates: list[str],
    frequency: str,
    timeframe: str,
    series_map: dict[str, dict[str, list[Any]]],
    stats_map: dict[str, dict[str, Any]],
    warnings: list[str],
    include_sentiment: bool,
    refresh: bool,
    sentiment_client: GoogleNewsSentimentClient | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute and attach strictly causal contextual news sentiment per keyword."""
    n = len(dates)
    evidence_map: dict[str, dict[str, Any]] = {}

    if not include_sentiment or n == 0:
        for kw in keywords:
            s_sm, s_raw, s_cnt = _empty_sentiment_series(n)
            series_map[kw]["sentiment"] = s_sm
            series_map[kw]["sentiment_raw"] = s_raw
            series_map[kw]["article_count"] = s_cnt
            stats_map[kw]["sentiment_latest"] = None
            stats_map[kw]["sentiment_label"] = "No Data"
            stats_map[kw]["sentiment_at_peak"] = None
            stats_map[kw]["sentiment_change_13p"] = None
            stats_map[kw]["sentiment_total_articles"] = 0
            evidence_map[kw] = {
                "source": SENTIMENT_SOURCE_LABEL,
                "total_articles": 0,
                "earliest_article_date": None,
                "latest_article_date": None,
                "headlines": [],
            }
        return evidence_map

    s_client = sentiment_client or GoogleNewsSentimentClient()
    start_date = dates[0]
    end_date = dates[-1]
    date_to_idx = {d: idx for idx, d in enumerate(dates)}

    for kw in keywords:
        try:
            scored = s_client.fetch_scored_headlines(
                keyword=kw,
                start_date=start_date,
                end_date=end_date,
                timeframe=timeframe,
                refresh=refresh,
            )
            aligned = align_sentiment_to_bars(scored, dates, frequency=frequency)
            s_sm: list[float | None] = aligned["sentiment"]
            s_raw: list[float | None] = aligned["sentiment_raw"]
            s_cnt: list[int] = aligned["article_count"]
            in_win: list[dict[str, Any]] = aligned["in_window_articles"]

            series_map[kw]["sentiment"] = s_sm
            series_map[kw]["sentiment_raw"] = s_raw
            series_map[kw]["article_count"] = s_cnt

            last_idx = n - 1
            sent_latest = s_sm[last_idx] if n > 0 else None
            peak_date = stats_map[kw].get("peak_date")
            peak_idx = date_to_idx.get(peak_date) if peak_date else None
            sent_at_peak = s_sm[peak_idx] if peak_idx is not None else None

            sent_chg_13p: float | None = None
            if (
                last_idx >= 13
                and sent_latest is not None
                and s_sm[last_idx - 13] is not None
            ):
                sent_chg_13p = clean_float(sent_latest - s_sm[last_idx - 13])

            total_arts = int(sum(s_cnt))
            stats_map[kw]["sentiment_latest"] = sent_latest
            stats_map[kw]["sentiment_label"] = classify_sentiment(sent_latest)
            stats_map[kw]["sentiment_at_peak"] = sent_at_peak
            stats_map[kw]["sentiment_change_13p"] = sent_chg_13p
            stats_map[kw]["sentiment_total_articles"] = total_arts

            art_dates = sorted(a["date"] for a in in_win if a.get("date"))
            curated = select_evidence_headlines(in_win, peak_date=peak_date, max_items=24)
            evidence_map[kw] = {
                "source": SENTIMENT_SOURCE_LABEL,
                "total_articles": total_arts,
                "earliest_article_date": art_dates[0] if art_dates else None,
                "latest_article_date": art_dates[-1] if art_dates else None,
                "headlines": curated,
            }
        except (SentimentClientError, Exception) as exc:
            logger.warning("Contextual sentiment unavailable for '%s': %s", kw, exc)
            warnings.append(f"Contextual news sentiment unavailable for '{kw}': {exc}")
            s_sm, s_raw, s_cnt = _empty_sentiment_series(n)
            series_map[kw]["sentiment"] = s_sm
            series_map[kw]["sentiment_raw"] = s_raw
            series_map[kw]["article_count"] = s_cnt
            stats_map[kw]["sentiment_latest"] = None
            stats_map[kw]["sentiment_label"] = "No Data"
            stats_map[kw]["sentiment_at_peak"] = None
            stats_map[kw]["sentiment_change_13p"] = None
            stats_map[kw]["sentiment_total_articles"] = 0
            evidence_map[kw] = {
                "source": SENTIMENT_SOURCE_LABEL,
                "total_articles": 0,
                "earliest_article_date": None,
                "latest_article_date": None,
                "headlines": [],
            }

    return evidence_map


def run_query(
    keywords: str | list[str],
    timeframe: str = "today 5-y",
    geo: str = "",
    scale: str = "independent",
    ticker: str = "",
    refresh: bool = False,
    include_sentiment: bool = True,
    query_id: str | None = None,
    title: str | None = None,
    description: str | None = None,
    trends_client: GoogleTrendsClient | None = None,
    market_loader: YahooMarketLoader | None = None,
    sentiment_client: GoogleNewsSentimentClient | None = None,
) -> dict[str, Any]:
    """Execute an end-to-end Google Trends + optional Yahoo Finance + News Sentiment query."""
    kw_list = parse_keywords(keywords)
    tf = validate_timeframe(timeframe)
    geo_code = validate_geo(geo)
    scale_mode = validate_scale(scale)
    symbol = validate_ticker(ticker)

    t_client = trends_client or GoogleTrendsClient()
    m_loader = market_loader or YahooMarketLoader()

    trends_data = t_client.fetch(
        keywords=kw_list,
        timeframe=tf,
        geo=geo_code,
        scale=scale_mode,
        refresh=refresh,
    )

    series_map: dict[str, dict[str, list[Any]]] = {}
    stats_map: dict[str, dict[str, Any]] = {}
    rolling_window = 52
    min_periods = 12

    for kw in trends_data.keywords:
        kw_series, kw_stats, win, min_p = compute_keyword_analytics(
            raw_values=trends_data.values[kw],
            dates=trends_data.dates,
            frequency=trends_data.frequency,
            timeframe=tf,
        )
        series_map[kw] = kw_series
        stats_map[kw] = kw_stats
        rolling_window = win
        min_periods = min_p

    warnings = list(trends_data.warnings)

    sentiment_evidence = _attach_sentiment(
        keywords=trends_data.keywords,
        dates=trends_data.dates,
        frequency=trends_data.frequency,
        timeframe=tf,
        series_map=series_map,
        stats_map=stats_map,
        warnings=warnings,
        include_sentiment=include_sentiment,
        refresh=refresh,
        sentiment_client=sentiment_client,
    )

    market_obj: dict[str, Any] | None = None

    if symbol:
        try:
            history = m_loader.fetch_history(symbol, refresh=refresh)
            market_obj = align_market_to_trends(trends_data.dates, history)
            correlations: dict[str, dict[str, Any]] = {}
            for kw in trends_data.keywords:
                correlations[kw] = compute_market_correlations(
                    trend_raw=series_map[kw]["raw"],
                    market_close=market_obj["close"],
                )
            market_obj["correlations"] = correlations
        except MarketLoaderError as exc:
            logger.warning("Market overlay '%s' failed: %s", symbol, exc)
            warnings.append(f"Market overlay '{symbol}' unavailable: {exc}")
            market_obj = None

    resolved_title = (title or "").strip() or " vs ".join(trends_data.keywords)
    resolved_id = (query_id or "").strip() or slugify(
        f"{resolved_title}_{geo_code or 'world'}_{tf}"
    )
    resolved_desc = (description or "").strip() or (
        f"Google Trends search interest for {', '.join(trends_data.keywords)}"
        + (f" overlaid with {symbol}" if symbol else "")
    )
    sources = ["Google Trends (trends.google.com)"]
    if market_obj is not None:
        sources.append("Yahoo Finance v8")
    if include_sentiment:
        sources.append("Google News RSS")
    source_str = " & ".join(sources)

    return {
        "id": resolved_id,
        "title": resolved_title,
        "description": resolved_desc,
        "keywords": trends_data.keywords,
        "timeframe": tf,
        "geo": geo_code,
        "geo_label": geo_label(geo_code),
        "scale": scale_mode,
        "frequency": trends_data.frequency,
        "fetched_at_utc": trends_data.fetched_at_utc,
        "dates": trends_data.dates,
        "is_partial": trends_data.is_partial,
        "series": series_map,
        "stats": stats_map,
        "sentiment_evidence": sentiment_evidence,
        "market": market_obj,
        "meta": {
            "rolling_window": rolling_window,
            "min_periods": min_periods,
            "source": source_str,
            "warnings": warnings,
        },
    }


def load_custom_query_specs(state_path: Path | None = None) -> list[dict[str, Any]]:
    """Load persisted on-demand custom query definitions from `data/state/custom_queries.json`."""
    path = Path(state_path) if state_path is not None else CUSTOM_QUERIES_PATH
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not parse %s: %s", path, exc)
        return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict) and item.get("keywords")]
    if isinstance(data, dict) and isinstance(data.get("queries"), list):
        return [item for item in data["queries"] if isinstance(item, dict) and item.get("keywords")]
    return []


def save_custom_query_specs(
    specs: list[dict[str, Any]],
    state_path: Path | None = None,
) -> Path:
    """Persist custom query definitions to `data/state/custom_queries.json`."""
    path = Path(state_path) if state_path is not None else CUSTOM_QUERIES_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(specs, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return path


def upsert_custom_query_spec(
    extra_query: dict[str, Any],
    state_path: Path | None = None,
    persist: bool = True,
) -> list[dict[str, Any]]:
    """Validate and upsert a custom query spec into `custom_queries.json`."""
    kw_list = parse_keywords(extra_query["keywords"])
    tf = validate_timeframe(extra_query.get("timeframe", "today 5-y"))
    geo_code = validate_geo(extra_query.get("geo", ""))
    scale_mode = validate_scale(extra_query.get("scale", "independent"))
    symbol = validate_ticker(extra_query.get("ticker", ""))
    title = (extra_query.get("title") or "").strip() or " vs ".join(kw_list)
    qid = (extra_query.get("id") or "").strip() or slugify(f"custom_{title}")
    desc = (extra_query.get("description") or "").strip() or (
        f"Custom on-demand query: {', '.join(kw_list)}"
        + (f" vs {symbol}" if symbol else "")
    )

    spec = {
        "id": qid,
        "title": title,
        "description": desc,
        "keywords": kw_list,
        "timeframe": tf,
        "geo": geo_code,
        "scale": scale_mode,
        "ticker": symbol,
        "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    specs = load_custom_query_specs(state_path=state_path)
    specs = [item for item in specs if item.get("id") != qid]
    specs.insert(0, spec)
    if persist:
        save_custom_query_specs(specs, state_path=state_path)
    return specs


def build_presets_payload(
    refresh: bool = False,
    include_sentiment: bool = True,
    extra_query: dict[str, Any] | None = None,
    persist_extra: bool = True,
    output_path: Path | None = None,
    state_path: Path | None = None,
    trends_client: GoogleTrendsClient | None = None,
    market_loader: YahooMarketLoader | None = None,
    sentiment_client: GoogleNewsSentimentClient | None = None,
) -> dict[str, Any]:
    """Build and save `data/processed/presets_payload.json` for all flagship + custom queries."""
    t_client = trends_client or GoogleTrendsClient()
    m_loader = market_loader or YahooMarketLoader()
    s_client = sentiment_client or GoogleNewsSentimentClient()

    if extra_query is not None:
        custom_specs = upsert_custom_query_spec(
            extra_query=extra_query,
            state_path=state_path,
            persist=persist_extra,
        )
    else:
        custom_specs = load_custom_query_specs(state_path=state_path)

    presets_results: list[dict[str, Any]] = []
    for preset in FLAGSHIP_PRESETS:
        logger.info(
            "Building preset '%s' (%s, tf=%s, geo=%s, ticker=%s, sentiment=%s)",
            preset["id"],
            preset["keywords"],
            preset["timeframe"],
            preset["geo"] or "Worldwide",
            preset.get("ticker", ""),
            include_sentiment,
        )
        res = run_query(
            keywords=preset["keywords"],
            timeframe=preset["timeframe"],
            geo=preset["geo"],
            scale=preset["scale"],
            ticker=preset.get("ticker", ""),
            refresh=refresh,
            include_sentiment=include_sentiment,
            query_id=preset["id"],
            title=preset["title"],
            description=preset["description"],
            trends_client=t_client,
            market_loader=m_loader,
            sentiment_client=s_client,
        )
        presets_results.append(res)

    custom_results: list[dict[str, Any]] = []
    for spec in custom_specs:
        logger.info("Building custom query '%s' (%s)", spec.get("id"), spec.get("keywords"))
        res = run_query(
            keywords=spec["keywords"],
            timeframe=spec.get("timeframe", "today 5-y"),
            geo=spec.get("geo", ""),
            scale=spec.get("scale", "independent"),
            ticker=spec.get("ticker", ""),
            refresh=refresh,
            include_sentiment=include_sentiment,
            query_id=spec.get("id"),
            title=spec.get("title"),
            description=spec.get("description"),
            trends_client=t_client,
            market_loader=m_loader,
            sentiment_client=s_client,
        )
        custom_results.append(res)

    payload: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo": REPO_SLUG,
        "default_preset_id": DEFAULT_PRESET_ID,
        "timeframes": SUPPORTED_TIMEFRAMES,
        "geos": SUPPORTED_GEOS,
        "quick_tickers": QUICK_TICKERS,
        "presets": presets_results,
        "custom_queries": custom_results,
    }

    dest = Path(output_path) if output_path is not None else PRESETS_PAYLOAD_PATH
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return payload


def format_csv(result: dict[str, Any]) -> str:
    """Serialize a `QueryResult` dict to RFC-4180 CSV text."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")

    keywords = result.get("keywords") or []
    dates = result.get("dates") or []
    is_partial = result.get("is_partial") or []
    series_map = result.get("series") or {}
    market = result.get("market")

    headers = ["date", "is_partial"]
    for kw in keywords:
        headers.extend(
            [
                f"{kw}__raw",
                f"{kw}__ma_4",
                f"{kw}__z_rolling",
                f"{kw}__z_pit",
                f"{kw}__pct_pit",
                f"{kw}__sentiment",
                f"{kw}__article_count",
            ]
        )
    if market:
        ticker = market.get("ticker", "market")
        headers.extend([f"{ticker}__close", f"{ticker}__indexed_100"])

    writer.writerow(headers)

    for idx, dt in enumerate(dates):
        row: list[Any] = [
            dt,
            "true" if (idx < len(is_partial) and is_partial[idx]) else "false",
        ]
        for kw in keywords:
            s = series_map.get(kw) or {}
            for field in (
                "raw",
                "ma_4",
                "z_rolling",
                "z_pit",
                "pct_pit",
                "sentiment",
                "article_count",
            ):
                arr = s.get(field) or []
                val = arr[idx] if idx < len(arr) else None
                row.append("" if val is None else val)
        if market:
            closes = market.get("close") or []
            idx100 = market.get("indexed_100") or []
            c_val = closes[idx] if idx < len(closes) else None
            i_val = idx100[idx] if idx < len(idx100) else None
            row.append("" if c_val is None else c_val)
            row.append("" if i_val is None else i_val)
        writer.writerow(row)

    return buf.getvalue()
