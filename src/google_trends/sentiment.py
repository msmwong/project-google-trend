"""Strictly causal contextual news sentiment engine using time-sliced Google News RSS."""

from __future__ import annotations

import calendar
import hashlib
import json
import logging
import math
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import quote_plus

import requests

from google_trends.analytics import clean_float
from google_trends.config import CACHE_TTL_SECONDS, RAW_CACHE_DIR

logger = logging.getLogger(__name__)

GOOGLE_NEWS_RSS_URL = (
    "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
)

NEWS_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

SENTIMENT_SOURCE_LABEL = "Google News RSS (Time-Sliced Contextual Finance Lexicon)"

# ---------------------------------------------------------------------------
# Domain-tuned Finance & Macro Contextual Lexicon
# ---------------------------------------------------------------------------

# Multi-word phrases evaluated and masked BEFORE unigram scoring to avoid
# double-counting and to capture nuanced market idioms accurately.
PHRASE_LEXICON: list[tuple[str, float]] = [
    # Strongly bearish / skeptical market idioms
    ("become supercycle bust", -4.5),
    ("could become bust", -4.2),
    ("supercycle bust", -4.5),
    ("boom could become", -1.8),
    ("cracks emerge", -3.8),
    ("cracks in", -2.8),
    ("peak near", -3.4),
    ("nearing its peak", -3.2),
    ("past its peak", -3.2),
    ("already priced in", -2.6),
    ("priced in", -1.8),
    ("threats to", -2.6),
    ("threat to", -2.6),
    ("risk is rising", -3.2),
    ("rising risk", -2.8),
    ("risks rising", -2.8),
    ("significant risk", -2.6),
    ("when to worry", -2.6),
    ("reason to worry", -2.4),
    ("optimism plunges", -3.6),
    ("business conditions plummet", -3.8),
    ("conditions plummet", -3.4),
    ("ends the same", -2.2),
    ("party is over", -3.4),
    ("is it over", -2.6),
    ("nearing its end", -3.0),
    ("could end", -2.2),
    ("running out of steam", -3.0),
    ("losing steam", -2.8),
    ("faces headwinds", -2.6),
    ("facing headwinds", -2.6),
    ("misses expectations", -2.8),
    ("missed expectations", -2.8),
    ("cuts guidance", -3.0),
    ("cut guidance", -3.0),
    ("slashes forecast", -3.0),
    ("slashes target", -2.8),
    ("demand reduction", -2.2),
    ("downgrades to", -2.6),
    ("downgraded to", -2.6),
    ("to blame for", -2.2),
    ("bracing for", -2.4),
    ("brace for", -2.4),
    ("warns of", -2.5),
    ("warning of", -2.5),
    ("fears mount", -3.0),
    ("mounting fears", -3.0),
    ("under pressure", -2.2),
    ("bubble burst", -3.8),
    ("bursting bubble", -3.6),
    ("demand cools", -2.4),
    ("cooling demand", -2.4),
    ("could be coming", -1.6),
    ("risking __kw__", -2.6),
    ("__kw__ risk", -2.4),
    ("__kw__ risks", -2.4),
    ("risk of __kw__", -2.4),
    ("__kw__ fears", -3.0),
    ("__kw__ fear", -2.8),
    ("amid __kw__ fears", -3.0),
    ("__kw__ warning", -2.8),
    ("__kw__ threat", -2.8),
    ("__kw__ alarm", -2.8),
    ("__kw__ looms", -2.8),
    ("__kw__ looming", -2.8),
    ("__kw__ odds", -1.8),
    ("great __kw__ levels", -2.8),
    ("sell-off", -2.6),
    ("pull back", -1.6),
    ("pullback", -1.6),
    # Strongly bullish / reassuring market idioms
    ("no longer guarantee", +2.8),
    ("no longer guarantees", +2.8),
    ("isn't in a __kw__", +2.8),
    ("is not in a __kw__", +2.8),
    ("not in a __kw__", +2.8),
    ("avoid a __kw__", +2.8),
    ("avoid __kw__", +2.8),
    ("avoids __kw__", +2.8),
    ("avoiding __kw__", +2.8),
    ("dodge __kw__", +2.6),
    ("dodges __kw__", +2.6),
    ("dodging __kw__", +2.6),
    ("rules out __kw__", +2.8),
    ("ruled out __kw__", +2.8),
    ("no __kw__ in sight", +3.0),
    ("not worried", +2.4),
    ("recession-proof", +2.6),
    ("soft landing", +2.8),
    ("back in motion", +3.2),
    ("is back", +2.2),
    ("still has legs", +3.0),
    ("has legs", +2.4),
    ("built for the long haul", +3.0),
    ("for the long haul", +2.4),
    ("just getting started", +3.2),
    ("set to run", +2.8),
    ("takes shape", +2.0),
    ("taking shape", +2.0),
    ("most torque", +2.4),
    ("fueling a", +2.2),
    ("fueling the", +2.0),
    ("confirmed the", +2.4),
    ("confirms the", +2.4),
    ("strong demand", +2.8),
    ("soaring demand", +3.2),
    ("pricing power", +2.8),
    ("once-in-four-decades", +1.8),
    ("once-in-a-decade", +1.6),
    ("record high", +2.8),
    ("all-time high", +2.8),
    ("beats expectations", +2.8),
    ("beat expectations", +2.8),
    ("blowout earnings", +3.2),
    ("raises guidance", +3.0),
    ("raised guidance", +3.0),
    ("upgrades to buy", +3.0),
    ("upgraded to buy", +3.0),
    ("inflation cools", +2.4),
    ("cooling inflation", +2.4),
    ("rate cut hopes", +2.0),
    ("how to play", +1.4),
    ("focus on the", +1.2),
]

