# Project Google Trend — Search Intelligence & Macro Attention Terminal

A hybrid **live FastAPI + standalone static GitHub Pages** Google Trends time-series dashboard with **Yahoo Finance market overlays** and **strictly causal quantitative analytics**, enabling instant arbitrary keyword exploration (e.g., `"Recession"`, `"Memory Supercycle"`, or multi-keyword comparisons up to 5 terms).

## Overview & 5-Agent Architecture

Built collaboratively by our 5-agent research & engineering team:

| Agent | Role | Core Deliverables |
|---|---|---|
| **RX** | Project Manager | Quantitative & API contract (`SPEC.md`), repository & workflow architecture, integration, GitHub Pages release |
| **Kuuga** | Data Analysis | Cookie-session Google Trends client (`Independent 0–100` & `Shared Relative` scales), Yahoo Finance v8 daily overlay loader, strictly causal analytics engine (`ma_4`, `z_rolling`, `z_pit`, `pct_pit`, momentum, rolling & lead/lag cross-correlation), FastAPI server, CLI (`gtrends-dash`), GitHub Actions workflows, `pytest` suite |
| **Kiva** | Art Design | *"Search Intelligence & Macro Attention Terminal"* visual design system (`src/google_trends/templates/design_spec.md`), Light/Dark CSS token system, 5 colorblind-safe series tokens & regime badges |
| **Agito** | Data Visualization | Self-contained, zero-CDN hybrid HTML dashboard (`dist/google_trends_dashboard.html` & `dist/index.html`) with bespoke inline SVG dual-axis charts, drag-to-zoom, rolling correlation & lead/lag views, sortable audit tables, CSV export, and Live/Static hybrid connection UX |
| **Ex-Aid** | Checker / Review | Independent numerical & zero-look-ahead causality audit (`<= 1e-12`), live FastAPI endpoint audit, XSS/script-injection hardening audit, workflow audit, and release sign-off |

---

## Hybrid Capabilities

### 1. Live FastAPI Mode (`gtrends-dash serve`)
Type **any** 1–5 keywords (e.g., `"Recession"`, `"Memory Supercycle"`, `"AI Agents"`, `"Nvidia Blackwell"`), pick a horizon (`3M Daily`, `1Y Weekly`, `5Y Weekly`, `All Since 2004 Monthly`), geography (`Worldwide`, `US`, `HK`, `GB`, `CN`, `JP`, `KR`, `TW`, `DE`, `SG`), scale mode (`Independent 0–100` vs. `Shared Relative`), and optional Yahoo Finance ticker (`SPY`, `QQQ`, `SOXX`, `MU`, `NVDA`, `GLD`, `^TNX`, `HYG`, `TLT`, or any custom symbol) for instant live time series and quantitative analytics.

### 2. Static GitHub Pages Mode (`dist/index.html`)
- **Pre-Baked Flagship Presets** (refreshed daily at `06:00 AM HKT` via GitHub Actions):
  - `Recession` (vs. `SPY`)
  - `Memory Supercycle` (vs. `MU`)
  - `Recession vs Memory Supercycle` (vs. `SOXX`, demonstrating Independent vs. Shared scale)
  - `AI & Memory Cycle` (`AI bubble`, `HBM memory`, `Memory Supercycle` vs. `NVDA`)
  - `Macro Risk Fears` (`Recession`, `Inflation`, `Stagflation` in US vs. `SPY`)
  - `Fed & Gold` (`Fed rate cut`, `Gold price` vs. `GLD`)
  - `Short Squeeze` (vs. `SPY`)
  - `Memory Trade` (vs. `MU`)
- **On-Demand Custom Queries on GitHub Pages**:
  - Connect to a running FastAPI backend URL (`http://localhost:8000` or hosted cloud API) directly from the top-right status pill modal, **or**
  - Dispatch `.github/workflows/on_demand_query.yml` (directly from the dashboard using an optional browser-only Fine-Grained PAT scoped to `Actions: Read and write`, or via the GitHub Actions UI) to fetch, persist (`data/state/custom_queries.json`), and publish any custom keyword query to GitHub Pages.

---

## Quantitative & Causality Methodology

Every rolling and expanding metric is computed strictly causally (observations $\le t$ only; end-truncation invariance verified to $\le 10^{-12}$):

