"""Comprehensive test suite for Project Google Trend: causality, edge cases, API, CSV, and builder."""

from __future__ import annotations

import csv
import io
import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from google_trends.analytics import (
    classify_regime,
    compute_keyword_analytics,
    compute_market_correlations,
)
from google_trends.config import VERSION
from google_trends.dashboard_builder import (
    build_dashboard,
    inject_payload_into_html,
    serialize_safe_json_for_script,
)
from google_trends.market_loader import RawMarketHistory, align_market_to_trends
from google_trends.pipeline import format_csv, run_query
from google_trends.sentiment import (
    NewsHeadline,
    SentimentClientError,
    align_sentiment_to_bars,
    classify_sentiment,
    score_headline,
    select_evidence_headlines,
)
from google_trends.server import create_app
from google_trends.trends_client import (
    TrendsClientError,
    TrendsSeriesPayload,
    parse_trends_json,
    strip_xssi_prefix,
)


def _make_weekly_dates(n: int, start: date = date(2021, 1, 3)) -> list[str]:
    return [(start + timedelta(days=7 * i)).isoformat() for i in range(n)]


# ---------------------------------------------------------------------------
# 1. Zero-look-ahead end-truncation causality tests (<= 1e-12)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cutoff", [20, 45, 80, 140])
def test_keyword_analytics_zero_lookahead_end_truncation(cutoff: int) -> None:
    rng = np.random.default_rng(42)
    n = 180
    dates = _make_weekly_dates(n)
    raw = np.clip(rng.normal(loc=35.0, scale=22.0, size=n), 0.0, 100.0).tolist()
    # Inject a big shock strictly AFTER cutoff to ensure future data cannot leak backward
    for i in range(cutoff + 1, n):
        raw[i] = 100.0 if (i % 2 == 0) else 0.0

    full_series, _, win_full, min_full = compute_keyword_analytics(
        raw, dates, frequency="weekly", timeframe="today 5-y"
    )
    trunc_series, _, win_trunc, min_trunc = compute_keyword_analytics(
        raw[: cutoff + 1], dates[: cutoff + 1], frequency="weekly", timeframe="today 5-y"
    )

    assert win_full == win_trunc == 52
    assert min_full == min_trunc == 12

    causal_fields = ("ma_4", "z_rolling", "z_pit", "pct_pit", "mom_4", "mom_13")
    for field in causal_fields:
        for t in range(cutoff + 1):
            a = full_series[field][t]
            b = trunc_series[field][t]
            assert (a is None) == (b is None), f"Null mismatch at {field}[{t}]"
            if a is not None and b is not None:
                assert abs(a - b) <= 1e-12, f"Look-ahead drift at {field}[{t}]: {a} vs {b}"


@pytest.mark.parametrize("cutoff", [18, 40, 95])
def test_rolling_corr_zero_lookahead_end_truncation(cutoff: int) -> None:
    rng = np.random.default_rng(123)
    n = 150
    trend = np.clip(50.0 + np.cumsum(rng.normal(0, 4, size=n)), 0, 100).tolist()
    market = (100.0 * np.exp(np.cumsum(rng.normal(0.002, 0.03, size=n)))).tolist()

    # Extreme perturbation strictly after cutoff
    for i in range(cutoff + 1, n):
        trend[i] = 100.0
        market[i] = 10000.0 * (i - cutoff)

    full_corr = compute_market_correlations(trend, market)["rolling_corr_26"]
    trunc_corr = compute_market_correlations(trend[: cutoff + 1], market[: cutoff + 1])[
        "rolling_corr_26"
    ]

    for t in range(cutoff + 1):
        a = full_corr[t]
        b = trunc_corr[t]
        assert (a is None) == (b is None), f"Null mismatch at rolling_corr_26[{t}]"
        if a is not None and b is not None:
            assert abs(a - b) <= 1e-12, f"Look-ahead drift at rolling_corr_26[{t}]: {a} vs {b}"