POSITIVE_UNIGRAMS: dict[str, float] = {
    "boom": 2.4,
    "booming": 2.4,
    "surge": 2.3,
    "surges": 2.3,
    "surging": 2.3,
    "rally": 2.2,
    "rallies": 2.2,
    "rallying": 2.2,
    "shortage": 1.6,
    "shortages": 1.6,
    "soar": 2.4,
    "soars": 2.4,
    "soaring": 2.4,
    "torque": 2.0,
    "record": 1.5,
    "upgrade": 2.2,
    "upgrades": 2.2,
    "upgraded": 2.2,
    "outperform": 2.2,
    "outperforms": 2.2,
    "outperforming": 2.2,
    "resilient": 2.0,
    "resilience": 2.0,
    "expansion": 1.8,
    "expanding": 1.8,
    "breakout": 2.2,
    "bullish": 2.6,
    "bull": 1.6,
    "fueling": 2.0,
    "fuels": 1.8,
    "fueled": 1.8,
    "accelerate": 2.0,
    "accelerates": 2.0,
    "accelerating": 2.0,
    "reaccelerate": 2.4,
    "reaccelerates": 2.4,
    "reaccelerating": 2.4,
    "upside": 2.2,
    "growth": 1.5,
    "growing": 1.4,
    "strong": 1.6,
    "stronger": 1.8,
    "strength": 1.7,
    "robust": 1.8,
    "momentum": 1.6,
    "tailwind": 2.0,
    "tailwinds": 2.0,
    "confirm": 1.4,
    "confirmed": 1.6,
    "confirms": 1.6,
    "spark": 1.6,
    "sparks": 1.8,
    "sparked": 1.6,
    "supercharge": 2.4,
    "supercharged": 2.4,
    "supercharging": 2.4,
    "underestimating": 2.0,
    "underestimated": 2.0,
    "opportunity": 1.5,
    "opportunities": 1.5,
    "optimism": 1.6,
    "optimistic": 1.8,
    "rebound": 1.8,
    "rebounds": 1.8,
    "rebounding": 1.8,
    "recovery": 1.8,
    "recovering": 1.8,
    "beats": 1.8,
    "beat": 1.5,
    "gains": 1.6,
    "gain": 1.4,
    "winning": 1.6,
    "winners": 1.6,
    "winner": 1.5,
    "profit": 1.4,
    "profits": 1.5,
    "profitable": 1.6,
    "bright": 1.4,
    "brighter": 1.6,
    "relief": 1.6,
    "easing": 1.4,
    "eases": 1.4,
    "mania": 1.0,
    "supercycle": 1.2,
    "unstoppable": 2.2,
    "thriving": 2.0,
    "boost": 1.8,
    "boosts": 1.8,
    "boosted": 1.8,
    "boosting": 1.8,
    "jump": 1.5,
    "jumps": 1.5,
    "climb": 1.4,
    "climbs": 1.4,
    "climbing": 1.4,
}

