# Project Google Trend — Visual Design System & UI Specification

> **Author:** Kiva (Art Design Agent)  
> **Target Consumer:** Agito (Data Visualization Agent — `src/google_trends/templates/dashboard.html`)  
> **Theme Identity:** *Search Intelligence & Macro Attention Terminal* — institutional editorial Light Mode (default, Marquee / Bloomberg Light crispness) paired with an Obsidian Slate Dark Mode (`data-theme="dark"`), zero external CDN dependencies, pure inline SVG data visualizations, and strict tabular-numeral discipline.

---

## 1. Architecture & Runtime Principles (Non-Negotiable)

1. **Zero External Runtime Dependencies:**
   - **Zero** external font CDNs (`fonts.googleapis.com`), **zero** external JS charting/icon libraries (no Chart.js, ECharts, Plotly, D3, Lucide CDN).
   - Single self-contained `dashboard.html` using native CSS custom properties, vanilla JavaScript, and bespoke inline SVG charts + icons. Must render cleanly both via FastAPI (`GET /`) and statically on GitHub Pages (`dist/index.html`) or offline `file://`.
2. **Dual-Theme Contract (`light` Default + `dark` Toggle):**
   - Light Mode is the default on `:root`. Dark Mode activates via `<html data-theme="dark">`.
   - Persist preference in `localStorage` key `gtrends_theme` (`"light"` | `"dark"`). Do not auto-flip away from Light Mode on first visit unless `gtrends_theme === "dark"` is explicitly saved.
   - SVG charts MUST reference `var(--token)` or re-read `getComputedStyle(document.documentElement)` on theme change so switching Light ↔ Dark updates every stroke, gridline, band, and label instantaneously without refetching data.
3. **Typography & Responsive Floor:**
   - All quantitative values, KPIs, table cells, timestamps, correlation figures, and chart axis ticks MUST use `font-variant-numeric: tabular-nums`.
   - Minimum readable font size: `12px` for all body text, inputs, chips, table cells, and SVG axis ticks (`11px` permitted solely for uppercase tracked micro-eyebrows/table headers).
   - Responsive from `360px` mobile to `1440px+` desktop. Wide tables use `overflow-x: auto` with a sticky first (`Keyword`) column on viewports `< 768px`.

---

## 2. CSS Custom Property Tokens (Drop-In `:root` & `[data-theme="dark"]`)

Copy this exact token block verbatim into `<style>` in `dashboard.html`:

