# Project Google Trend — Architecture & Data Contract Specification (RX)

> **Coordinator:** RX (Project Manager)
> **Team:** Kuuga (Data Analysis), Kiva (Art Design), Agito (Data Visualization), Ex-Aid (Checker / Review)
> **Repository:** `msmwong/project-google-trend`

---

## 1. Mission & Hybrid Execution Model

Enable users to input arbitrary Google Trends keywords (e.g., `"Recession"`, `"Memory Supercycle"`, or multi-keyword comparisons up to 5 terms), inspect the resulting time series with strictly causal quantitative analytics, and optionally overlay any Yahoo Finance market benchmark (`SPY`, `SOXX`, `MU`, `NVDA`, `GLD`, `^TNX`, `HYG`, etc.).

The platform operates seamlessly in **two modes from one unified codebase**:
1. **Live FastAPI Mode (`gtrends-dash serve`)**: Instant (<2–4s) live Google Trends + Yahoo Finance queries for any arbitrary keyword, timeframe, geography, scale mode, and market ticker via `/api/trends`. Also supports connecting from a static GitHub Pages frontend to a user-specified Live API URL (`http://localhost:8000` or cloud host) with full CORS enabled.
2. **Static GitHub Pages Mode (`dist/index.html` & `dist/google_trends_dashboard.html`)**: Self-contained HTML bundle deployed to GitHub Pages with:
   - Pre-baked, daily-refreshed flagship macro & thematic presets (`Recession`, `Memory Supercycle`, `Recession vs Memory Supercycle`, `AI & Memory Cycle`, `Macro Risk Fears`, `Fed & Gold`).
   - Persisted on-demand custom queries (`data/state/custom_queries.json`) triggered directly from the dashboard via GitHub Actions `workflow_dispatch` (optional Fine-Grained PAT scoped only to `Actions: Read and write`, stored exclusively in browser `localStorage`) or via GitHub Actions UI.
   - Instant CSV / JSON export computed client-side or via `/api/export.csv`.

---

## 2. Directory Layout

```text
project-google-trend/
├── .github/workflows/
│   ├── daily_refresh.yml          # Daily 06:00 HKT refresh of presets + custom queries + GitHub Pages deploy
│   └── on_demand_query.yml        # workflow_dispatch to fetch arbitrary keywords, persist & redeploy Pages
├── data/
│   ├── raw/                       # Local JSON cache (gitignored)
│   ├── processed/
│   │   └── presets_payload.json   # Latest serialized static dashboard bundle payload
│   └── state/
│       └── custom_queries.json    # Persisted on-demand queries added via workflow_dispatch
├── dist/
│   ├── index.html                 # GitHub Pages entrypoint (identical to google_trends_dashboard.html)
│   └── google_trends_dashboard.html
├── src/google_trends/
│   ├── __init__.py
│   ├── config.py                  # Defaults, presets, timeframes, geo list, cache TTL, version
│   ├── trends_client.py           # Cookie-session Google Trends client (independent & shared scale, retry, cache)
│   ├── market_loader.py           # Yahoo Finance v8 daily chart loader + causal bar alignment
│   ├── analytics.py               # Strictly causal rolling/PIT Z-scores, percentiles, momentum, correlation, lead/lag
│   ├── pipeline.py                # Unified query runner & presets payload builder
│   ├── server.py                  # FastAPI backend (/api/health, /api/trends, /api/presets, /api/export.csv, /)
│   ├── dashboard_builder.py       # Injects presets_payload.json into templates/dashboard.html -> dist/
│   ├── cli.py                     # `gtrends-dash` CLI (serve, query, build-presets, dashboard, audit)
│   └── templates/
│       ├── design_spec.md         # Kiva's visual design system
│       └── dashboard.html         # Agito's hybrid interactive HTML dashboard
├── tests/
│   └── test_google_trends.py      # Unit, causality (1e-12), API endpoint, and builder tests
├── SPEC.md
├── README.md
├── pyproject.toml
└── requirements.txt
```

---

## 3. Unified `QueryResult` JSON Schema

Both `/api/trends` and each entry inside `presets_payload.json["presets"]` MUST conform to this exact schema:

```json
{
  "id": "memory_supercycle",
  "title": "Memory Supercycle",
  "description": "Semiconductor memory cycle search attention vs Micron (MU)",
  "keywords": ["Memory Supercycle"],
  "timeframe": "today 5-y",
  "geo": "",
  "geo_label": "Worldwide",
  "scale": "independent",
  "frequency": "weekly",
  "fetched_at_utc": "2026-12-15T03:20:00Z",
  "dates": ["2021-12-12", "..."],
  "is_partial": [false, "...", true],
  "series": {
    "Memory Supercycle": {
      "raw": [0.0, "...", 100.0],
      "ma_4": [null, "...", 42.5],
      "z_rolling": [null, "...", 2.14],
      "z_pit": [null, "...", 2.31],
      "pct_pit": [null, "...", 96.2],
      "mom_4": [null, "...", 18.0],
      "mom_13": [null, "...", 45.0]
    }
  },
  "stats": {
    "Memory Supercycle": {
      "latest": 12.0,
      "latest_date": "2026-12-13",
      "peak": 100.0,
      "peak_date": "2026-06-21",
      "pct_of_peak": 12.0,
      "mean": 4.2,
      "median": 0.0,
      "std": 14.8,
      "z_rolling_latest": 0.54,
      "z_pit_latest": 0.62,
      "percentile_latest": 84.1,
      "mom_4_latest": -6.0,
      "mom_13_latest": -18.0,
      "nonzero_pct": 16.8,
      "regime": "Neutral"
    }
  },
  "market": {
    "ticker": "MU",
    "name": "Micron Technology, Inc.",
    "currency": "USD",
    "close": [82.1, "..."],
    "indexed_100": [100.0, "..."],
    "latest": 115.4,
    "change_1p_pct": 2.3,
    "change_13p_pct": 18.4,
    "change_window_pct": 40.6,
    "correlations": {
      "Memory Supercycle": {
        "pearson_level": 0.42,
        "spearman_level": 0.39,
        "pearson_change": 0.18,
        "rolling_corr_26": [null, "...", 0.51],
        "lead_lag": [
          {"lag": -8, "corr": 0.12},
          {"lag": -4, "corr": 0.21},
          {"lag": -2, "corr": 0.28},
          {"lag": -1, "corr": 0.34},
          {"lag": 0, "corr": 0.42},
          {"lag": 1, "corr": 0.48},
          {"lag": 2, "corr": 0.44},
          {"lag": 4, "corr": 0.31},
          {"lag": 8, "corr": 0.15}
        ],
        "best_lag": 1,
        "best_lag_corr": 0.48
      }
    }
  },
  "meta": {
    "rolling_window": 52,
    "min_periods": 13,
    "source": "Google Trends (trends.google.com) & Yahoo Finance v8",
    "warnings": []
  }
}
```