NEGATIVE_UNIGRAMS: dict[str, float] = {
    "bust": -3.0,
    "busts": -3.0,
    "cracks": -2.8,
    "crack": -2.2,
    "oversupply": -2.6,
    "glut": -2.6,
    "bubble": -2.4,
    "crash": -3.0,
    "crashes": -3.0,
    "crashing": -3.0,
    "slump": -2.6,
    "slumps": -2.6,
    "slumping": -2.6,
    "decline": -2.0,
    "declines": -2.0,
    "declining": -2.0,
    "fear": -2.2,
    "fears": -2.4,
    "feared": -2.0,
    "fearful": -2.2,
    "threat": -2.4,
    "threats": -2.5,
    "threaten": -2.2,
    "threatens": -2.2,
    "warning": -2.2,
    "warnings": -2.2,
    "warns": -2.2,
    "warn": -2.0,
    "risk": -1.8,
    "risks": -1.8,
    "risky": -2.0,
    "risking": -2.2,
    "slowdown": -2.4,
    "slowing": -2.0,
    "slows": -2.0,
    "downturn": -2.6,
    "downturns": -2.6,
    "fading": -2.2,
    "fade": -2.0,
    "fades": -2.0,
    "ending": -1.8,
    "ailing": -2.4,
    "slip": -1.8,
    "slips": -1.8,
    "slipping": -1.8,
    "plunge": -2.8,
    "plunges": -2.8,
    "plunging": -2.8,
    "plummet": -3.0,
    "plummets": -3.0,
    "plummeting": -3.0,
    "selloff": -2.6,
    "bearish": -2.8,
    "bear": -1.6,
    "headwind": -2.2,
    "headwinds": -2.2,
    "weakness": -2.2,
    "weak": -2.0,
    "weaker": -2.2,
    "weakening": -2.2,
    "downside": -2.2,
    "concern": -1.8,
    "concerns": -1.8,
    "concerned": -1.8,
    "worried": -2.0,
    "worry": -2.0,
    "worries": -2.0,
    "skepticism": -2.2,
    "skeptical": -2.2,
    "doubt": -2.0,
    "doubts": -2.0,
    "downgrade": -2.4,
    "downgrades": -2.4,
    "downgraded": -2.4,
    "tumble": -2.5,
    "tumbles": -2.5,
    "tumbling": -2.5,
    "drop": -1.8,
    "drops": -1.8,
    "dropping": -1.8,
    "fall": -1.6,
    "falls": -1.6,
    "falling": -1.8,
    "contraction": -2.4,
    "contracting": -2.2,
    "layoff": -2.4,
    "layoffs": -2.4,
    "crisis": -2.8,
    "pain": -2.0,
    "trouble": -2.0,
    "troubled": -2.2,
    "fragile": -2.0,
    "vulnerability": -2.0,
    "vulnerable": -2.0,
    "stall": -2.0,
    "stalls": -2.0,
    "stalling": -2.0,
    "stagnant": -2.2,
    "stagnation": -2.2,
    "pressure": -1.5,
    "pressured": -1.8,
    "strain": -1.8,
    "strained": -1.8,
    "bleak": -2.5,
    "grim": -2.5,
    "dismal": -2.5,
    "alarm": -2.2,
    "alarming": -2.4,
    "danger": -2.4,
    "dangerous": -2.4,
    "turmoil": -2.6,
    "shock": -2.2,
    "shocks": -2.2,
    "panic": -2.8,
    "blame": -1.8,
    "overheated": -2.2,
    "overvalued": -2.2,
    "overbought": -1.8,
    "peak": -1.5,
    "peaked": -2.2,
    "peaking": -2.0,
    "dilemma": -1.2,
    "hurt": -1.8,
    "hurts": -1.8,
    "hurting": -1.8,
    "hit": -1.2,
    "hits": -1.2,
    "drag": -1.8,
    "drags": -1.8,
    "recede": -1.2,
}

NEGATION_CUES: set[str] = {
    "not",
    "no",
    "never",
    "without",
    "isn't",
    "isnt",
    "aren't",
    "arent",
    "won't",
    "wont",
    "don't",
    "dont",
    "doesn't",
    "doesnt",
    "cannot",
    "can't",
    "cant",
    "avoid",
    "avoids",
    "avoiding",
    "neither",
    "nor",
    "unlikely",
    "hardly",
    "barely",
}