```css
:root {
  /* === Surfaces & Canvas (Editorial Alabaster / Institutional Light) === */
  --bg-canvas: #F5F7FA;
  --bg-surface: #FFFFFF;
  --bg-subtle: #EEF2F6;
  --bg-hover: #E6ECF3;
  --bg-elevated: #FFFFFF;
  --bg-tooltip: rgba(255, 255, 255, 0.96);
  --bg-backdrop: rgba(15, 23, 42, 0.52);

  /* === Borders & Dividers === */
  --border-subtle: #E2E8F0;
  --border-default: #CBD5E1;
  --border-strong: #94A3B8;
  --grid-line: #E8EDF3;
  --axis-zero: #94A3B8;

  /* === Typography / Ink === */
  --text-primary: #0F172A;      /* 17.8:1 on #FFF (AAA) */
  --text-secondary: #334155;    /* 10.4:1 on #FFF (AAA) */
  --text-muted: #64748B;        /*  4.8:1 on #FFF (AA)  */
  --text-placeholder: #94A3B8;

  /* === Brand & Interactive Controls === */
  --primary: #1D4ED8;           /* Refined Institutional Cobalt */
  --primary-hover: #1E40AF;
  --primary-fg: #FFFFFF;
  --primary-tint: rgba(29, 78, 216, 0.10);
  --focus-ring: 0 0 0 3px rgba(29, 78, 216, 0.22);

  /* === 5 Colorblind-Safe Keyword Series Colors === */
  --series-1: #1D4ED8;          /* Cobalt Blue */
  --series-2: #D97706;          /* Amber / Ochre Gold */
  --series-3: #059669;          /* Emerald Teal */
  --series-4: #E11D48;          /* Coral / Rose */
  --series-5: #7C3AED;          /* Royal Violet */
  --series-1-bg: rgba(29, 78, 216, 0.10);
  --series-2-bg: rgba(217, 119, 6, 0.11);
  --series-3-bg: rgba(5, 150, 105, 0.10);
  --series-4-bg: rgba(225, 29, 72, 0.10);
  --series-5-bg: rgba(124, 58, 237, 0.10);

  /* === Market Benchmark Overlay (Secondary Right Axis) === */
  --series-market: #334155;     /* Crisp Graphite Slate */
  --series-market-bg: rgba(51, 65, 85, 0.08);

  /* === Regime Semantic Tokens (SPEC §4.3) === */
  --regime-breakout: #DC2626;
  --regime-breakout-bg: rgba(220, 38, 38, 0.10);
  --regime-breakout-border: rgba(220, 38, 38, 0.32);

  --regime-elevated: #D97706;
  --regime-elevated-bg: rgba(217, 119, 6, 0.11);
  --regime-elevated-border: rgba(217, 119, 6, 0.34);

  --regime-neutral: #475569;
  --regime-neutral-bg: rgba(71, 85, 105, 0.10);
  --regime-neutral-border: rgba(71, 85, 105, 0.26);

  --regime-cool: #0284C7;
  --regime-cool-bg: rgba(2, 132, 199, 0.10);
  --regime-cool-border: rgba(2, 132, 199, 0.30);

  --regime-insufficient: #64748B;
  --regime-insufficient-bg: rgba(100, 116, 139, 0.08);
  --regime-insufficient-border: rgba(100, 116, 139, 0.28);

  /* === Directional, Z-Band, Partial & Connection Status === */
  --pos: #15803D;
  --pos-bg: rgba(21, 128, 61, 0.10);
  --neg: #B91C1C;
  --neg-bg: rgba(185, 28, 28, 0.10);
  --partial-accent: #D97706;
  --partial-band: rgba(217, 119, 6, 0.10);
  --zband-breakout: rgba(220, 38, 38, 0.06);
  --zband-elevated: rgba(217, 119, 6, 0.06);
  --zband-cool: rgba(2, 132, 199, 0.06);
  --brush-fill: rgba(29, 78, 216, 0.12);
  --brush-stroke: #1D4ED8;

  --status-live: #059669;
  --status-static: #1D4ED8;
  --status-busy: #D97706;
  --status-error: #DC2626;

  /* === Typography === */
  --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
  --font-mono: 'JetBrains Mono', 'SF Mono', 'SFMono-Regular', ui-monospace, Menlo, Consolas, monospace;

  /* === Spacing Scale (4px Base Grid) === */
  --sp-1: 4px;
  --sp-2: 8px;
  --sp-3: 12px;
  --sp-4: 16px;
  --sp-5: 20px;
  --sp-6: 24px;
  --sp-8: 32px;

  /* === Radii & Shadows === */
  --radius-sm: 4px;
  --radius-md: 8px;
  --radius-lg: 12px;
  --radius-pill: 9999px;
  --shadow-card: 0 1px 2px rgba(15, 23, 42, 0.04), 0 1px 1px rgba(15, 23, 42, 0.02);
  --shadow-tooltip: 0 8px 24px rgba(15, 23, 42, 0.12), 0 2px 6px rgba(15, 23, 42, 0.06);
  --shadow-modal: 0 20px 50px rgba(15, 23, 42, 0.24);
}

[data-theme="dark"] {
  /* === Surfaces & Canvas (Obsidian Slate Terminal) === */
  --bg-canvas: #0B111C;
  --bg-surface: #111A2B;
  --bg-subtle: #182336;
  --bg-hover: #1F2D45;
  --bg-elevated: #162133;
  --bg-tooltip: rgba(17, 26, 43, 0.96);
  --bg-backdrop: rgba(4, 8, 16, 0.72);

  /* === Borders & Dividers === */
  --border-subtle: #1E2C42;
  --border-default: #2B3C57;
  --border-strong: #475C7D;
  --grid-line: #1C293E;
  --axis-zero: #475C7D;

  /* === Typography / Ink === */
  --text-primary: #F1F5F9;      /* 15.6:1 on #111A2B (AAA) */
  --text-secondary: #CBD5E1;    /* 11.4:1 on #111A2B (AAA) */
  --text-muted: #94A3B8;        /*  6.2:1 on #111A2B (AA+) */
  --text-placeholder: #64748B;

  /* === Brand & Interactive Controls === */
  --primary: #3B82F6;
  --primary-hover: #60A5FA;
  --primary-fg: #08101D;
  --primary-tint: rgba(59, 130, 246, 0.16);
  --focus-ring: 0 0 0 3px rgba(59, 130, 246, 0.30);

  /* === 5 Colorblind-Safe Keyword Series Colors (Dark Luminous) === */
  --series-1: #60A5FA;          /* Luminous Cobalt */
  --series-2: #FBBF24;          /* Warm Amber Gold */
  --series-3: #34D399;          /* Mint Emerald */
  --series-4: #FB7185;          /* Luminous Coral */
  --series-5: #A78BFA;          /* Soft Violet */
  --series-1-bg: rgba(96, 165, 250, 0.16);
  --series-2-bg: rgba(251, 191, 36, 0.16);
  --series-3-bg: rgba(52, 211, 153, 0.16);
  --series-4-bg: rgba(251, 113, 133, 0.16);
  --series-5-bg: rgba(167, 139, 250, 0.16);

  /* === Market Benchmark Overlay === */
  --series-market: #CBD5E1;     /* Silver Slate */
  --series-market-bg: rgba(203, 213, 225, 0.12);

  /* === Regime Semantic Tokens === */
  --regime-breakout: #F87171;
  --regime-breakout-bg: rgba(248, 113, 113, 0.15);
  --regime-breakout-border: rgba(248, 113, 113, 0.38);

  --regime-elevated: #FBBF24;
  --regime-elevated-bg: rgba(251, 191, 36, 0.15);
  --regime-elevated-border: rgba(251, 191, 36, 0.38);

  --regime-neutral: #94A3B8;
  --regime-neutral-bg: rgba(148, 163, 184, 0.14);
  --regime-neutral-border: rgba(148, 163, 184, 0.30);

  --regime-cool: #38BDF8;
  --regime-cool-bg: rgba(56, 189, 248, 0.15);
  --regime-cool-border: rgba(56, 189, 248, 0.36);

  --regime-insufficient: #94A3B8;
  --regime-insufficient-bg: rgba(148, 163, 184, 0.10);
  --regime-insufficient-border: rgba(148, 163, 184, 0.26);

  /* === Directional, Z-Band, Partial & Connection Status === */
  --pos: #4ADE80;
  --pos-bg: rgba(74, 222, 128, 0.14);
  --neg: #F87171;
  --neg-bg: rgba(248, 113, 113, 0.14);
  --partial-accent: #FBBF24;
  --partial-band: rgba(251, 191, 36, 0.12);
  --zband-breakout: rgba(248, 113, 113, 0.08);
  --zband-elevated: rgba(251, 191, 36, 0.08);
  --zband-cool: rgba(56, 189, 248, 0.08);
  --brush-fill: rgba(96, 165, 250, 0.16);
  --brush-stroke: #60A5FA;

  --status-live: #34D399;
  --status-static: #60A5FA;
  --status-busy: #FBBF24;
  --status-error: #F87171;

  /* === Shadows (Flat crisp borders in dark mode) === */
  --shadow-card: 0 1px 2px rgba(0, 0, 0, 0.28);
  --shadow-tooltip: 0 10px 28px rgba(0, 0, 0, 0.52);
  --shadow-modal: 0 24px 64px rgba(0, 0, 0, 0.65);
}
```