def test_market_alignment_is_strictly_backward_causal() -> None:
    trend_dates = ["2024-01-07", "2024-01-14", "2024-01-21"]
    history = RawMarketHistory(
        ticker="SPY",
        name="SPDR S&P 500 ETF",
        currency="USD",
        fetched_at_utc="2024-01-25T00:00:00Z",
        dates=["2024-01-05", "2024-01-08", "2024-01-12", "2024-01-19", "2024-01-22"],
        closes=[470.0, 999.0, 476.0, 482.0, 5000.0],
    )
    aligned = align_market_to_trends(trend_dates, history)
    # 2024-01-07 (Sun) MUST pick 2024-01-05 (Fri = 470.0), NEVER 2024-01-08 (Mon = 999.0)!
    # 2024-01-21 (Sun) MUST pick 2024-01-19 (Fri = 482.0), NEVER 2024-01-22 (Mon = 5000.0)!
    assert aligned["close"] == [470.0, 476.0, 482.0]
    assert aligned["indexed_100"][0] == pytest.approx(100.0)
    assert aligned["latest"] == pytest.approx(482.0)


# ---------------------------------------------------------------------------
# 2. Sparse / zero-variance edge cases (e.g. "Memory Supercycle")
# ---------------------------------------------------------------------------


def test_sparse_and_zero_variance_series_safe_finiteness() -> None:
    dates = _make_weekly_dates(60)
    # First 45 bars all zeros, then sudden breakout to 100
    raw = [0.0] * 45 + [0.5, 2.0, 8.0, 15.0, 30.0, 60.0, 100.0, 80.0, 50.0, 25.0, 10.0, 5.0, 2.0, 1.0, 0.0]

    series, stats, _, _ = compute_keyword_analytics(
        raw, dates, frequency="weekly", timeframe="today 5-y"
    )

    # During all-zero stretch after min_periods=12, z_rolling and z_pit must be 0.0 (not NaN/Inf)
    for t in range(11, 45):
        assert series["z_rolling"][t] == 0.0
        assert series["z_pit"][t] == 0.0
        assert series["pct_pit"][t] == pytest.approx(100.0)

    # All outputs strictly JSON-serializable without NaN/Inf
    json.dumps({"series": series, "stats": stats}, allow_nan=False)

    assert stats["peak"] == 100.0
    assert stats["peak_date"] == dates[51]
    assert stats["nonzero_pct"] == pytest.approx(100.0 * 14 / 60)

    # Rolling correlation against market during flat all-zero stretch must also be finite (0.0)
    market = [100.0 + i for i in range(60)]
    corr = compute_market_correlations(raw, market)
    for t in range(9, 45):
        assert corr["rolling_corr_26"][t] == 0.0
    json.dumps(corr, allow_nan=False)


def test_all_zero_series_produces_no_nan_or_inf() -> None:
    dates = _make_weekly_dates(30)
    raw = [0.0] * 30
    series, stats, _, _ = compute_keyword_analytics(raw, dates, frequency="weekly", timeframe="today 12-m")
    assert stats["latest"] == 0.0
    assert stats["peak"] == 0.0
    assert stats["pct_of_peak"] == 0.0
    assert stats["z_rolling_latest"] == 0.0
    assert stats["regime"] == "Neutral"
    json.dumps({"series": series, "stats": stats}, allow_nan=False)


# ---------------------------------------------------------------------------
# 3. Regime classification boundary tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("z", "expected"),
    [
        (None, "Insufficient"),
        (float("nan"), "Insufficient"),
        (float("inf"), "Insufficient"),
        (2.0, "Breakout"),
        (3.5, "Breakout"),
        (1.9999, "Elevated"),
        (1.25, "Elevated"),
        (1.2499, "Neutral"),
        (0.0, "Neutral"),
        (-0.9999, "Neutral"),
        (-1.0, "Cool"),
        (-2.5, "Cool"),
    ],
)
def test_classify_regime_boundaries(z: float | None, expected: str) -> None:
    assert classify_regime(z) == expected


# ---------------------------------------------------------------------------
# 4. Lead/lag correlation sign & synthetic wave verification
# ---------------------------------------------------------------------------