QUESTION_SKEPTICISM_CUES: set[str] = {
    "peak",
    "peaked",
    "peaking",
    "over",
    "end",
    "ending",
    "bubble",
    "bust",
    "threat",
    "threats",
    "risk",
    "risks",
    "risking",
    "slowdown",
    "sustainable",
    "priced",
    "worry",
    "blame",
    "fading",
    "last",
    "dead",
    "finished",
    "already",
    "cool",
    "cooling",
}

_CLAUSE_BREAK_RE = re.compile(r"[.,;:!?—–|]")
_TOKEN_RE = re.compile(r"__kw__|[a-z]+(?:'[a-z]+)?|[.,;:!?—–|]")


class SentimentClientError(RuntimeError):
    """Raised when Google News RSS sentiment fetching fails completely."""


@dataclass
class NewsHeadline:
    """Single deduplicated, scored news headline."""

    date: str
    title: str
    publisher: str
    url: str
    score: float
    label: str


def classify_sentiment(score: float | None) -> str:
    """Classify contextual sentiment score (-100..+100) into SPEC.md regime labels."""
    val = clean_float(score)
    if val is None:
        return "No Data"
    if val >= 30.0:
        return "Bullish"
    if val >= 10.0:
        return "Positive"
    if val > -10.0:
        return "Neutral"
    if val > -30.0:
        return "Negative"
    return "Bearish"


def _normalize_text(text: str) -> str:
    return (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2014", " — ")
        .replace("\u2013", " – ")
        .lower()
    )


def _mask_target_keyword(normalized_text: str, keyword: str) -> str:
    """Mask occurrences of the target keyword so intrinsic polarity does not bias context."""
    kw_clean = _normalize_text(keyword).strip()
    if not kw_clean:
        return normalized_text

    # Build flexible pattern matching optional quotes/hyphens between keyword tokens
    words = [re.escape(w) for w in re.split(r"[\s\-]+", kw_clean) if w]
    if not words:
        return normalized_text

    if len(words) == 1:
        pattern = rf"\b{words[0]}(?:s|'s)?\b"
    else:
        sep = r'[\s"\'\-]+'
        pattern = rf"\b{sep.join(words)}(?:s|'s)?\b"

    masked = re.sub(pattern, " __kw__ ", normalized_text)
    return re.sub(r"\s+", " ", masked).strip()


def score_headline(title: str, keyword: str = "") -> float:
    """Score a news headline's contextual polarity on [-100.0, +100.0].

    Target-keyword occurrences are masked prior to scoring so the score reflects
    surrounding narrative framing rather than intrinsic polarity of `keyword`.
    """
    if not title or not title.strip():
        return 0.0

    norm = _normalize_text(title)
    has_question = "?" in norm
    masked = _mask_target_keyword(norm, keyword)

    raw_score = 0.0
    working = masked

    # 1. Domain phrase overrides (longest/most specific phrases first)
    for phrase, weight in PHRASE_LEXICON:
        phrase_pat = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
        matches = re.findall(phrase_pat, working)
        if matches:
            raw_score += weight * len(matches)
            # Consume matched phrase to avoid double-counting its unigrams
            working = re.sub(phrase_pat, " __phr__ ", working)

    # 2. Unigram scoring with 3-token negation window (reset at clause punctuation)
    tokens = _TOKEN_RE.findall(working)
    negation_countdown = 0

    for tok in tokens:
        if _CLAUSE_BREAK_RE.fullmatch(tok):
            negation_countdown = 0
            continue
        if tok in ("__kw__", "__phr__"):
            continue
        if tok in NEGATION_CUES:
            negation_countdown = 3
            continue

        val = POSITIVE_UNIGRAMS.get(tok)
        if val is None:
            val = NEGATIVE_UNIGRAMS.get(tok)

        if val is not None:
            if negation_countdown > 0:
                raw_score += -0.85 * val
                negation_countdown = 0
            else:
                raw_score += val
        elif negation_countdown > 0:
            negation_countdown -= 1

    # 3. Rhetorical question skepticism penalty (only when skepticism cues are present)
    if has_question:
        masked_words = set(re.findall(r"[a-z]+", masked))
        if masked_words & QUESTION_SKEPTICISM_CUES:
            raw_score -= 1.4

    bounded = 100.0 * math.tanh(raw_score / 4.5)
    return float(max(-100.0, min(100.0, bounded)))