### Accessibility & Color-Blind Redundancy Rules
- Never communicate regime or direction by color alone: pair every badge with a glyph + text label (`▲ Breakout`, `↗ Elevated`, `● Neutral`, `▼ Cool`, `— Insufficient`) and every delta/Z-score with an explicit `+` or `-` sign.
- Keyword chip colors use tinted backgrounds (`--series-N-bg`) with `--text-primary` text and a `8px` solid color dot (`--series-N`) so text contrast always exceeds `10:1` (never put light yellow/amber text on white).

---

## 3. Typography Scale

| Element | Font Family | Size / Line-Height | Weight | Letter Spacing / Features |
|---|---|---|---|---|
| App Title (`Project Google Trend`) | `--font-sans` | `16px / 1.2` | `700` | `-0.02em` |
| App Subtitle | `--font-sans` | `12px / 1.2` | `500` | `0`, `--text-muted` |
| Panel / Card Heading | `--font-sans` | `14px / 1.3` | `600` | `-0.01em` |
| Eyebrow / Section Label / `<thead>` | `--font-sans` | `11px / 1.2` | `600` | `+0.06em`, `uppercase`, `--text-muted` |
| KPI Hero Metric | `--font-mono` | `24px / 1.1` | `700` | `-0.02em`, `tabular-nums` |
| KPI Sub-Metric / Z-Score | `--font-mono` | `13px / 1.2` | `600` | `tabular-nums` |
| Table Numeric Cell | `--font-mono` | `12.5px / 1.3` | `500` | `tabular-nums`, `text-align: right` |
| Table Label Cell / Chip / Pill | `--font-sans` | `12.5px / 1.3` | `500` | `0` |
| SVG Axis Tick & Legend | `--font-mono` (ticks) / `--font-sans` (legend) | `12px / 1.0` | `500` | `tabular-nums` |
| Tooltip Header / Values | `--font-mono` | `12px / 1.4` | `600` / `500` | `tabular-nums` |

---

## 4. Page Layout Grid & Vertical Rhythm

Outer container: `max-width: 1440px; margin: 0 auto; padding: 0 20px 40px;` (`padding: 0 12px 32px;` on `< 640px`). Vertical section gap: `14px`.

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. TOP BAR (54px, sticky top: 0, z-index: 40, hairline bottom border)   │
│    [Brand SVG + Title / Subtitle]         [Mode/API Pill] [Theme Btn]   │
├─────────────────────────────────────────────────────────────────────────┤
│ 2. PRESET & SAVED QUERIES STRIP (single-row horizontal scroll pills)    │
│    PRESETS: [Recession] [Memory Supercycle] [Recession vs Memory*] ...  │
│    | SAVED: [✦ Custom Query 1] ...                                      │
├─────────────────────────────────────────────────────────────────────────┤
│ 3. KEYWORD COMMAND BAR (elevated card, 2 compact control rows)          │
│    Row A: [Chip 1 ×][Chip 2 ×][Add keyword...   2/5] [Fetch] [CSV ↓]    │
│    Row B: [3M|1Y|5Y|All] [Geo ▾] [Indep|Shared|Roll Z|PIT Z|Pct]        │
│           [Ticker input] [SPY][QQQ][SOXX][MU][NVDA][GLD][^TNX][HYG][∅]  │
├─────────────────────────────────────────────────────────────────────────┤
│ 4. KPI RIBBON (CSS grid: repeat(auto-fit, minmax(220px, 1fr)), gap 12px)│
│    [Keyword 1 KPI Card] [Keyword 2 KPI Card] ... [Market Benchmark Card]│
├─────────────────────────────────────────────────────────────────────────┤
│ 5. VIEW TABS + AUDIT META BAR                                           │
│    [Time Series & Scorecard] [Quantitative & Market Analytics]          │
│                                      Freq · Window · Fetched UTC · Warn │
├─────────────────────────────────────────────────────────────────────────┤
│ 6. ACTIVE VIEW WORKSPACE                                                │
│    View 1: [Dual-Axis Time Series SVG Chart] + [Summary Scorecard Tbl]  │
│    View 2: [Rolling 26P Corr SVG | Lead/Lag Bar SVG] + [Full Audit Tbl] │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Detailed Component Specifications