def test_lead_lag_positive_lag_when_trend_leads_market_by_2_bars() -> None:
    n = 120
    t = np.arange(n, dtype=np.float64)
    # Trend moves at t; Market follows 2 bars LATER (market[t] = trend[t - 2])
    # Therefore Trend leads Market by +2 bars => market[t + 2] == trend[t] => best_lag == +2
    trend = (50.0 + 40.0 * np.sin(2.0 * np.pi * t / 24.0)).tolist()
    market = (100.0 + 25.0 * np.sin(2.0 * np.pi * (t - 2.0) / 24.0)).tolist()

    corr = compute_market_correlations(trend, market)
    assert corr["best_lag"] == 2
    assert corr["best_lag_corr"] == pytest.approx(1.0, abs=1e-12)

    lag_map = {item["lag"]: item["corr"] for item in corr["lead_lag"]}
    assert lag_map[2] == pytest.approx(1.0, abs=1e-12)
    assert lag_map[2] > lag_map[0]
    assert lag_map[2] > lag_map[-2]


def test_lead_lag_negative_lag_when_market_leads_trend_by_4_bars() -> None:
    n = 120
    t = np.arange(n, dtype=np.float64)
    # Market leads Trend by 4 bars: trend[t] = market[t - 4] => trend[t] matches market[t - 4] => lag == -4
    market = (100.0 + 20.0 * np.sin(2.0 * np.pi * t / 30.0)).tolist()
    trend = (50.0 + 35.0 * np.sin(2.0 * np.pi * (t - 4.0) / 30.0)).tolist()

    corr = compute_market_correlations(trend, market)
    assert corr["best_lag"] == -4
    assert corr["best_lag_corr"] == pytest.approx(1.0, abs=1e-12)


# ---------------------------------------------------------------------------
# 5. XSSI prefix parsing test
# ---------------------------------------------------------------------------


def test_xssi_prefix_stripping() -> None:
    raw = ")]}',\n{\"widgets\": [{\"id\": \"TIMESERIES\"}]}"
    assert strip_xssi_prefix(raw).startswith("{")
    parsed = parse_trends_json(raw)
    assert parsed["widgets"][0]["id"] == "TIMESERIES"


# ---------------------------------------------------------------------------
# 6. FastAPI endpoints, CSV export, and Dashboard builder injection tests
# ---------------------------------------------------------------------------


class _FakeTrendsClient:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def fetch(
        self,
        keywords: list[str] | str,
        timeframe: str = "today 5-y",
        geo: str = "",
        scale: str = "independent",
        refresh: bool = False,
    ) -> TrendsSeriesPayload:
        if self.fail:
            raise TrendsClientError("Simulated upstream 429 rate limit")
        kws = [k.strip() for k in keywords.split(",")] if isinstance(keywords, str) else list(keywords)
        n = 40
        dates = _make_weekly_dates(n)
        values = {
            kw: [float((i * (idx + 3)) % 101) for i in range(n)]
            for idx, kw in enumerate(kws)
        }
        return TrendsSeriesPayload(
            keywords=kws,
            timeframe=timeframe,
            geo=geo,
            scale=scale,
            frequency="weekly",
            fetched_at_utc="2026-12-15T03:20:00Z",
            dates=dates,
            is_partial=[False] * (n - 1) + [True],
            values=values,
            warnings=[],
        )


class _FakeMarketLoader:
    def fetch_history(self, ticker: str, refresh: bool = False) -> RawMarketHistory:
        n = 300
        start = date(2020, 12, 1)
        dates = [(start + timedelta(days=i)).isoformat() for i in range(n)]
        closes = [100.0 + 0.25 * i for i in range(n)]
        return RawMarketHistory(
            ticker=ticker.upper(),
            name=f"{ticker.upper()} Mock Corp",
            currency="USD",
            fetched_at_utc="2026-12-15T03:20:00Z",
            dates=dates,
            closes=closes,
        )


