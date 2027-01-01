"""Configuration, defaults, flagship presets, and input validation."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from google_trends import __version__

VERSION = __version__
REPO_SLUG = "msmwong/project-google-trend"
DEFAULT_PRESET_ID = "recession_vs_memory"
CACHE_TTL_SECONDS = 6 * 3600  # 6 hours

MAX_KEYWORDS = 5
MAX_KEYWORD_LENGTH = 100


def get_project_root() -> Path:
    """Resolve the project root directory (overrideable via GTRENDS_PROJECT_ROOT)."""
    env_root = os.environ.get("GTRENDS_PROJECT_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = get_project_root()
DATA_DIR = PROJECT_ROOT / "data"
RAW_CACHE_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
STATE_DIR = DATA_DIR / "state"
DIST_DIR = PROJECT_ROOT / "dist"
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

PRESETS_PAYLOAD_PATH = PROCESSED_DIR / "presets_payload.json"
CUSTOM_QUERIES_PATH = STATE_DIR / "custom_queries.json"
DASHBOARD_TEMPLATE_PATH = TEMPLATES_DIR / "dashboard.html"

SUPPORTED_TIMEFRAMES: list[dict[str, str]] = [
    {"id": "today 3-m", "label": "3M (Daily)"},
    {"id": "today 12-m", "label": "1Y (Weekly)"},
    {"id": "today 5-y", "label": "5Y (Weekly)"},
    {"id": "all", "label": "All Since 2004 (Monthly)"},
]
TIMEFRAME_IDS: set[str] = {item["id"] for item in SUPPORTED_TIMEFRAMES}

SUPPORTED_SCALES: tuple[str, ...] = ("independent", "shared")

SUPPORTED_GEOS: list[dict[str, str]] = [
    {"code": "", "label": "Worldwide"},
    {"code": "US", "label": "United States"},
    {"code": "HK", "label": "Hong Kong"},
    {"code": "GB", "label": "United Kingdom"},
    {"code": "CN", "label": "China"},
    {"code": "JP", "label": "Japan"},
    {"code": "KR", "label": "South Korea"},
    {"code": "TW", "label": "Taiwan"},
    {"code": "DE", "label": "Germany"},
    {"code": "SG", "label": "Singapore"},
]
GEO_LABELS: dict[str, str] = {item["code"]: item["label"] for item in SUPPORTED_GEOS}

QUICK_TICKERS: list[str] = [
    "SPY",
    "QQQ",
    "SOXX",
    "MU",
    "NVDA",
    "GLD",
    "^TNX",
    "HYG",
    "TLT",
    "",
]

FLAGSHIP_PRESETS: list[dict[str, Any]] = [
    {
        "id": "recession",
        "title": "Recession",
        "description": "Global recession search interest vs S&P 500 ETF (SPY)",
        "keywords": ["Recession"],
        "timeframe": "today 5-y",
        "geo": "",
        "scale": "independent",
        "ticker": "SPY",
    },
    {
        "id": "memory_supercycle",
        "title": "Memory Supercycle",
        "description": "Semiconductor memory cycle search attention vs Micron (MU)",
        "keywords": ["Memory Supercycle"],
        "timeframe": "today 5-y",
        "geo": "",
        "scale": "independent",
        "ticker": "MU",
    },
    {
        "id": "recession_vs_memory",
        "title": "Recession vs Memory Supercycle",
        "description": (
            "Independent-scale macro fear vs semiconductor memory supercycle "
            "attention overlaid with PHLX Semiconductor ETF (SOXX)"
        ),
        "keywords": ["Recession", "Memory Supercycle"],
        "timeframe": "today 5-y",
        "geo": "",
        "scale": "independent",
        "ticker": "SOXX",
    },
    {
        "id": "ai_semis",
        "title": "AI & Memory Cycle",
        "description": "AI infrastructure & HBM memory cycle attention vs NVIDIA (NVDA)",
        "keywords": ["AI bubble", "HBM memory", "Memory Supercycle"],
        "timeframe": "today 5-y",
        "geo": "",
        "scale": "independent",
        "ticker": "NVDA",
    },
    {
        "id": "macro_fears",
        "title": "Macro Risk Fears",
        "description": "US macro stress terms — Recession, Inflation, Stagflation vs SPY",
        "keywords": ["Recession", "Inflation", "Stagflation"],
        "timeframe": "today 5-y",
        "geo": "US",
        "scale": "independent",
        "ticker": "SPY",
    },
    {
        "id": "fed_gold",
        "title": "Fed & Gold",
        "description": "Monetary easing & gold search demand vs SPDR Gold Shares (GLD)",
        "keywords": ["Fed rate cut", "Gold price"],
        "timeframe": "today 5-y",
        "geo": "",
        "scale": "independent",
        "ticker": "GLD",
    },
    {
        "id": "short_squeeze",
        "title": "Short Squeeze",
        "description": "Global short squeeze search interest & sentiment vs S&P 500 ETF (SPY)",
        "keywords": ["Short Squeeze"],
        "timeframe": "today 5-y",
        "geo": "",
        "scale": "independent",
        "ticker": "SPY",
    },
    {
        "id": "memory_trade",
        "title": "Memory Trade",
        "description": "Memory trade search attention & sentiment vs Micron (MU)",
        "keywords": ["Memory Trade"],
        "timeframe": "today 5-y",
        "geo": "",
        "scale": "independent",
        "ticker": "MU",
    },
]

_GEO_RE = re.compile(r"^[A-Z]{2}$")
_TICKER_RE = re.compile(r"^[A-Za-z0-9^.\-=_]{1,20}$")


def geo_label(code: str) -> str:
    """Return human-readable label for a geography code."""
    normalized = (code or "").strip().upper()
    if normalized in GEO_LABELS:
        return GEO_LABELS[normalized]
    return normalized or "Worldwide"


def parse_keywords(raw_keywords: str | list[str]) -> list[str]:
    """Parse and validate 1..5 unique non-empty keywords."""
    if isinstance(raw_keywords, str):
        parts = [item.strip() for item in raw_keywords.split(",")]
    else:
        parts = [str(item).strip() for item in raw_keywords]

    cleaned: list[str] = []
    seen_lower: set[str] = set()
    for kw in parts:
        if not kw:
            continue
        if len(kw) > MAX_KEYWORD_LENGTH:
            raise ValueError(
                f"Keyword '{kw[:24]}...' exceeds maximum length of {MAX_KEYWORD_LENGTH} characters."
            )
        key = kw.casefold()
        if key not in seen_lower:
            seen_lower.add(key)
            cleaned.append(kw)

    if not cleaned:
        raise ValueError("At least one non-empty keyword is required.")
    if len(cleaned) > MAX_KEYWORDS:
        raise ValueError(f"At most {MAX_KEYWORDS} keywords are allowed per query.")
    return cleaned


def validate_timeframe(timeframe: str) -> str:
    """Validate and return a supported Google Trends timeframe."""
    tf = (timeframe or "").strip()
    if tf not in TIMEFRAME_IDS:
        allowed = ", ".join(sorted(TIMEFRAME_IDS))
        raise ValueError(f"Unsupported timeframe '{tf}'. Allowed values: {allowed}.")
    return tf


def validate_geo(geo: str) -> str:
    """Validate and return an uppercase 2-letter ISO geo code or empty string."""
    g = (geo or "").strip().upper()
    if g == "":
        return ""
    if not _GEO_RE.match(g):
        raise ValueError(
            f"Invalid geo '{geo}'. Expected empty string (Worldwide) or 2-letter ISO code (e.g. US, HK)."
        )
    return g


def validate_scale(scale: str) -> str:
    """Validate and return scale mode ('independent' or 'shared')."""
    s = (scale or "").strip().lower()
    if s not in SUPPORTED_SCALES:
        allowed = ", ".join(SUPPORTED_SCALES)
        raise ValueError(f"Unsupported scale '{scale}'. Allowed values: {allowed}.")
    return s


def validate_ticker(ticker: str | None) -> str:
    """Validate and normalize an optional Yahoo Finance market ticker."""
    t = (ticker or "").strip().upper()
    if not t:
        return ""
    if not _TICKER_RE.match(t):
        raise ValueError(
            f"Invalid market ticker '{ticker}'. Use standard Yahoo Finance symbols (e.g. SPY, MU, ^TNX)."
        )
    return t


def slugify(text: str) -> str:
    """Convert arbitrary text into a safe lowercase identifier."""
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug or "custom_query"