- **Scale Modes**:
  - **`Independent (0–100)` (Default)**: Fetches each keyword individually on its own `0–100` scale so niche thematic terms like `"Memory Supercycle"` are never crushed to `0` by mega-volume terms like `"Recession"`.
  - **`Shared Relative`**: Native multi-keyword Google Trends comparison normalized to a single global peak of `100`.
  - **Instant Client-Side Transforms**: Toggle between `Rolling Z-Score` (52-week / 30-day / 36-month causal window), `PIT Z-Score` (expanding point-in-time), and `Historical Percentile (0–100%)` with zero network roundtrip.
- **Regime Classification** (latest causal Rolling Z-Score):
  - `≥ +2.00σ` — **Breakout**
  - `+1.25σ to +2.00σ` — **Elevated**
  - `−1.00σ to +1.25σ` — **Neutral**
  - `≤ −1.00σ` — **Cool**
- **Market Overlay & Lead/Lag Cross-Correlation**:
  - Daily Yahoo Finance v8 closes (`period1=2004-01-01`, `interval=1d`) causally backward-aligned (`merge_asof(..., direction="backward")`) to each Google Trends bar date.
  - Reports contemporaneous Pearson $r$, Spearman $\rho$, change correlation, causal 26-period rolling correlation, and lead/lag cross-correlations across lags `[-8, -4, -2, -1, 0, +1, +2, +4, +8]` (positive lag = Google Trends search interest **leads** market price).
- **Contextual News Sentiment Overlay (`sentiment.py`)**:
  - Distinguishes *attention volume* (Google Trends `0–100`) from *narrative polarity* (`-100` to `+100`) using time-sliced **Google News RSS** historical headlines.
  - **Target-Keyword Masking**: Masks the search term itself (e.g., `"Recession"` or `"Memory Supercycle"`) prior to scoring with a finance/macro contextual lexicon + negation & rhetorical-question skepticism rules, ensuring the score captures surrounding sentiment rather than intrinsic keyword polarity.
  - **Strictly Causal Alignment**: Volume-weighted exponentially decaying causal sentiment (`<= 1e-12` end-truncation verified) displayed in a synchronized diverging SVG sub-panel (emerald above `0`, crimson below `0`) with peak-vs-latest KPI shift pills and an auditable **Narrative & Headline Evidence** feed.

---

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install --no-build-isolation --no-deps -e .

# 1. Start the live FastAPI dashboard server (instant arbitrary keyword queries)
gtrends-dash serve --host 127.0.0.1 --port 8000
# Open http://127.0.0.1:8000 in your browser

# 2. Query Google Trends directly from the CLI
gtrends-dash query --keywords "Recession,Memory Supercycle" --timeframe "today 5-y" --scale independent --ticker SOXX

# 3. Refresh flagship presets & rebuild standalone static GitHub Pages bundle
gtrends-dash build-presets --refresh

# 4. Run numerical & zero-look-ahead causality audit + full pytest suite
gtrends-dash audit
pytest -v
```

---

## Directory Structure

```text
project-google-trend/
├── .github/workflows/
│   ├── daily_refresh.yml            # Daily 06:00 HKT refresh & GitHub Pages deploy
│   └── on_demand_query.yml          # On-demand arbitrary keyword fetch & Pages publish
├── data/
│   ├── processed/presets_payload.json
│   └── state/custom_queries.json
├── dist/
│   ├── index.html                   # Standalone GitHub Pages dashboard
│   └── google_trends_dashboard.html
├── src/google_trends/
│   ├── config.py                    # Presets, horizons, geos, cache config
│   ├── trends_client.py             # Cookie-session Google Trends fetcher & cache
│   ├── market_loader.py             # Yahoo Finance v8 daily loader & causal alignment
│   ├── analytics.py                 # Causal Z-scores, percentiles, momentum, lead/lag
│   ├── pipeline.py                  # Query runner, presets builder & CSV exporter
│   ├── dashboard_builder.py         # Safe scoped JSON injector -> dist/
│   ├── server.py                    # FastAPI app (/api/health, /api/trends, /api/export.csv)
│   ├── cli.py                       # `gtrends-dash` CLI
│   └── templates/
│       ├── design_spec.md           # Kiva's visual design system
│       └── dashboard.html           # Agito's hybrid interactive dashboard
├── tests/
│   └── test_google_trends.py        # Causality, numerical, API & injection regression tests
├── SPEC.md
├── pyproject.toml
└── requirements.txt
```

---

## Live Hosted Dashboard

- **GitHub Pages (Static + On-Demand Hybrid)**: [https://msmwong.github.io/project-google-trend/](https://msmwong.github.io/project-google-trend/)

*Disclaimer: Independent quantitative research & data visualization tool built exclusively from public Google Trends and Yahoo Finance feeds — informational purposes only, not investment advice.*