class _FakeSentimentClient:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def fetch_scored_headlines(
        self,
        keyword: str,
        start_date: str,
        end_date: str,
        timeframe: str = "today 5-y",
        refresh: bool = False,
    ) -> list[NewsHeadline]:
        if self.fail:
            raise SentimentClientError("Simulated Google News RSS timeout")
        start = date.fromisoformat(start_date)
        rows = [
            (start + timedelta(days=14), f"Strong Demand Sparks {keyword} Boom", "Reuters"),
            (start + timedelta(days=70), f"{keyword} Is Back in Motion With Record Torque", "Yahoo Finance"),
            (start + timedelta(days=180), f"Cracks Emerge in {keyword} After Threats to Demand", "Bloomberg"),
            (start + timedelta(days=240), f"Is {keyword} Peak Near? Analysts Warn of Bust", "WSJ"),
        ]
        out: list[NewsHeadline] = []
        for dt_obj, title, pub in rows:
            sc = score_headline(title, keyword=keyword)
            out.append(
                NewsHeadline(
                    date=dt_obj.isoformat(),
                    title=title,
                    publisher=pub,
                    url="https://news.google.com/articles/mock",
                    score=sc,
                    label=classify_sentiment(sc),
                )
            )
        return out


def test_fastapi_endpoints_and_validation(tmp_path: Path) -> None:
    presets_path = tmp_path / "presets_payload.json"
    sample_result = run_query(
        keywords=["Recession", "Memory Supercycle"],
        timeframe="today 5-y",
        geo="",
        scale="independent",
        ticker="SOXX",
        trends_client=_FakeTrendsClient(),  # type: ignore[arg-type]
        market_loader=_FakeMarketLoader(),  # type: ignore[arg-type]
        sentiment_client=_FakeSentimentClient(),  # type: ignore[arg-type]
    )
    presets_payload = {
        "generated_at_utc": "2026-12-15T03:25:00Z",
        "repo": "msmwong/project-google-trend",
        "default_preset_id": sample_result["id"],
        "timeframes": [],
        "geos": [],
        "quick_tickers": ["SPY", "SOXX"],
        "presets": [sample_result],
        "custom_queries": [],
    }
    presets_path.write_text(json.dumps(presets_payload, allow_nan=False), encoding="utf-8")

    app = create_app(
        trends_client=_FakeTrendsClient(),  # type: ignore[arg-type]
        market_loader=_FakeMarketLoader(),  # type: ignore[arg-type]
        sentiment_client=_FakeSentimentClient(),  # type: ignore[arg-type]
        presets_path=presets_path,
        template_path=tmp_path / "missing_template.html",
        dist_dir=tmp_path / "dist",
    )
    client = TestClient(app)

    # /api/health
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    health_data = r_health.json()
    assert health_data["status"] == "ok"
    assert health_data["mode"] == "live"
    assert health_data["version"] == VERSION

    # /api/presets
    r_presets = client.get("/api/presets")
    assert r_presets.status_code == 200
    assert len(r_presets.json()["presets"]) == 1

    # /api/trends (sentiment=true default)
    r_trends = client.get(
        "/api/trends",
        params={
            "keywords": "Recession, Memory Supercycle",
            "timeframe": "today 5-y",
            "geo": "US",
            "scale": "independent",
            "ticker": "MU",
            "sentiment": "true",
        },
    )
    assert r_trends.status_code == 200
    body = r_trends.json()
    assert body["keywords"] == ["Recession", "Memory Supercycle"]
    assert body["geo"] == "US"
    assert body["geo_label"] == "United States"
    assert body["market"]["ticker"] == "MU"
    assert "Recession" in body["market"]["correlations"]
    assert "Memory Supercycle" in body["series"]
    assert "sentiment" in body["series"]["Memory Supercycle"]
    assert "sentiment_raw" in body["series"]["Memory Supercycle"]
    assert "article_count" in body["series"]["Memory Supercycle"]
    assert body["stats"]["Memory Supercycle"]["sentiment_total_articles"] == 4
    assert body["stats"]["Memory Supercycle"]["sentiment_latest"] is not None
    assert len(body["sentiment_evidence"]["Memory Supercycle"]["headlines"]) == 4

    # /api/trends with sentiment=false
    r_nosent = client.get(
        "/api/trends",
        params={"keywords": "Recession", "sentiment": "false"},
    )
    assert r_nosent.status_code == 200
    nosent_body = r_nosent.json()
    assert nosent_body["stats"]["Recession"]["sentiment_label"] == "No Data"
    assert nosent_body["stats"]["Recession"]["sentiment_total_articles"] == 0

    # Graceful degradation when sentiment RSS fails (still returns 200 + warning)
    degraded_app = create_app(
        trends_client=_FakeTrendsClient(),  # type: ignore[arg-type]
        market_loader=_FakeMarketLoader(),  # type: ignore[arg-type]
        sentiment_client=_FakeSentimentClient(fail=True),  # type: ignore[arg-type]
        presets_path=presets_path,
    )
    r_deg = TestClient(degraded_app).get("/api/trends", params={"keywords": "Recession"})
    assert r_deg.status_code == 200
    deg_body = r_deg.json()
    assert deg_body["stats"]["Recession"]["sentiment_label"] == "No Data"
    assert any("sentiment unavailable" in w.lower() for w in deg_body["meta"]["warnings"])

    # /api/export.csv
    r_csv = client.get(
        "/api/export.csv",
        params={"keywords": "Recession", "ticker": "SPY", "sentiment": "true"},
    )
    assert r_csv.status_code == 200
    assert "text/csv" in r_csv.headers["content-type"]
    rows = list(csv.reader(io.StringIO(r_csv.text)))
    assert rows[0][0] == "date"
    assert "Recession__raw" in rows[0]
    assert "Recession__sentiment" in rows[0]
    assert "Recession__article_count" in rows[0]
    assert "SPY__close" in rows[0]
    assert len(rows) == 41  # header + 40 bars

    # Validation error -> 400
    r_bad_tf = client.get("/api/trends", params={"keywords": "Recession", "timeframe": "bad-tf"})
    assert r_bad_tf.status_code == 400
    r_too_many = client.get("/api/trends", params={"keywords": "a,b,c,d,e,f"})
    assert r_too_many.status_code == 400
    r_bad_geo = client.get("/api/trends", params={"keywords": "Recession", "geo": "USA"})
    assert r_bad_geo.status_code == 400

    # Upstream error -> 502
    fail_app = create_app(
        trends_client=_FakeTrendsClient(fail=True),  # type: ignore[arg-type]
        market_loader=_FakeMarketLoader(),  # type: ignore[arg-type]
        sentiment_client=_FakeSentimentClient(),  # type: ignore[arg-type]
        presets_path=presets_path,
    )
    r_fail = TestClient(fail_app).get("/api/trends", params={"keywords": "Recession"})
    assert r_fail.status_code == 502

    # Root HTML serves embedded presets payload
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert 'id="presets-payload"' in r_root.text
    assert "Memory Supercycle" in r_root.text


