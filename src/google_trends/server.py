"""FastAPI live backend serving the interactive dashboard, live trends API, and CSV export."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response

from google_trends.config import (
    DASHBOARD_TEMPLATE_PATH,
    DIST_DIR,
    PRESETS_PAYLOAD_PATH,
    VERSION,
    slugify,
)
from google_trends.dashboard_builder import render_dashboard_html
from google_trends.market_loader import YahooMarketLoader
from google_trends.pipeline import format_csv, run_query
from google_trends.sentiment import GoogleNewsSentimentClient
from google_trends.trends_client import GoogleTrendsClient, TrendsClientError


def create_app(
    trends_client: GoogleTrendsClient | None = None,
    market_loader: YahooMarketLoader | None = None,
    sentiment_client: GoogleNewsSentimentClient | None = None,
    presets_path: Path | None = None,
    template_path: Path | None = None,
    dist_dir: Path | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Project Google Trend API",
        version=VERSION,
        description=(
            "Live Google Trends time-series API with Yahoo Finance overlays, "
            "contextual news sentiment, and strictly causal quantitative analytics."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    t_client = trends_client or GoogleTrendsClient()
    m_loader = market_loader or YahooMarketLoader()
    s_client = sentiment_client or GoogleNewsSentimentClient()
    resolved_presets = Path(presets_path) if presets_path is not None else PRESETS_PAYLOAD_PATH
    resolved_template = Path(template_path) if template_path is not None else DASHBOARD_TEMPLATE_PATH
    resolved_dist = Path(dist_dir) if dist_dir is not None else DIST_DIR

    @app.get("/", response_class=HTMLResponse)
    def root_dashboard() -> HTMLResponse:
        if resolved_presets.exists():
            html = render_dashboard_html(
                payload_path=resolved_presets,
                template_path=resolved_template,
            )
            return HTMLResponse(content=html)
        dist_index = resolved_dist / "index.html"
        if dist_index.exists():
            return HTMLResponse(content=dist_index.read_text(encoding="utf-8"))
        empty_payload: dict[str, Any] = {
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "repo": "msmwong/project-google-trend",
            "default_preset_id": "recession_vs_memory",
            "timeframes": [],
            "geos": [],
            "quick_tickers": [],
            "presets": [],
            "custom_queries": [],
        }
        return HTMLResponse(
            content=render_dashboard_html(
                payload=empty_payload,
                template_path=resolved_template,
            )
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "mode": "live",
            "version": VERSION,
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    @app.get("/api/presets")
    def get_presets() -> JSONResponse:
        if not resolved_presets.exists():
            raise HTTPException(
                status_code=404,
                detail="Presets payload not built yet. Run `gtrends-dash build-presets`.",
            )
        try:
            data = json.loads(resolved_presets.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to read presets payload: {exc}",
            ) from exc
        return JSONResponse(content=data)

    @app.get("/api/trends")
    def get_trends(
        keywords: str = Query(..., description="Comma-separated list of 1-5 keywords"),
        timeframe: str = Query("today 5-y", description="Google Trends timeframe"),
        geo: str = Query("", description="2-letter ISO country code or empty for Worldwide"),
        scale: str = Query("independent", description="'independent' or 'shared'"),
        ticker: str = Query("", description="Optional Yahoo Finance symbol (e.g. SPY, MU, SOXX)"),
        refresh: bool = Query(False, description="Bypass local disk cache and fetch live"),
        sentiment: bool = Query(True, description="Include contextual news sentiment overlay"),
    ) -> JSONResponse:
        try:
            result = run_query(
                keywords=keywords,
                timeframe=timeframe,
                geo=geo,
                scale=scale,
                ticker=ticker,
                refresh=refresh,
                include_sentiment=sentiment,
                trends_client=t_client,
                market_loader=m_loader,
                sentiment_client=s_client,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except TrendsClientError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return JSONResponse(content=result)

    @app.get("/api/export.csv")
    def export_csv(
        keywords: str = Query(..., description="Comma-separated list of 1-5 keywords"),
        timeframe: str = Query("today 5-y", description="Google Trends timeframe"),
        geo: str = Query("", description="2-letter ISO country code or empty for Worldwide"),
        scale: str = Query("independent", description="'independent' or 'shared'"),
        ticker: str = Query("", description="Optional Yahoo Finance symbol"),
        refresh: bool = Query(False, description="Bypass local disk cache and fetch live"),
        sentiment: bool = Query(True, description="Include contextual news sentiment columns"),
    ) -> Response:
        try:
            result = run_query(
                keywords=keywords,
                timeframe=timeframe,
                geo=geo,
                scale=scale,
                ticker=ticker,
                refresh=refresh,
                include_sentiment=sentiment,
                trends_client=t_client,
                market_loader=m_loader,
                sentiment_client=s_client,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except TrendsClientError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        csv_body = format_csv(result)
        fname = f"google_trends_{slugify('_'.join(result['keywords']))}.csv"
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    return app


app = create_app()