def split_headline_and_publisher(raw_title: str, source_tag: str = "") -> tuple[str, str]:
    """Split Google News RSS 'Headline - Publisher' titles cleanly."""
    clean_raw = " ".join((raw_title or "").split())
    pub = " ".join((source_tag or "").split())
    if " - " in clean_raw:
        head, tail = clean_raw.rsplit(" - ", 1)
        if head.strip():
            if not pub:
                pub = tail.strip()
            return head.strip(), pub
    return clean_raw, pub or "Google News"


def build_date_slices(
    start_date_str: str,
    end_date_str: str,
    timeframe: str = "today 5-y",
) -> list[tuple[str, str]]:
    """Create time-sliced (after, before) windows covering the query span."""
    start_dt = date.fromisoformat(start_date_str)
    # Extend end bound past latest partial bar so headlines up to today are captured
    today_plus_1 = datetime.now(timezone.utc).date() + timedelta(days=1)
    end_dt = max(date.fromisoformat(end_date_str) + timedelta(days=7), today_plus_1)
    if end_dt <= start_dt:
        end_dt = start_dt + timedelta(days=7)

    total_days = (end_dt - start_dt).days

    if timeframe == "today 3-m":
        n_slices = 3
    elif timeframe == "today 12-m":
        n_slices = 6
    elif timeframe == "all":
        # Annual slices for recent 6 years + 2-year slices before that (~14 slices)
        slices: list[tuple[str, str]] = []
        cursor = start_dt
        recent_cutoff = date(max(start_dt.year, end_dt.year - 5), 1, 1)
        while cursor < end_dt:
            step_days = 365 if cursor >= recent_cutoff else 730
            nxt = min(end_dt, cursor + timedelta(days=step_days))
            slices.append((cursor.isoformat(), nxt.isoformat()))
            cursor = nxt
        return slices
    else:
        # today 5-y: 8 half-year slices for first ~4 years + 4 quarterly slices for most recent year
        recent_start = max(start_dt, end_dt - timedelta(days=365))
        slices = []
        if recent_start > start_dt:
            early_days = (recent_start - start_dt).days
            early_n = max(1, min(8, round(early_days / 182.5)))
            for i in range(early_n):
                s = start_dt + timedelta(days=round(early_days * i / early_n))
                e = start_dt + timedelta(days=round(early_days * (i + 1) / early_n))
                if e > s:
                    slices.append((s.isoformat(), e.isoformat()))
        late_days = (end_dt - recent_start).days
        late_n = 4
        for i in range(late_n):
            s = recent_start + timedelta(days=round(late_days * i / late_n))
            e = recent_start + timedelta(days=round(late_days * (i + 1) / late_n))
            if e > s:
                slices.append((s.isoformat(), e.isoformat()))
        return slices

    out: list[tuple[str, str]] = []
    for i in range(n_slices):
        s = start_dt + timedelta(days=round(total_days * i / n_slices))
        e = start_dt + timedelta(days=round(total_days * (i + 1) / n_slices))
        if e > s:
            out.append((s.isoformat(), e.isoformat()))
    return out or [(start_dt.isoformat(), end_dt.isoformat())]


def _bar_end_date(bar_start: date, frequency: str) -> date:
    """Deterministic causal bar end date depending ONLY on bar_start and frequency."""
    freq = (frequency or "weekly").lower()
    if freq == "daily":
        return bar_start
    if freq == "monthly":
        last_day = calendar.monthrange(bar_start.year, bar_start.month)[1]
        return date(bar_start.year, bar_start.month, last_day)
    # weekly: Google Trends weekly bar starts Sunday -> covers 7 days through Saturday
    return bar_start + timedelta(days=6)


def _decay_params(frequency: str) -> tuple[float, int]:
    """Return (half_life_bars, stale_threshold_bars) for strictly causal sentiment smoothing."""
    freq = (frequency or "weekly").lower()
    if freq == "daily":
        return 14.0, 60
    if freq == "monthly":
        return 3.0, 12
    return 6.0, 26