def test_csv_format_and_dashboard_builder_injection(tmp_path: Path) -> None:
    result = run_query(
        keywords=["Recession"],
        timeframe="today 5-y",
        ticker="SPY",
        trends_client=_FakeTrendsClient(),  # type: ignore[arg-type]
        market_loader=_FakeMarketLoader(),  # type: ignore[arg-type]
        sentiment_client=_FakeSentimentClient(),  # type: ignore[arg-type]
    )
    csv_text = format_csv(result)
    parsed_rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(parsed_rows) == len(result["dates"])
    assert parsed_rows[-1]["is_partial"] == "true"
    assert "Recession__sentiment" in parsed_rows[0]
    assert "Recession__article_count" in parsed_rows[0]

    # Test script-tag escaping against XSS closing tags
    tricky_payload: dict[str, Any] = {
        "generated_at_utc": "2026-12-15T03:25:00Z",
        "note": "</script><script>alert(1)</script><!--comment-->",
        "presets": [result],
        "custom_queries": [],
    }
    safe = serialize_safe_json_for_script(tricky_payload)
    assert "</script>" not in safe
    assert "<!--" not in safe
    assert json.loads(safe)["note"] == tricky_payload["note"]

    tpl = tmp_path / "dashboard.html"
    tpl.write_text(
        '<html><body><script id="presets-payload" type="application/json">__PRESETS_PAYLOAD_JSON__</script></body></html>',
        encoding="utf-8",
    )
    dist_dir = tmp_path / "dist"
    main_html, index_html = build_dashboard(
        payload=tricky_payload,
        template_path=tpl,
        dist_dir=dist_dir,
    )
    assert main_html.exists() and index_html.exists()
    content = index_html.read_text(encoding="utf-8")
    assert main_html.read_text(encoding="utf-8") == content
    assert "__PRESETS_PAYLOAD_JSON__" not in content
    assert "<\\/script>" in content

    # Also verify alt placeholder token
    alt_html = inject_payload_into_html(
        '<script id="presets-payload">/*__PRESETS_PAYLOAD_JSON__*/</script>',
        {"ok": True},
    )
    assert '{"ok":true}' in alt_html