### 5.1 Top Institutional Header Bar
- Height `54px`, background `--bg-surface`, `border-bottom: 1px solid var(--border-subtle)`, `position: sticky; top: 0; z-index: 40`.
- **Left (Brand Lockup):** `26px × 26px` rounded square (`--primary-tint` bg, `1px solid var(--primary)` border) containing a crisp 3-segment rising trend-line inline SVG in `--primary`, paired with `Project Google Trend` (`16px/700`) and inline muted divider + `Search Intelligence & Macro Attention Terminal` (hidden below `640px`).
- **Right Cluster (`gap: 8px`):**
  1. **Connection Status Pill** (`button`, height `32px`, `border-radius: var(--radius-pill)`, `padding: 0 12px`):
     - `8px` status dot colored by mode (`--status-live` when connected to FastAPI, `--status-static` in GitHub Pages Static Snapshot, `--status-busy` while fetching/dispatching, `--status-error` on failure).
     - Label text: `Live API` | `Static Snapshot · GH Pages` | `Fetching...` + subtle chevron/settings SVG icon. Clicking always opens the **Connection & On-Demand Modal**.
  2. **Theme Toggle Button** (`32px × 32px` icon button, `border-radius: var(--radius-md)`, `border: 1px solid var(--border-default)`): swaps crisp Sun/Moon inline SVG, sets `document.documentElement.dataset.theme`, persists to `localStorage.setItem("gtrends_theme", ...)`.

### 5.2 Preset & Saved Queries Strip
- Horizontal flex container (`overflow-x: auto; scrollbar-width: none; white-space: nowrap; gap: 6px; padding: 10px 0 2px;`).
- Eyebrow label `PRESETS` (`11px/600 uppercase`, `--text-muted`, `margin-right: 4px`).
- **Flagship Preset Pills** (from `presets_payload.presets`): `Recession`, `Memory Supercycle`, `Recession vs Memory Supercycle`, `AI & Memory Cycle`, `Macro Risk Fears`, `Fed & Gold`.
  - Height `28px`, `padding: 0 12px`, `border-radius: var(--radius-pill)`, `font-size: 12px`, `font-weight: 500`.
  - Default: `background: var(--bg-surface); border: 1px solid var(--border-subtle); color: var(--text-secondary);`.
  - Hover: `background: var(--bg-hover); border-color: var(--border-default);`.
  - Active: `background: var(--primary); border-color: var(--primary); color: var(--primary-fg); font-weight: 600;`.
- **Persisted On-Demand Queries** (from `presets_payload.custom_queries`, rendered after a `1px × 16px` vertical `--border-default` divider + `SAVED` eyebrow when non-empty):
  - Same pill dimensions with a small `✦` or cloud SVG prefix and hover `title` showing `fetched_at_utc` + timeframe + geo.

### 5.3 Keyword Command Bar
- Card container: `background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); padding: 12px 14px; box-shadow: var(--shadow-card); display: flex; flex-direction: column; gap: 10px;`.
- **Row 1 — Keyword Chip Input & Primary Actions** (`display: flex; flex-wrap: wrap; gap: 8px; align-items: center;`):
  - **Chip Input Box** (`flex: 1 1 320px; min-height: 40px; padding: 4px 8px; border: 1px solid var(--border-default); border-radius: var(--radius-md); background: var(--bg-canvas); display: flex; flex-wrap: wrap; align-items: center; gap: 6px;`):
    - Focus-within state: `border-color: var(--primary); box-shadow: var(--focus-ring); background: var(--bg-surface);`.
    - Each keyword chip (`index i ∈ 0..4`):
      - `height: 28px; padding: 0 8px 0 9px; border-radius: var(--radius-pill); background: var(--series-{i+1}-bg); border: 1px solid color-mix(in srgb, var(--series-{i+1}) 35%, transparent); color: var(--text-primary); font-size: 12.5px; font-weight: 600; display: inline-flex; align-items: center; gap: 6px;`.
      - Leading `8px` solid dot in `var(--series-{i+1})`.
      - Trailing `×` button (`16px × 16px`, muted hover → `--text-primary`, `aria-label="Remove {kw}"`).
    - Text `<input>` (`flex: 1 1 160px; border: none; background: transparent; outline: none; font-size: 13px; color: var(--text-primary);`):
      - Placeholder: `"Type keyword & press Enter or comma (max 5)..."` (switches to `"Max 5 keywords reached"` + disabled styling when count === 5).
      - Keyboard contract: `Enter` or `,` commits trimmed non-empty keyword (deduplicated case-insensitively); `Backspace` on empty input removes last chip.
    - Right-aligned muted counter (`2/5`, `11px` mono, `--text-muted`).
  - **Primary CTA Button (`Fetch Trends`)**:
    - Height `40px`, `padding: 0 16px`, `border-radius: var(--radius-md)`, `background: var(--primary)`, `color: var(--primary-fg)`, `font-size: 13px; font-weight: 600`, inline icon (radar/bolt SVG; rotates spinner SVG during fetch).
    - Hover: `--primary-hover`. Disabled during active request (`opacity: 0.7; cursor: wait`).
  - **Export CSV Button**:
    - Height `40px`, `padding: 0 12px`, `border-radius: var(--radius-md)`, `background: var(--bg-subtle)`, `border: 1px solid var(--border-default)`, `color: var(--text-primary)`, `font-size: 12.5px; font-weight: 600`, download arrow SVG + `CSV`.