def align_sentiment_to_bars(
    articles: Sequence[NewsHeadline | dict[str, Any]],
    dates: Sequence[str],
    frequency: str = "weekly",
) -> dict[str, Any]:
    """Strictly causal alignment of dated scored headlines onto Google Trends bars.

    Zero-look-ahead guarantee:
    - Each bar `t` covers `[dates[t], bar_end_date(dates[t], frequency)]` (depending ONLY on `dates[t]`).
    - An article published on date `d` (within the window `d >= dates[0]`) is assigned to
      the FIRST bar `t` with `bar_end_date[t] >= d`. Future articles with `d > bar_end_date[t]`
      can NEVER influence bar `t`.
    - `sentiment[t]` is a strictly causal volume-weighted exponentially decaying score using
      ONLY bars `<= t` (half-life 6 weekly / 14 daily / 3 monthly; gently decays toward 0
      when coverage dries up beyond 26 periods for weekly).
    """
    n = len(dates)
    if n == 0:
        return {
            "sentiment": [],
            "sentiment_raw": [],
            "article_count": [],
            "in_window_articles": [],
        }

    bar_starts = [date.fromisoformat(d) for d in dates]
    bar_ends = [_bar_end_date(d, frequency) for d in bar_starts]
    window_start = bar_starts[0]
    window_end = bar_ends[-1]

    bar_scores: list[list[float]] = [[] for _ in range(n)]
    in_window: list[dict[str, Any]] = []

    for art in articles:
        if isinstance(art, NewsHeadline):
            art_dict = {
                "date": art.date,
                "title": art.title,
                "publisher": art.publisher,
                "url": art.url,
                "score": float(art.score),
                "label": art.label,
            }
        else:
            art_dict = dict(art)

        d_str = art_dict.get("date")
        sc = clean_float(art_dict.get("score"))
        if not d_str or sc is None:
            continue
        try:
            d_obj = date.fromisoformat(str(d_str)[:10])
        except ValueError:
            continue

        if d_obj < window_start or d_obj > window_end:
            continue

        # Binary search for first bar t with bar_ends[t] >= d_obj
        lo, hi = 0, n - 1
        target_idx = -1
        while lo <= hi:
            mid = (lo + hi) // 2
            if bar_ends[mid] >= d_obj:
                target_idx = mid
                hi = mid - 1
            else:
                lo = mid + 1

        if 0 <= target_idx < n:
            bar_scores[target_idx].append(sc)
            in_window.append(art_dict)

    half_life, stale_threshold = _decay_params(frequency)
    lam = 0.5 ** (1.0 / half_life)

    sentiment_raw: list[float | None] = [None] * n
    article_count: list[int] = [0] * n
    sentiment: list[float | None] = [None] * n

    weighted_sum = 0.0
    weighted_cnt = 0.0
    bars_since_article: int | None = None

    for t in range(n):
        scores_t = bar_scores[t]
        cnt_t = len(scores_t)
        article_count[t] = cnt_t

        # Strictly causal decay of prior state by 1 period
        weighted_sum *= lam
        weighted_cnt *= lam

        if cnt_t > 0:
            mean_t = sum(scores_t) / cnt_t
            sentiment_raw[t] = clean_float(mean_t)
            weighted_sum += sum(scores_t)
            weighted_cnt += float(cnt_t)
            bars_since_article = 0
        elif bars_since_article is not None:
            bars_since_article += 1

        if bars_since_article is not None and weighted_cnt > 0.0:
            val = weighted_sum / weighted_cnt
            if bars_since_article > stale_threshold:
                val *= 0.5 ** ((bars_since_article - stale_threshold) / half_life)
            sentiment[t] = clean_float(max(-100.0, min(100.0, val)))

    return {
        "sentiment": sentiment,
        "sentiment_raw": sentiment_raw,
        "article_count": article_count,
        "in_window_articles": in_window,
    }