### `presets_payload.json` Top-Level Schema

```json
{
  "generated_at_utc": "2026-12-15T03:25:00Z",
  "repo": "msmwong/project-google-trend",
  "default_preset_id": "recession_vs_memory",
  "timeframes": [
    {"id": "today 3-m", "label": "3M (Daily)"},
    {"id": "today 12-m", "label": "1Y (Weekly)"},
    {"id": "today 5-y", "label": "5Y (Weekly)"},
    {"id": "all", "label": "All Since 2004 (Monthly)"}
  ],
  "geos": [
    {"code": "", "label": "Worldwide"},
    {"code": "US", "label": "United States"},
    {"code": "HK", "label": "Hong Kong"},
    {"code": "GB", "label": "United Kingdom"},
    {"code": "CN", "label": "China"},
    {"code": "JP", "label": "Japan"},
    {"code": "KR", "label": "South Korea"},
    {"code": "TW", "label": "Taiwan"},
    {"code": "DE", "label": "Germany"},
    {"code": "SG", "label": "Singapore"}
  ],
  "quick_tickers": ["SPY", "QQQ", "SOXX", "MU", "NVDA", "GLD", "^TNX", "HYG", "TLT", ""],
  "presets": [ "...list of QueryResult objects..." ],
  "custom_queries": [ "...list of persisted on-demand QueryResult objects..." ]
}
```

---

## 4. Quantitative & Causality Rules (Non-Negotiable)

1. **Zero Look-Ahead Bias**:
   - Every bar $t$ in `ma_4`, `z_rolling`, `z_pit`, `pct_pit`, `mom_4`, `mom_13`, and `rolling_corr_26` MUST depend strictly on observations $\le t$.
   - End-truncation test: truncating any series at index $T_0$ and recomputing MUST match the full-sample computation at all indices $t \le T_0$ within `1e-12`.
   - Market bar alignment uses `merge_asof(..., direction="backward")` on bar end date so future market closes never leak into earlier Trend bars.
2. **Rolling Window Selection by Frequency**:
   - `daily` (`today 3-m`): `rolling_window = 30`, `min_periods = 10`
   - `weekly` (`today 12-m`, `today 5-y`): `rolling_window = 52` (capped at `26` for `12-m`), `min_periods = 12`
   - `monthly` (`all`): `rolling_window = 36`, `min_periods = 12`
3. **Regime Classification**:
   - Let $z$ = `z_rolling_latest` (or `z_pit_latest` if `z_rolling_latest` is null).
   - $z \ge +2.00$: `"Breakout"`
   - $+1.25 \le z < +2.00$: `"Elevated"`
   - $-1.00 < z < +1.25$: `"Neutral"`
   - $z \le -1.00$: `"Cool"`
   - If $z$ is null: `"Insufficient"`
4. **Scale Fidelity**:
   - `scale == "independent"`: each keyword fetched individually (0–100 on its own max). Essential when comparing high-volume terms (`"Recession"`) with niche themes (`"Memory Supercycle"`).
   - `scale == "shared"`: single multi-keyword Google Trends query (relative 0–100 across all terms).
5. **Lead/Lag Cross-Correlation Convention**:
   - For lag $k \in \{-8, -4, -2, -1, 0, +1, +2, +4, +8\}$: correlate `trend[t]` with `market_level[t + k]` (or `shift(-k)` on market). Positive $k > 0$ means Google Trends search interest **leads** market price by $k$ periods.

---

## 5. FastAPI Endpoints

- `GET /` — Serves `templates/dashboard.html` with `presets_payload.json` embedded (fallback to minimal bootstrap if not yet built).
- `GET /api/health` — Returns `{"status": "ok", "mode": "live", "version": "0.1.0", "timestamp_utc": "..."}`.
- `GET /api/presets` — Returns `presets_payload.json`.
- `GET /api/trends` — Query params:
  - `keywords` (required, comma-separated, 1–5 non-empty trimmed keywords)
  - `timeframe` (default `today 5-y`, allowed: `today 3-m`, `today 12-m`, `today 5-y`, `all`)
  - `geo` (default `""`, uppercase 2-letter ISO code or `""`)
  - `scale` (default `independent`, allowed: `independent`, `shared`)
  - `ticker` (default `""`, optional Yahoo Finance symbol)
  - `refresh` (default `false`, bool)
- `GET /api/export.csv` — Same query params as `/api/trends`; returns `text/csv` attachment with `date`, `is_partial`, per-keyword `raw`, `ma_4`, `z_rolling`, `z_pit`, `pct_pit`, and optional market `close` & `indexed_100`.