def test_dashboard_injection_scoped_and_apostrophe_safe() -> None:
    """Regression test for CRITICAL-1: payload is injected only inside #presets-payload and apostrophes never corrupt JS."""
    from google_trends.config import DASHBOARD_TEMPLATE_PATH

    template_html = DASHBOARD_TEMPLATE_PATH.read_text(encoding="utf-8")
    payload: dict[str, Any] = {
        "generated_at_utc": "2026-12-15T03:35:00Z",
        "repo": "msmwong/project-google-trend",
        "default_preset_id": "apostrophe_case",
        "presets": [
            {
                "id": "apostrophe_case",
                "title": "McDonald's & Nvidia's Blackwell",
                "keywords": ["McDonald's", "Nvidia's Blackwell"],
            }
        ],
        "custom_queries": [],
    }
    rendered = inject_payload_into_html(template_html, payload)
    marker = "McDonald's & Nvidia's Blackwell"
    # Payload must be injected exactly once (inside <script id="presets-payload">), never duplicated into JS code.
    assert rendered.count(marker) == 1
    assert "__PRESETS_PAYLOAD_JSON__" not in rendered
    assert "raw === '{" not in rendered


# ---------------------------------------------------------------------------
# 7. Contextual News Sentiment (Phase 2) unit & zero-look-ahead causality tests
# ---------------------------------------------------------------------------


def test_sentiment_score_headline_masking_and_real_headlines() -> None:
    # Target keyword masking: intrinsic word ("Recession" or "AI bubble") should NOT bias neutral context
    assert score_headline("Economists discuss the Recession in 2026", keyword="Recession") == 0.0
    assert score_headline("An overview of the AI bubble debate", keyword="AI bubble") == 0.0

    # Real 1H 2026 bullish Memory Supercycle headlines
    h1_bull_1 = score_headline(
        "The Memory Supercycle Is Back in Motion — and Samsung and SK Hynix May Be the Stocks With the Most Torque",
        keyword="Memory Supercycle",
    )
    h1_bull_2 = score_headline(
        "Memory Mania: How a Once-in-Four-Decades Shortage Is Fueling a Memory Boom",
        keyword="Memory Supercycle",
    )
    h1_bull_3 = score_headline(
        "Samsung's operating profit forecast triples to $14 billion, fueled by memory supercycle",
        keyword="Memory Supercycle",
    )
    assert h1_bull_1 >= 30.0
    assert h1_bull_2 >= 30.0
    assert h1_bull_3 >= 30.0

    # Real Late 2026 bearish / skeptical Memory Supercycle headlines
    q4_bear_1 = score_headline(
        "Cracks Emerge in Memory Supercycle After Threats to AI Demand",
        keyword="Memory Supercycle",
    )
    q4_bear_2 = score_headline(
        "Memory supercycle boom could become supercycle bust",
        keyword="Memory Supercycle",
    )
    q4_bear_3 = score_headline(
        "Is the Memory Supercycle Peak Near for Micron and SK Hynix?",
        keyword="Memory Supercycle",
    )
    assert q4_bear_1 <= -30.0
    assert q4_bear_2 <= -30.0
    assert q4_bear_3 <= -30.0

    # Recession context: relief/negation vs alarm
    rec_relief = score_headline("The U.S. Isn't in a Recession", keyword="Recession")
    rec_no_guar = score_headline("Why oil price spikes no longer guarantee a recession", keyword="Recession")
    rec_alarm = score_headline("Recession Risk Is Rising. Here's When to Worry.", keyword="Recession")
    assert rec_relief > 20.0
    assert rec_no_guar > 20.0
    assert rec_alarm < -40.0

    # Negation flipping unigram polarity
    pos_plain = score_headline("Demand is strong for memory chips", keyword="Memory Supercycle")
    neg_flipped = score_headline("Demand is not strong for memory chips", keyword="Memory Supercycle")
    assert pos_plain > 0.0
    assert neg_flipped < 0.0


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (None, "No Data"),
        (float("nan"), "No Data"),
        (30.0, "Bullish"),
        (85.0, "Bullish"),
        (29.9, "Positive"),
        (10.0, "Positive"),
        (9.9, "Neutral"),
        (0.0, "Neutral"),
        (-9.9, "Neutral"),
        (-10.0, "Negative"),
        (-29.9, "Negative"),
        (-30.0, "Bearish"),
        (-90.0, "Bearish"),
    ],
)
def test_classify_sentiment_boundaries(score: float | None, expected: str) -> None:
    assert classify_sentiment(score) == expected