def select_evidence_headlines(
    articles: Sequence[NewsHeadline | dict[str, Any]],
    peak_date: str | None = None,
    max_items: int = 24,
) -> list[dict[str, Any]]:
    """Curate up to `max_items` deduplicated representative headlines across 4 buckets.

    Buckets:
    - `recent` (latest 8)
    - `peak_window` (within peak_date +/- 45 days, up to 6)
    - `most_positive` (top 5 with score > 0)
    - `most_negative` (bottom 5 with score < 0)
    """
    normalized: list[dict[str, Any]] = []
    for art in articles:
        if isinstance(art, NewsHeadline):
            normalized.append(
                {
                    "date": art.date,
                    "title": art.title,
                    "publisher": art.publisher,
                    "url": art.url,
                    "score": round(float(art.score), 1),
                    "label": art.label,
                }
            )
        else:
            sc = clean_float(art.get("score"))
            if sc is None:
                continue
            normalized.append(
                {
                    "date": str(art.get("date", "")),
                    "title": str(art.get("title", "")),
                    "publisher": str(art.get("publisher", "Google News")),
                    "url": str(art.get("url", "")),
                    "score": round(sc, 1),
                    "label": str(art.get("label") or classify_sentiment(sc)),
                }
            )

    if not normalized:
        return []

    def _dedup_key(item: dict[str, Any]) -> tuple[str, str]:
        return (re.sub(r"[^a-z0-9]+", " ", item["title"].lower()).strip(), item["date"])

    selected: dict[tuple[str, str], dict[str, Any]] = {}

    def _add(items: list[dict[str, Any]], bucket: str, limit: int) -> None:
        added = 0
        for item in items:
            if added >= limit or len(selected) >= max_items:
                break
            k = _dedup_key(item)
            if k in selected:
                continue
            entry = dict(item)
            entry["bucket"] = bucket
            selected[k] = entry
            added += 1

    # 1. Recent (latest 8)
    by_recent = sorted(normalized, key=lambda x: (x["date"], abs(x["score"])), reverse=True)
    _add(by_recent, "recent", 8)

    # 2. Peak window (+/- 45 days around peak_date, up to 6)
    if peak_date:
        try:
            pk = date.fromisoformat(peak_date)
            near_peak: list[tuple[int, float, dict[str, Any]]] = []
            for item in normalized:
                try:
                    d_obj = date.fromisoformat(item["date"])
                except ValueError:
                    continue
                dist = abs((d_obj - pk).days)
                if dist <= 45:
                    near_peak.append((dist, -abs(item["score"]), item))
            near_peak.sort(key=lambda tup: (tup[0], tup[1]))
            _add([tup[2] for tup in near_peak], "peak_window", 6)
        except ValueError:
            pass

    # 3. Most positive (top 5 with score > 0)
    pos_items = sorted(
        [x for x in normalized if x["score"] > 0.0],
        key=lambda x: (x["score"], x["date"]),
        reverse=True,
    )
    _add(pos_items, "most_positive", 5)

    # 4. Most negative (bottom 5 with score < 0)
    neg_items = sorted(
        [x for x in normalized if x["score"] < 0.0],
        key=lambda x: (x["score"], x["date"]),
    )
    _add(neg_items, "most_negative", 5)

    curated = list(selected.values())
    curated.sort(key=lambda x: (x["date"], abs(x["score"])), reverse=True)
    return curated[:max_items]