- **Row 2 — Analytical Parameters & Market Overlay** (`display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; padding-top: 8px; border-top: 1px solid var(--border-subtle);`):
  - **Control Group Wrapper**: subtle uppercase micro-label (`10.5px/600`, `--text-muted`) inline-left or stacked above on narrow screens.
  - **Timeframe Segmented Control** (track `--bg-subtle`, `padding: 2px`, `border-radius: var(--radius-sm)`, `border: 1px solid var(--border-subtle)`):
    - Segments: `3M` (`today 3-m`), `1Y` (`today 12-m`), `5Y` (`today 5-y`), `All 2004+` (`all`).
    - Active segment: `background: var(--bg-surface); color: var(--text-primary); font-weight: 600; box-shadow: 0 1px 2px rgba(15,23,42,0.08);`.
  - **Geo Selector**:
    - Compact `<select>` (`height: 30px`, `padding: 0 24px 0 8px`, `border-radius: var(--radius-sm)`, `border: 1px solid var(--border-default)`, `background: var(--bg-surface)`, `font-size: 12px`, `color: var(--text-primary)`).
    - Options: `Worldwide` (`""`), `US`, `HK`, `GB`, `CN`, `JP`, `KR`, `TW`, `DE`, `SG` (populated from `presets_payload.geos`).
  - **Scale & Display Mode Segmented Toggle**:
    - 5 segments in one unified track: `Independent 0-100` | `Shared Relative` | `Rolling Z-Score` | `PIT Z-Score` | `Percentile`.
    - **Interaction Contract:**
      - `Independent 0-100` (`scale="independent"`, `displayMode="raw"`) and `Shared Relative` (`scale="shared"`, `displayMode="raw"`) select the underlying Google Trends fetch scale AND display 0–100 raw interest. (Switching between `independent` and `shared` triggers a refetch in Live mode, or displays a prompt/auto-match in Static mode if multiple keywords exist.)
      - `Rolling Z-Score` (`z_rolling`), `PIT Z-Score` (`z_pit`), and `Percentile` (`pct_pit`) transform the main chart's left Y-axis **instantaneously client-side** without refetching, preserving the active `scale`.
  - **Market Benchmark Control** (`display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-left: auto;` on wide screens):
    - Ticker `<input>` (`width: 84px; height: 30px; padding: 0 8px; font-family: var(--font-mono); font-size: 12px; font-weight: 600; text-transform: uppercase; border-radius: var(--radius-sm); border: 1px solid var(--border-default); background: var(--bg-surface);`, placeholder `Ticker`).
    - Quick Ticker Chips (`height: 26px; padding: 0 8px; border-radius: var(--radius-sm); font-family: var(--font-mono); font-size: 11.5px; font-weight: 600;`): `SPY`, `QQQ`, `SOXX`, `MU`, `NVDA`, `GLD`, `^TNX`, `HYG`, `None` (`""`).
    - Active chip: `background: var(--series-market); color: var(--bg-surface); border-color: var(--series-market);`.

### 5.4 KPI Ribbon
- Grid: `display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 12px;`.
- **Keyword KPI Card** (1 per active keyword):
  - `background: var(--bg-surface); border: 1px solid var(--border-subtle); border-top: 3px solid var(--series-{i+1}); border-radius: var(--radius-md); padding: 12px 14px; box-shadow: var(--shadow-card);`.
  - **Row 1 (Identity + Regime):** Color dot + Keyword Name (`13px/600`, ellipsis overflow with `title`) + **Regime Badge** (right-aligned pill: `height: 20px; padding: 0 7px; border-radius: var(--radius-pill); font-size: 11px; font-weight: 600;`, styled via `--regime-{slug}`, `--regime-{slug}-bg`, `--regime-{slug}-border`, with glyph `▲` Breakout, `↗` Elevated, `●` Neutral, `▼` Cool, `—` Insufficient).
  - **Row 2 (Hero Reading + Z-Score):**
    - Left: Latest Search Interest (`24px/700` mono, e.g., `64` + muted `/100`), plus tiny `PARTIAL` amber pill (`10px`, `--partial-accent`) if the final bar `is_partial` is `true`.
    - Right: Rolling Z-Score stack (`Roll Z` micro-label + `+2.14σ` `15px/700` mono colored by regime token, fallback to `z_pit_latest` with `PIT Z` label if rolling is null).
  - **Row 3 (3-Column Quant Footer, `border-top: 1px solid var(--border-subtle); padding-top: 8px; margin-top: 10px; display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;`):**
    1. `Peak (% Pk)`: e.g. `100 (64%)` (tooltip shows `peak_date`)
    2. `4P / 13P Mom`: signed colored values e.g. `+18 / +45`
    3. `Mkt Corr (r)`: `r = +0.42` (or `—` if no market benchmark)