@pytest.mark.parametrize("cutoff", [15, 35, 70, 110])
def test_align_sentiment_zero_lookahead_end_truncation(cutoff: int) -> None:
    n = 140
    dates = _make_weekly_dates(n)
    rng = np.random.default_rng(77)

    # Generate realistic dated articles throughout the entire window
    articles: list[dict[str, Any]] = []
    for i in range(0, n, 2):
        bar_start = date.fromisoformat(dates[i])
        art_dt = (bar_start + timedelta(days=int(rng.integers(0, 7)))).isoformat()
        sc = float(rng.uniform(-80.0, 80.0))
        articles.append(
            {
                "date": art_dt,
                "title": f"Article {i}",
                "publisher": "MockWire",
                "url": f"https://example.com/{i}",
                "score": sc,
                "label": classify_sentiment(sc),
            }
        )

    # Inject extreme shock articles strictly AFTER bar_end_date[cutoff]
    cutoff_end = date.fromisoformat(dates[cutoff]) + timedelta(days=6)
    future_articles = list(articles)
    for k in range(1, 25):
        future_articles.append(
            {
                "date": (cutoff_end + timedelta(days=k)).isoformat(),
                "title": f"Future Shock {k}",
                "publisher": "ShockWire",
                "url": f"https://example.com/shock/{k}",
                "score": -100.0,
                "label": "Bearish",
            }
        )

    full_al = align_sentiment_to_bars(future_articles, dates, frequency="weekly")
    trunc_al = align_sentiment_to_bars(future_articles, dates[: cutoff + 1], frequency="weekly")

    for t in range(cutoff + 1):
        assert full_al["article_count"][t] == trunc_al["article_count"][t]
        for field in ("sentiment_raw", "sentiment"):
            a = full_al[field][t]
            b = trunc_al[field][t]
            assert (a is None) == (b is None), f"Null mismatch at {field}[{t}]"
            if a is not None and b is not None:
                assert abs(a - b) <= 1e-12, f"Sentiment look-ahead drift at {field}[{t}]: {a} vs {b}"


def test_select_evidence_headlines_buckets_and_dedup() -> None:
    arts = [
        {"date": "2026-12-09", "title": "Cracks Emerge in Memory Supercycle", "publisher": "Bloomberg", "url": "u1", "score": -85.0, "label": "Bearish"},
        {"date": "2026-12-09", "title": "Cracks Emerge in Memory Supercycle!", "publisher": "Bloomberg", "url": "u1b", "score": -85.0, "label": "Bearish"},
        {"date": "2026-06-20", "title": "Micron Confirmed The Memory Supercycle", "publisher": "Seeking Alpha", "url": "u2", "score": 65.0, "label": "Bullish"},
        {"date": "2026-01-21", "title": "Memory Supercycle Set To Run Through 2028", "publisher": "Blocks & Files", "url": "u3", "score": 72.0, "label": "Bullish"},
    ]
    curated = select_evidence_headlines(arts, peak_date="2026-06-21", max_items=24)
    # Duplicate headline on same date must be deduplicated
    assert len(curated) == 3
    # Sorted descending by date
    assert [h["date"] for h in curated] == ["2026-12-09", "2026-06-20", "2026-01-21"]
    assert all("bucket" in h for h in curated)