class GoogleNewsSentimentClient:
    """Time-sliced Google News RSS fetcher with parallel slices and SHA-256 disk caching."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        cache_ttl_seconds: int = CACHE_TTL_SECONDS,
        timeout: float = 12.0,
        max_workers: int = 4,
        session: requests.Session | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else RAW_CACHE_DIR
        self.cache_ttl_seconds = cache_ttl_seconds
        self.timeout = timeout
        self.max_workers = max_workers
        self.session = session
        self._session_refreshed_keys: set[str] = set()

    def _cache_key(
        self,
        keyword: str,
        start_date: str,
        end_date: str,
        timeframe: str,
    ) -> str:
        raw = json.dumps(
            {
                "keyword": keyword.strip().lower(),
                "start_date": start_date,
                "end_date": end_date,
                "timeframe": timeframe,
                "v": 1,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / f"news_{key[:24]}.json"

    def _read_cache(self, key: str, refresh: bool) -> list[dict[str, Any]] | None:
        path = self._cache_path(key)
        if not path.exists():
            return None
        if refresh and key not in self._session_refreshed_keys:
            return None
        try:
            age = time.time() - path.stat().st_mtime
            if not refresh and age > self.cache_ttl_seconds:
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("articles"), list):
                return data["articles"]
        except (OSError, json.JSONDecodeError):
            return None
        return None

    def _write_cache(self, key: str, keyword: str, articles: list[dict[str, Any]]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "keyword": keyword,
            "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "articles": articles,
        }
        self._cache_path(key).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        self._session_refreshed_keys.add(key)

    def _fetch_slice(
        self,
        keyword: str,
        after_date: str,
        before_date: str,
    ) -> list[dict[str, str]]:
        q = f'"{keyword}" after:{after_date} before:{before_date}'
        url = GOOGLE_NEWS_RSS_URL.format(query=quote_plus(q))
        http = self.session or requests
        resp = http.get(url, headers=NEWS_HEADERS, timeout=self.timeout)
        if resp.status_code != 200:
            raise SentimentClientError(
                f"Google News RSS returned HTTP {resp.status_code} for {q}"
            )
        try:
            root = ET.fromstring(resp.text)
        except ET.ParseError as exc:
            raise SentimentClientError(f"Invalid XML from Google News RSS: {exc}") from exc

        rows: list[dict[str, str]] = []
        for item in root.findall(".//item"):
            raw_title = item.findtext("title") or ""
            link = (item.findtext("link") or "").strip()
            pub_raw = item.findtext("pubDate") or ""
            source_el = item.find("source")
            source_text = source_el.text if (source_el is not None and source_el.text) else ""
            if not raw_title or not pub_raw:
                continue
            try:
                dt_obj = parsedate_to_datetime(pub_raw)
                if dt_obj.tzinfo is None:
                    dt_obj = dt_obj.replace(tzinfo=timezone.utc)
                date_str = dt_obj.astimezone(timezone.utc).strftime("%Y-%m-%d")
            except (TypeError, ValueError):
                continue

            clean_title, publisher = split_headline_and_publisher(raw_title, source_text)
            if not clean_title:
                continue
            rows.append(
                {
                    "date": date_str,
                    "title": clean_title,
                    "publisher": publisher,
                    "url": link,
                }
            )
        return rows

    def fetch_scored_headlines(
        self,
        keyword: str,
        start_date: str,
        end_date: str,
        timeframe: str = "today 5-y",
        refresh: bool = False,
    ) -> list[NewsHeadline]:
        """Fetch, deduplicate, and score dated headlines for `keyword` over `[start_date, end_date]`."""
        key = self._cache_key(keyword, start_date, end_date, timeframe)
        raw_articles = self._read_cache(key, refresh=refresh)

        if raw_articles is None:
            slices = build_date_slices(start_date, end_date, timeframe=timeframe)
            fetched_rows: list[dict[str, str]] = []
            slice_errors: list[str] = []

            if len(slices) == 1 or self.max_workers <= 1:
                for after_d, before_d in slices:
                    try:
                        fetched_rows.extend(self._fetch_slice(keyword, after_d, before_d))
                    except Exception as exc:
                        slice_errors.append(str(exc))
            else:
                with ThreadPoolExecutor(max_workers=min(self.max_workers, len(slices))) as pool:
                    futures = {
                        pool.submit(self._fetch_slice, keyword, after_d, before_d): (after_d, before_d)
                        for after_d, before_d in slices
                    }
                    for fut in as_completed(futures):
                        try:
                            fetched_rows.extend(fut.result())
                        except Exception as exc:
                            slice_errors.append(str(exc))

            if not fetched_rows and len(slice_errors) == len(slices):
                raise SentimentClientError(
                    f"All {len(slices)} Google News RSS slices failed for '{keyword}': {slice_errors[0]}"
                )

            # Deduplicate by normalized title + UTC date
            deduped: list[dict[str, Any]] = []
            seen: set[tuple[str, str]] = set()
            for row in sorted(fetched_rows, key=lambda r: (r["date"], r["title"])):
                norm_key = (
                    re.sub(r"[^a-z0-9]+", " ", row["title"].lower()).strip(),
                    row["date"],
                )
                if not norm_key[0] or norm_key in seen:
                    continue
                seen.add(norm_key)
                deduped.append(row)

            self._write_cache(key, keyword, deduped)
            raw_articles = deduped

        scored: list[NewsHeadline] = []
        for row in raw_articles:
            sc = score_headline(row["title"], keyword=keyword)
            scored.append(
                NewsHeadline(
                    date=row["date"],
                    title=row["title"],
                    publisher=row.get("publisher", "Google News"),
                    url=row.get("url", ""),
                    score=sc,
                    label=classify_sentiment(sc),
                )
            )
        return scored