- **Market Benchmark KPI Card** (rendered when `result.market` is non-null):
  - Same card geometry with `border-top: 3px dashed var(--series-market);`.
  - Row 1: Dashed line swatch + Ticker (`MU`, mono bold) + truncated Name (`Micron Technology...`) + `currency` tag.
  - Row 2: Latest Close (`115.40`, `24px/700` mono) + Window Change pill (`+40.6%` in `--pos`/`--neg`).
  - Row 3 (3-Column Footer): `1P Chg` (`+2.3%`), `13P Chg` (`+18.4%`), `Best Lag` (primary keyword's `best_lag` e.g. `+1p (0.48)`).

### 5.5 View Switcher & Metadata Bar
- Flex bar (`display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-subtle); gap: 8px;`):
  - **Left Tabs:**
    1. `Time Series & Scorecard` (View 1 — default)
    2. `Quantitative & Market Analytics` (View 2)
    - Style: `padding: 10px 4px; margin-right: 18px; font-size: 13.5px; font-weight: 600; color: var(--text-muted); border-bottom: 2px solid transparent;`. Active: `color: var(--primary); border-bottom-color: var(--primary);`.
  - **Right Metadata Strip:** Mono `11.5px` `--text-muted` pills separated by `·`: e.g. `Weekly · Roll 52p · Scale: Independent · Updated 2026-12-15 03:20 UTC`. If `meta.warnings.length > 0`, show clickable amber warning pill (`⚠ 1 Notice`) expanding inline warning banner.

---

## 6. View 1 — Dual-Axis Time Series Chart & Scorecard Table

### 6.1 Interactive Dual-Axis SVG Chart (`Card A`)
- **Card Header Toolbar:**
  - Left: Query title (`14px/600`) + subtitle (`geo_label · timeframe · scale`).
  - Right controls (`gap: 6px`, flex-wrap):
    - `4P SMA` toggle pill (checkbox-style pill, active in `--primary-tint` + `--primary` border).
    - Market Right-Axis Mode toggle (only shown when `market` active): `Price` | `Idx 100`.
    - Quick Lookback Zoom pills: `All` | `2Y` | `1Y` | `6M` (disabled if timeframe shorter than lookback; plus `Reset Zoom` button when user drag-zoomed).
- **Interactive Legend Strip** (just below card header):
  - Clickable pills for each keyword (`14px × 2.5px` solid bar in `--series-N` + keyword text; clicking toggles series visibility with `opacity: 0.35` when hidden).
  - Market Benchmark pill (`14px × 2px` dashed bar in `--series-market` + `{ticker} (RHS)`).
  - If `is_partial` has any `true` entry: subtle amber hollow-circle indicator `○ Partial current period`.
- **Responsive SVG Rendering Rules:**
  - Use a `ResizeObserver` on the chart container (`min-height: 360px`, desktop height `410px`, mobile `320px`) to compute exact pixel width `W` and height `H` and render `<svg width="W" height="H" viewBox="0 0 W H">` directly in CSS pixels — **never scale `<svg>` via stretched `viewBox`**, which warps typography.
  - Plot Margins: `top: 18`, `bottom: 34`, `left: 50`, `right: marketVisible ? 64 : 18`.
  - **Axes & Gridlines:**
    - Horizontal gridlines only (`1px`, `--grid-line`, `stroke-dasharray: 2 3`), 5 clean ticks.
    - Left Y-Axis:
      - `raw`: fixed `[0, 100]`, ticks `0, 25, 50, 75, 100`.
      - `pct_pit`: fixed `[0, 100]`, ticks `0%, 20%, 40%, 60%, 80%, 100%`, with dashed reference lines at `80%` & `20%`.
      - `z_rolling` / `z_pit`: padded range at least `[-2.0, +3.0]` (expanding cleanly to fit data max/min), ticks at `1.0σ` intervals.
    - Right Y-Axis (when `market` active): formatted cleanly (`$115` / `142` in `--series-market` ink), right-aligned ticks, muted vertical axis caption `{ticker} Close` or `{ticker} (Idx=100)`.
    - X-Axis: 5–8 evenly spaced non-overlapping date ticks (`MMM 'YY` for 1Y/5Y/All, `MMM DD` for 3M).
  - **Z-Score Threshold Bands (active when `displayMode` is `z_rolling` or `z_pit`):**
    - Horizontal shaded `<rect>` spans clipped to plot bounds:
      - $z \ge +2.00$: fill `--zband-breakout`, dashed bottom line `--regime-breakout` (`opacity: 0.55`), inline right label `+2.0σ Breakout`.
      - $+1.25 \le z < +2.00$: fill `--zband-elevated`, dashed bottom line `--regime-elevated` (`opacity: 0.50`), inline right label `+1.25σ Elevated`.
      - $z = 0.00$: solid `1.25px` `--axis-zero` baseline.
      - $z \le -1.00$: fill `--zband-cool`, dashed top line `--regime-cool` (`opacity: 0.50`), inline right label `-1.0σ Cool`.
  - **Series Strokes & Partial-Bar Styling:**
    - Keyword main line: `stroke: var(--series-N); stroke-width: 2.1; fill: none; stroke-linejoin: round; stroke-linecap: round;`. (When only 1 keyword is plotted in `raw` mode, add a subtle vertical area gradient from `14%` opacity to `0%` underneath.)
    - `4P SMA` overlay (when toggled on): `stroke: var(--series-N); stroke-width: 1.7; stroke-dasharray: 4 3; opacity: 0.85;` and reduce raw line opacity slightly to `0.45` (`stroke-width: 1.5`) so the smoothed trend reads crisply without muddiness.
    - Market Benchmark line (RHS): `stroke: var(--series-market); stroke-width: 1.75; stroke-dasharray: 5 3; fill: none;`.
    - **Partial-Bar Marker** (where `is_partial[i] === true`, typically final bar):
      - Draw a narrow vertical highlight `<rect>` (`fill: var(--partial-band)`) spanning the last period width.
      - Render the final connecting line segment (`i-1 → i`) dashed (`stroke-dasharray: 3 3`).
      - Cap each series endpoint at `i` with a hollow circle (`r="4"`, `fill="var(--bg-surface)"`, `stroke="var(--series-N)"`, `stroke-width="2"`).
  - **Crosshair, Drag-Zoom & Floating Tooltip:**
    - Transparent overlay `<rect>` captures `pointermove`, `pointerleave`, and `pointerdown/up` for horizontal drag-to-zoom (`--brush-fill` + `--brush-stroke` selection box; minimum drag `24px` to activate zoom, double-click resets zoom).
    - Vertical `1px` dashed crosshair (`--border-strong`) + active series dots (`r="4.5"`, `fill="var(--series-N)"`, `stroke="var(--bg-surface)"`, `stroke-width="2"`).
    - Floating HTML tooltip (`position: absolute; pointer-events: none; min-width: 210px; max-width: 290px; background: var(--bg-tooltip); border: 1px solid var(--border-default); border-radius: var(--radius-md); padding: 10px 12px; box-shadow: var(--shadow-tooltip); backdrop-filter: blur(6px);`):
      - Auto-flips left/right relative to cursor so it never clips outside the card.
      - Displays: Date (`mono bold`) + `PARTIAL` amber badge if `is_partial[idx]` + divider + 1 row per visible keyword (color dot, name, active metric value bold mono, secondary muted raw/Z context) + divider + Market row (dashed swatch, ticker, Close & Idx 100).

### 6.2 Keyword Summary Scorecard Table (`Card B`)
- Placed directly below the main chart (`margin-top: 14px`).
- Header: `Keyword Summary Scorecard` + subtle caption `Click column headers to sort`.
- Columns: `Keyword` (sticky left), `Latest` (with `44px × 5px` inline 0–100 progress bar), `Regime` (pill badge), `Rolling Z`, `PIT Z`, `Pct`, `Peak (Date)`, `% of Peak`, `4P Mom`, `13P Mom`, `Mkt Corr (r)`.
- Row height `40px`, zebra hover (`--bg-hover`), `border-bottom: 1px solid var(--border-subtle)`, `<thead>` background `--bg-subtle`.

---

## 7. View 2 — Quantitative & Market Analytics

### 7.1 Top 2-Column Chart Grid
- CSS Grid: `display: grid; grid-template-columns: 1.25fr 1fr; gap: 14px;` (stacks to `1fr` on `< 960px`).
- **Panel 2A — Rolling 26-Period Correlation Chart (`height: 310px` SVG):**
  - Plots `market.correlations[kw].rolling_corr_26` for each active keyword on fixed Y-axis `[-1.0, +1.0]` (`ticks: -1.0, -0.5, 0.0, +0.5, +1.0`).
  - Solid `1.25px` zero line (`--axis-zero`), dashed `±0.5` guide lines (`--grid-line`).
  - Interactive crosshair tooltip showing Date + each keyword's rolling 26-period `r` + full-window `Pearson r` / `Spearman ρ` summary pills in card header.
- **Panel 2B — Lead/Lag Cross-Correlation Bar Chart (`height: 310px` SVG):**
  - If multiple keywords are active, render compact color-coded keyword selector pills in the card header to focus 1 keyword cleanly (avoids cramped grouped bars).
  - X-axis categories: `-8`, `-4`, `-2`, `-1`, `0`, `+1`, `+2`, `+4`, `+8` (exact `SPEC.md` lag grid).
  - Y-axis: symmetric `[-1.0, +1.0]` (or padded `[-max(|r|)*1.2, +max(|r|)*1.2]` with minimum `±0.4` so subtle correlations remain readable).
  - Bar Styling:
    - Positive `r`: fill `color-mix(in srgb, var(--pos) 68%, transparent)` (or `--series-N` at `55%`); Negative `r`: `color-mix(in srgb, var(--neg) 68%, transparent)`.
    - **`best_lag` Peak Bar:** full `100%` opacity fill + `1.5px` high-contrast `--text-primary` stroke + floating bold mono value label (`+0.48`) directly above/below the bar.
    - Vertical subtle highlight column on `0` (`Coincident`).
  - Directional Footer Strip (`background: var(--bg-subtle); border-radius: var(--radius-sm); padding: 6px 10px; font-size: 11.5px; display: flex; justify-content: space-between;`):
    - Left: `← Lag < 0: Market Leads Search`
    - Right: `Lag > 0: Search Leads Market →`
  - Auto-computed insight badge in header: e.g. `Peak r = +0.48 at +1p (Search Leads)` or `Coincident (0p)` or `Market Leads (-2p)`.
- **No-Market Empty State (Panels 2A & 2B when `result.market === null`):**
  - Clean centered card inside the chart frame: subtle chart icon, message `"No market benchmark attached to this query."`, and 1-click quick-attach ticker pills (`SPY`, `QQQ`, `SOXX`, `MU`, `GLD`) that immediately load the overlay.

### 7.2 Full Distribution & Statistical Audit Table (`Panel 2C`)
- Full-width institutional audit card below the 2-column chart grid.
- Must render all 13 statistical columns required by `SPEC.md` (plus `Keyword` sticky left):
  `Keyword` | `Latest` | `Peak` | `Peak Date` | `% of Peak` | `Mean` | `Median` | `StdDev` | `Rolling Z` | `PIT Z` | `Pct` | `4P Mom` | `13P Mom` | `Non-Zero %`
- When `market` is active, include a compact toggle or secondary right-hand column group (`Pearson r`, `Spearman ρ`, `Δ Corr`, `Best Lag`) so users have full statistical audit parity in one table.
- Formatting rules:
  - Missing/null values render as muted `—` (never `NaN`, `null`, or `undefined`).
  - `Rolling Z` and `PIT Z`: signed 2-decimal (`+2.14`, `-0.82`), tinted with regime token when `|z| ≥ 1.25`.
  - `Pct` & `% of Peak` & `Non-Zero %`: 1-decimal `%` (`96.2%`, `16.8%`).
  - `4P Mom` & `13P Mom`: signed 1-decimal (`+18.0`, `-6.0`), colored `--pos` / `--neg`.
- Footer Causality Bar (`font-size: 11.5px; color: var(--text-muted); padding: 10px 14px; border-top: 1px solid var(--border-subtle); background: var(--bg-subtle);`):
  - `"Causality Guarantee: All rolling/PIT Z-scores, percentiles, moving averages, and market alignments are strictly backward-looking (t ≤ T, merge_asof backward)."`

---

## 8. Connection & On-Demand Fetch Modal

- Triggered by: (1) clicking the Top Bar Status Pill, or (2) clicking `Fetch Trends` for an uncached custom query while running in Static GitHub Pages mode without a configured Live API URL.
- **Container:** Fixed full-viewport backdrop (`--bg-backdrop`, `backdrop-filter: blur(4px)`, `z-index: 100`), centered card (`width: min(560px, calc(100vw - 24px)); background: var(--bg-elevated); border: 1px solid var(--border-default); border-radius: var(--radius-lg); box-shadow: var(--shadow-modal);`). Close via `×` button, `Escape` key, or backdrop click.
- **Modal Segmented Tabs (2 Options):**
  1. **Option A: Live FastAPI Backend (`Instant <3s`)**
     - URL `<input>` (`localStorage` key `gtrends_api_url`, default suggestion `http://localhost:8000`).
     - `Test Connection` button → calls `GET {url}/api/health` and renders an inline status banner (`✓ Connected · Live FastAPI v0.1.0` in `--pos` or clear error message in `--neg`).
     - Copyable 1-line terminal helper box (`background: var(--bg-subtle); font-family: var(--font-mono); font-size: 12px;`): `gtrends-dash serve --port 8000`.
     - Footer actions: `Disconnect (Static Mode)` (secondary) + `Save & Use Live API` (primary).
  2. **Option B: GitHub Actions On-Demand Fetch (`GitHub Pages`)**
     - Read-only summary pill box of the queued query (`Keywords`, `Timeframe`, `Geo`, `Scale`, `Ticker`) so the user verifies exact parameters before dispatching.
     - Optional **Fine-Grained PAT** `<input type="password">` (`localStorage` key `gtrends_gh_pat`, with Show/Hide toggle + `Clear PAT` button).
     - Security notice (`11.5px`, `--text-muted`): `"Optional PAT scoped solely to Actions: Read & Write on {repo}. Stored only in your browser's localStorage and sent directly to api.github.com."`
     - Actions:
       - Primary: `Dispatch GitHub Action Now` (fires `POST https://api.github.com/repos/{repo}/actions/workflows/on_demand_query.yml/dispatches` with `ref: "main"` and `inputs: { keywords, timeframe, geo, scale, ticker }`; on `204 No Content`, shows emerald confirmation banner + direct link to Actions runs page, noting Pages updates in ~60–90s).
       - Secondary (Zero-PAT Fallback): `Open GitHub Actions UI ↗` linking directly to `https://github.com/{repo}/actions/workflows/on_demand_query.yml`.

---

## 9. Interactive States, Loading & Error Handling

1. **Fetching State:** Overlay subtle translucent veil (`rgba(var(--bg-surface), 0.72)`) + crisp CSS spinner & elapsed counter (`Fetching Google Trends... 1.2s`) over the chart panel while keeping the Command Bar visible so context never jumps.
2. **Warnings / Toast Banner:** Dismissible inline alert strip right below the Command Bar (`--regime-elevated-bg` for warnings like Google Trends retry or missing market ticker; `--regime-breakout-bg` for hard fetch errors) with clear action (`Retry` or `Configure Connection`).
3. **Zero-Volume / Insufficient Data State:** If a keyword returns all zeros (`nonzero_pct === 0`) or `regime === "Insufficient"`, plot the flat zero baseline cleanly, display `Insufficient` neutral-dashed badge, and never throw `NaN` in SVG path coordinates.
4. **Client-Side CSV Export Contract:** In Static mode (or as instant fallback), generate a RFC-4180 CSV Blob matching `/api/export.csv` columns (`date,is_partial,<kw>_raw,<kw>_ma_4,<kw>_z_rolling,<kw>_z_pit,<kw>_pct_pit,market_close,market_indexed_100`) and trigger download named `google_trends_{slug}_{date}.csv`.
