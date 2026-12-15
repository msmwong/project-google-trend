"""Command-line interface (`gtrends-dash`) for Project Google Trend."""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
from pathlib import Path
from typing import Any

from google_trends.analytics import compute_keyword_analytics, compute_market_correlations
from google_trends.config import (
    FLAGSHIP_PRESETS,
    PRESETS_PAYLOAD_PATH,
    VERSION,
)
from google_trends.dashboard_builder import build_dashboard
from google_trends.pipeline import build_presets_payload, format_csv, run_query
from google_trends.sentiment import align_sentiment_to_bars


def _check_finite_recursive(obj: Any, path: str = "root") -> list[str]:
    issues: list[str] = []
    if isinstance(obj, float):
        if not math.isfinite(obj):
            issues.append(f"Non-finite float at {path}: {obj}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            issues.extend(_check_finite_recursive(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            issues.extend(_check_finite_recursive(v, f"{path}[{i}]"))
    return issues


def _audit_payload(payload_path: Path) -> int:
    if not payload_path.exists():
        print(f"[FAIL] Payload file does not exist: {payload_path}", file=sys.stderr)
        return 1

    try:
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[FAIL] Could not parse payload JSON: {exc}", file=sys.stderr)
        return 1

    errors: list[str] = []
    errors.extend(_check_finite_recursive(payload))

    required_top = [
        "generated_at_utc",
        "repo",
        "default_preset_id",
        "timeframes",
        "geos",
        "quick_tickers",
        "presets",
        "custom_queries",
    ]
    for key in required_top:
        if key not in payload:
            errors.append(f"Missing top-level key: {key}")

    presets = payload.get("presets") or []
    preset_ids = {p.get("id") for p in presets if isinstance(p, dict)}
    expected_ids = {p["id"] for p in FLAGSHIP_PRESETS}
    missing_presets = sorted(expected_ids - preset_ids)
    if missing_presets:
        errors.append(f"Missing flagship presets: {missing_presets}")

    # Validate each QueryResult and run end-truncation causality checks
    all_entries = list(presets) + list(payload.get("custom_queries") or [])
    for entry in all_entries:
        eid = entry.get("id", "<unknown>")
        dates = entry.get("dates") or []
        n = len(dates)
        if n < 10:
            errors.append(f"Entry '{eid}' has fewer than 10 dates ({n}).")
            continue

        tf = entry.get("timeframe", "today 5-y")
        freq = entry.get("frequency", "weekly")
        t0 = max(15, n // 2)
        sent_ev_map = entry.get("sentiment_evidence") or {}

        for kw in entry.get("keywords") or []:
            s = (entry.get("series") or {}).get(kw)
            st = (entry.get("stats") or {}).get(kw)
            if not s or not st:
                errors.append(f"Entry '{eid}' keyword '{kw}' missing series or stats.")
                continue

            raw = s.get("raw") or []
            if len(raw) != n:
                errors.append(f"Entry '{eid}' keyword '{kw}' length mismatch ({len(raw)} vs {n}).")
                continue

            # Sentiment schema & bounds checks
            for s_field in ("sentiment", "sentiment_raw", "article_count"):
                if s_field not in s:
                    errors.append(f"Entry '{eid}'/{kw} missing series.{s_field}.")
                elif len(s[s_field]) != n:
                    errors.append(
                        f"Entry '{eid}'/{kw} series.{s_field} length mismatch ({len(s[s_field])} vs {n})."
                    )
            for s_stat in (
                "sentiment_latest",
                "sentiment_label",
                "sentiment_at_peak",
                "sentiment_change_13p",
                "sentiment_total_articles",
            ):
                if s_stat not in st:
                    errors.append(f"Entry '{eid}'/{kw} missing stats.{s_stat}.")

            for idx, val in enumerate(s.get("sentiment") or []):
                if val is not None and (val < -100.0 - 1e-9 or val > 100.0 + 1e-9):
                    errors.append(f"Entry '{eid}'/{kw} sentiment[{idx}] out of [-100,100]: {val}")
                    break

            if kw not in sent_ev_map:
                errors.append(f"Entry '{eid}' missing sentiment_evidence['{kw}'].")
            else:
                ev = sent_ev_map[kw]
                ev_headlines = ev.get("headlines") or []
                if ev_headlines:
                    # Causality verification on curated headlines via align_sentiment_to_bars
                    full_al = align_sentiment_to_bars(ev_headlines, dates, frequency=freq)
                    trunc_al = align_sentiment_to_bars(ev_headlines, dates[: t0 + 1], frequency=freq)
                    for i in range(t0 + 1):
                        a, b = full_al["sentiment"][i], trunc_al["sentiment"][i]
                        if (a is None) != (b is None):
                            errors.append(
                                f"Sentiment causality null mismatch in '{eid}'/{kw}[{i}]: {a} vs {b}"
                            )
                            break
                        if a is not None and b is not None and abs(a - b) > 1e-12:
                            errors.append(
                                f"Sentiment causality drift in '{eid}'/{kw}[{i}]: |{a} - {b}| > 1e-12"
                            )
                            break

            # End-truncation causality verification on trends analytics
            trunc_series, _, _, _ = compute_keyword_analytics(
                raw[: t0 + 1],
                dates[: t0 + 1],
                frequency=freq,
                timeframe=tf,
            )
            for field in ("ma_4", "z_rolling", "z_pit", "pct_pit", "mom_4", "mom_13"):
                full_arr = s.get(field) or []
                trunc_arr = trunc_series[field]
                for i in range(t0 + 1):
                    a, b = full_arr[i], trunc_arr[i]
                    if (a is None) != (b is None):
                        errors.append(
                            f"Causality null mismatch in '{eid}'/{kw}.{field}[{i}]: {a} vs {b}"
                        )
                        break
                    if a is not None and b is not None and abs(a - b) > 1e-12:
                        errors.append(
                            f"Causality drift in '{eid}'/{kw}.{field}[{i}]: |{a} - {b}| > 1e-12"
                        )
                        break

        # Rolling market correlation causality verification
        market = entry.get("market")
        if market and market.get("close"):
            m_close = market["close"]
            for kw in entry.get("keywords") or []:
                raw = (entry.get("series") or {}).get(kw, {}).get("raw") or []
                full_rc = (
                    (market.get("correlations") or {})
                    .get(kw, {})
                    .get("rolling_corr_26")
                    or []
                )
                trunc_corr = compute_market_correlations(raw[: t0 + 1], m_close[: t0 + 1])
                trunc_rc = trunc_corr["rolling_corr_26"]
                for i in range(min(t0 + 1, len(full_rc), len(trunc_rc))):
                    a, b = full_rc[i], trunc_rc[i]
                    if (a is None) != (b is None):
                        errors.append(
                            f"Market corr null mismatch in '{eid}'/{kw}[{i}]: {a} vs {b}"
                        )
                        break
                    if a is not None and b is not None and abs(a - b) > 1e-12:
                        errors.append(
                            f"Market corr drift in '{eid}'/{kw}[{i}]: |{a} - {b}| > 1e-12"
                        )
                        break

    if errors:
        print(f"[FAIL] Audit failed with {len(errors)} error(s):", file=sys.stderr)
        for err in errors[:20]:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"[PASS] Audited {payload_path}: {len(presets)} flagship presets, "
        f"{len(payload.get('custom_queries') or [])} custom queries, "
        "0 non-finite values, trends + market + sentiment causality verified <= 1e-12."
    )
    for p in presets:
        parts = []
        for kw in p["keywords"]:
            st = p["stats"][kw]
            s_val = st.get("sentiment_latest")
            s_str = f"{s_val:+.1f} {st.get('sentiment_label')}" if s_val is not None else "No Data"
            parts.append(
                f"{kw}={st['latest']} (z={st['z_rolling_latest']:.2f} {st['regime']}, "
                f"sent={s_str}, n_art={st.get('sentiment_total_articles', 0)})"
            )
        m_str = f" | {p['market']['ticker']}={p['market']['latest']:.2f}" if p.get("market") else ""
        print(f"  - {p['id']:22s} [{len(p['dates']):3d} bars] " + "; ".join(parts) + m_str)
    return 0


def _print_query_summary(result: dict[str, Any]) -> None:
    print(f"Query: {result['title']} ({result['timeframe']}, {result['geo_label']}, scale={result['scale']})")
    print(f"Dates: {result['dates'][0]} -> {result['dates'][-1]} ({len(result['dates'])} {result['frequency']} bars)")
    for kw in result["keywords"]:
        st = result["stats"][kw]
        z_str = f"{st['z_rolling_latest']:+.2f}" if st["z_rolling_latest"] is not None else "n/a"
        pct_str = f"{st['percentile_latest']:.1f}%" if st["percentile_latest"] is not None else "n/a"
        s_val = st.get("sentiment_latest")
        s_str = f"{s_val:+.1f} ({st.get('sentiment_label')}, {st.get('sentiment_total_articles', 0)} arts)" if s_val is not None else "No Data"
        print(
            f"  * {kw}: latest={st['latest']} (peak={st['peak']} on {st['peak_date']}), "
            f"z_roll={z_str}, pct_pit={pct_str}, regime={st['regime']}, sentiment={s_str}"
        )
    if result.get("market"):
        m = result["market"]
        print(f"  * Market {m['ticker']} ({m['name']}): latest={m['latest']} {m['currency']}")
        for kw, c in (m.get("correlations") or {}).items():
            print(
                f"      corr({kw}, {m['ticker']}): pearson={c['pearson_level']}, "
                f"spearman={c['spearman_level']}, best_lag={c['best_lag']} ({c['best_lag_corr']})"
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gtrends-dash",
        description="Project Google Trend — Hybrid Live FastAPI & Static GitHub Pages CLI",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose logging")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")

    sub = parser.add_subparsers(dest="command", required=True)

    # serve
    p_serve = sub.add_parser("serve", help="Run the live FastAPI dashboard & API server")
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    p_serve.add_argument("--reload", action="store_true", help="Enable auto-reload")

    # query
    p_query = sub.add_parser("query", help="Run an ad-hoc Google Trends + market + sentiment query")
    p_query.add_argument("--keywords", required=True, help="Comma-separated 1-5 keywords")
    p_query.add_argument("--timeframe", default="today 5-y", help="Timeframe (default: 'today 5-y')")
    p_query.add_argument("--geo", default="", help="2-letter ISO geo code or empty for Worldwide")
    p_query.add_argument("--scale", default="independent", choices=["independent", "shared"])
    p_query.add_argument("--ticker", default="", help="Optional Yahoo Finance ticker (e.g. SPY, MU)")
    p_query.add_argument("--refresh", action="store_true", help="Bypass disk cache")
    p_query.add_argument("--no-sentiment", action="store_true", help="Skip Google News RSS sentiment overlay")
    p_query.add_argument("--format", default="summary", choices=["summary", "json", "csv"])
    p_query.add_argument("--output", default="", help="Optional output file path")

    # build-presets
    p_presets = sub.add_parser(
        "build-presets",
        help="Fetch all flagship presets (+ custom queries), write presets_payload.json, and rebuild dist/",
    )
    p_presets.add_argument("--refresh", action="store_true", help="Force live network refresh")
    p_presets.add_argument("--no-sentiment", action="store_true", help="Skip Google News RSS sentiment overlay")
    p_presets.add_argument(
        "--add-custom",
        action="store_true",
        help="Also add/update a custom on-demand query in data/state/custom_queries.json",
    )
    p_presets.add_argument("--keywords", default="", help="Custom query comma-separated keywords")
    p_presets.add_argument("--timeframe", default="today 5-y", help="Custom query timeframe")
    p_presets.add_argument("--geo", default="", help="Custom query geo code")
    p_presets.add_argument("--scale", default="independent", choices=["independent", "shared"])
    p_presets.add_argument("--ticker", default="", help="Custom query Yahoo Finance ticker")
    p_presets.add_argument("--title", default="", help="Custom query display title")
    p_presets.add_argument("--description", default="", help="Custom query description")
    p_presets.add_argument(
        "--no-dashboard",
        action="store_true",
        help="Skip rebuilding dist/ HTML after building presets_payload.json",
    )

    # dashboard
    p_dash = sub.add_parser("dashboard", help="Build static dist/ HTML from presets_payload.json")
    p_dash.add_argument("--payload", default=str(PRESETS_PAYLOAD_PATH), help="Path to presets_payload.json")
    p_dash.add_argument("--template", default="", help="Optional custom template HTML path")
    p_dash.add_argument("--out-dir", default="", help="Optional output dist directory")

    # audit
    p_audit = sub.add_parser("audit", help="Audit presets_payload.json schema, finiteness, and causality")
    p_audit.add_argument("--payload", default=str(PRESETS_PAYLOAD_PATH), help="Path to presets_payload.json")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.command == "serve":
        import uvicorn

        uvicorn.run(
            "google_trends.server:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
        return 0

    if args.command == "query":
        result = run_query(
            keywords=args.keywords,
            timeframe=args.timeframe,
            geo=args.geo,
            scale=args.scale,
            ticker=args.ticker,
            refresh=args.refresh,
            include_sentiment=not args.no_sentiment,
        )
        if args.format == "json":
            text = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
            if args.output:
                Path(args.output).write_text(text, encoding="utf-8")
            else:
                print(text, end="")
        elif args.format == "csv":
            text = format_csv(result)
            if args.output:
                Path(args.output).write_text(text, encoding="utf-8")
            else:
                print(text, end="")
        else:
            _print_query_summary(result)
            if args.output:
                Path(args.output).write_text(
                    json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                    encoding="utf-8",
                )
        return 0

    if args.command == "build-presets":
        extra_query: dict[str, Any] | None = None
        if args.add_custom:
            if not args.keywords.strip():
                parser.error("--add-custom requires --keywords")
            extra_query = {
                "keywords": args.keywords,
                "timeframe": args.timeframe,
                "geo": args.geo,
                "scale": args.scale,
                "ticker": args.ticker,
                "title": args.title,
                "description": args.description,
            }
        payload = build_presets_payload(
            refresh=args.refresh,
            include_sentiment=not args.no_sentiment,
            extra_query=extra_query,
            persist_extra=True,
        )
        print(
            f"Wrote {PRESETS_PAYLOAD_PATH} "
            f"({len(payload['presets'])} presets, {len(payload['custom_queries'])} custom queries)."
        )
        if not args.no_dashboard:
            main_html, index_html = build_dashboard(payload=payload)
            print(f"Built static dashboard: {main_html} & {index_html}")
        return 0

    if args.command == "dashboard":
        main_html, index_html = build_dashboard(
            payload_path=Path(args.payload),
            template_path=Path(args.template) if args.template else None,
            dist_dir=Path(args.out_dir) if args.out_dir else None,
        )
        print(f"Built static dashboard: {main_html} & {index_html}")
        return 0

    if args.command == "audit":
        return _audit_payload(Path(args.payload))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
