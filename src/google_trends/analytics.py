"""Strictly causal (zero-look-ahead) quantitative analytics for Google Trends series."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
from scipy.stats import spearmanr

LEAD_LAG_OFFSETS: list[int] = [-8, -4, -2, -1, 0, 1, 2, 4, 8]
ZERO_STD_EPS = 1e-12


def clean_float(val: Any) -> float | None:
    """Convert numeric value to finite Python float, or None if NaN/Inf/missing."""
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def select_rolling_params(
    frequency: str,
    n_obs: int,
    timeframe: str | None = None,
) -> tuple[int, int]:
    """Select (rolling_window, min_periods) deterministically from frequency & timeframe.

    Passing `timeframe` ensures rolling window length is fixed for a given query
    specification (preventing window switching under end-truncation).
    """
    freq = (frequency or "weekly").lower()
    if freq == "daily" or timeframe == "today 3-m":
        return 30, 10
    if freq == "monthly" or timeframe == "all":
        return 36, 12
    # weekly
    if timeframe == "today 12-m":
        return 26, 12
    if timeframe == "today 5-y":
        return 52, 12
    return (26 if n_obs < 60 else 52), 12


def classify_regime(z: float | None) -> str:
    """Classify search attention regime from causal z-score per SPEC.md."""
    zf = clean_float(z)
    if zf is None:
        return "Insufficient"
    if zf >= 2.0:
        return "Breakout"
    if zf >= 1.25:
        return "Elevated"
    if zf > -1.0:
        return "Neutral"
    return "Cool"


def compute_keyword_analytics(
    raw_values: Sequence[float | None],
    dates: Sequence[str],
    frequency: str = "weekly",
    timeframe: str | None = None,
    rolling_window: int | None = None,
    min_periods: int | None = None,
) -> tuple[dict[str, list[float | None]], dict[str, Any], int, int]:
    """Compute strictly causal series transforms and summary stats for one keyword.

    Every value at index `t` depends strictly on observations `0..t`.
    """
    n = len(raw_values)
    default_win, default_min = select_rolling_params(frequency, n, timeframe=timeframe)
    win = rolling_window if rolling_window is not None else default_win
    min_p = min_periods if min_periods is not None else default_min

    arr = np.array(
        [np.nan if clean_float(v) is None else float(v) for v in raw_values],
        dtype=np.float64,
    )

    raw_out: list[float | None] = [clean_float(v) for v in arr]
    ma_4: list[float | None] = [None] * n
    z_rolling: list[float | None] = [None] * n
    z_pit: list[float | None] = [None] * n
    pct_pit: list[float | None] = [None] * n
    mom_4: list[float | None] = [None] * n
    mom_13: list[float | None] = [None] * n

    for t in range(n):
        xt = arr[t]
        if not np.isfinite(xt):
            continue

        # 4-bar causal moving average (min_periods = 4)
        if t >= 3:
            w4 = arr[t - 3 : t + 1]
            if np.all(np.isfinite(w4)):
                ma_4[t] = clean_float(np.mean(w4))

        # Causal rolling z-score
        start_idx = max(0, t - win + 1)
        w_roll = arr[start_idx : t + 1]
        w_roll_valid = w_roll[np.isfinite(w_roll)]
        if len(w_roll_valid) >= min_p:
            mu = float(np.mean(w_roll_valid))
            sd = float(np.std(w_roll_valid, ddof=1))
            if not math.isfinite(sd) or sd < ZERO_STD_EPS:
                z_rolling[t] = 0.0
            else:
                z_rolling[t] = clean_float((xt - mu) / sd)

        # Causal expanding point-in-time z-score
        w_pit = arr[: t + 1]
        w_pit_valid = w_pit[np.isfinite(w_pit)]
        if len(w_pit_valid) >= min_p:
            mu_pit = float(np.mean(w_pit_valid))
            sd_pit = float(np.std(w_pit_valid, ddof=1))
            if not math.isfinite(sd_pit) or sd_pit < ZERO_STD_EPS:
                z_pit[t] = 0.0
            else:
                z_pit[t] = clean_float((xt - mu_pit) / sd_pit)

        # Causal expanding empirical percentile 0..100%
        if len(w_pit_valid) > 0:
            le_count = int(np.sum(w_pit_valid <= xt))
            pct_pit[t] = clean_float(100.0 * le_count / len(w_pit_valid))

        # Causal momentum differences
        if t >= 4 and np.isfinite(arr[t - 4]):
            mom_4[t] = clean_float(xt - arr[t - 4])
        if t >= 13 and np.isfinite(arr[t - 13]):
            mom_13[t] = clean_float(xt - arr[t - 13])

    series_dict: dict[str, list[float | None]] = {
        "raw": raw_out,
        "ma_4": ma_4,
        "z_rolling": z_rolling,
        "z_pit": z_pit,
        "pct_pit": pct_pit,
        "mom_4": mom_4,
        "mom_13": mom_13,
    }

    valid_mask = np.isfinite(arr)
    valid_vals = arr[valid_mask]
    if len(valid_vals) == 0:
        stats_dict: dict[str, Any] = {
            "latest": None,
            "latest_date": dates[-1] if dates else None,
            "peak": None,
            "peak_date": None,
            "pct_of_peak": None,
            "mean": None,
            "median": None,
            "std": None,
            "z_rolling_latest": None,
            "z_pit_latest": None,
            "percentile_latest": None,
            "mom_4_latest": None,
            "mom_13_latest": None,
            "nonzero_pct": 0.0,
            "regime": "Insufficient",
        }
        return series_dict, stats_dict, win, min_p

    valid_indices = np.flatnonzero(valid_mask)
    last_idx = int(valid_indices[-1])
    latest = clean_float(arr[last_idx])
    latest_date = dates[last_idx] if last_idx < len(dates) else None

    peak_idx = int(np.nanargmax(arr))
    peak = clean_float(arr[peak_idx])
    peak_date = dates[peak_idx] if peak_idx < len(dates) else None
    pct_of_peak = (
        clean_float(100.0 * latest / peak)
        if (latest is not None and peak is not None and peak > 0.0)
        else 0.0
    )

    sample_mean = clean_float(np.mean(valid_vals))
    sample_median = clean_float(np.median(valid_vals))
    sample_std = clean_float(np.std(valid_vals, ddof=1)) if len(valid_vals) >= 2 else 0.0

    z_roll_latest = z_rolling[last_idx]
    z_pit_latest = z_pit[last_idx]
    pct_latest = pct_pit[last_idx]
    mom_4_latest = mom_4[last_idx]
    mom_13_latest = mom_13[last_idx]
    nonzero_pct = clean_float(100.0 * float(np.sum(valid_vals > 0.0)) / len(valid_vals))

    regime_z = z_roll_latest if z_roll_latest is not None else z_pit_latest
    regime = classify_regime(regime_z)

    stats_dict = {
        "latest": latest,
        "latest_date": latest_date,
        "peak": peak,
        "peak_date": peak_date,
        "pct_of_peak": pct_of_peak,
        "mean": sample_mean,
        "median": sample_median,
        "std": sample_std,
        "z_rolling_latest": z_roll_latest,
        "z_pit_latest": z_pit_latest,
        "percentile_latest": pct_latest,
        "mom_4_latest": mom_4_latest,
        "mom_13_latest": mom_13_latest,
        "nonzero_pct": nonzero_pct,
        "regime": regime,
    }
    return series_dict, stats_dict, win, min_p


def _safe_pearson(x: np.ndarray, y: np.ndarray, min_pairs: int = 3, zero_var_value: float | None = None) -> float | None:
    mask = np.isfinite(x) & np.isfinite(y)
    if int(np.sum(mask)) < min_pairs:
        return None
    xv = x[mask]
    yv = y[mask]
    sx = float(np.std(xv, ddof=1))
    sy = float(np.std(yv, ddof=1))
    if not (math.isfinite(sx) and math.isfinite(sy)) or sx < ZERO_STD_EPS or sy < ZERO_STD_EPS:
        return zero_var_value
    corr = float(np.corrcoef(xv, yv)[0, 1])
    if not math.isfinite(corr):
        return zero_var_value
    return clean_float(max(-1.0, min(1.0, corr)))


def _safe_spearman(x: np.ndarray, y: np.ndarray, min_pairs: int = 3) -> float | None:
    mask = np.isfinite(x) & np.isfinite(y)
    if int(np.sum(mask)) < min_pairs:
        return None
    xv = x[mask]
    yv = y[mask]
    sx = float(np.std(xv, ddof=1))
    sy = float(np.std(yv, ddof=1))
    if sx < ZERO_STD_EPS or sy < ZERO_STD_EPS:
        return None
    res = spearmanr(xv, yv)
    corr = clean_float(res.statistic)
    if corr is None:
        return None
    return max(-1.0, min(1.0, corr))


def compute_market_correlations(
    trend_raw: Sequence[float | None],
    market_close: Sequence[float | None],
    lags: Sequence[int] = LEAD_LAG_OFFSETS,
    rolling_window: int = 26,
    rolling_min_periods: int = 10,
) -> dict[str, Any]:
    """Compute level/change correlations, strictly causal rolling corr, and lead/lag profile.

    Lead/lag convention: positive lag `k > 0` correlates `trend[t]` with `market_close[t + k]`,
    so `best_lag > 0` means Google Trends search interest leads market price by `k` periods.
    """
    n = min(len(trend_raw), len(market_close))
    tx = np.array(
        [np.nan if clean_float(v) is None else float(v) for v in trend_raw[:n]],
        dtype=np.float64,
    )
    mx = np.array(
        [np.nan if clean_float(v) is None else float(v) for v in market_close[:n]],
        dtype=np.float64,
    )

    pearson_level = _safe_pearson(tx, mx, min_pairs=3)
    spearman_level = _safe_spearman(tx, mx, min_pairs=3)

    if n >= 2:
        t_diff = np.diff(tx)
        prev_m = mx[:-1]
        with np.errstate(divide="ignore", invalid="ignore"):
            m_ret = np.where(np.abs(prev_m) >= ZERO_STD_EPS, np.diff(mx) / prev_m, np.nan)
        pearson_change = _safe_pearson(t_diff, m_ret, min_pairs=3)
    else:
        pearson_change = None

    # Strictly causal 26-period rolling correlation (min_periods=10, zero-std safe -> 0.0)
    rolling_corr_26: list[float | None] = [None] * n
    for t in range(n):
        start_idx = max(0, t - rolling_window + 1)
        wx = tx[start_idx : t + 1]
        wy = mx[start_idx : t + 1]
        rolling_corr_26[t] = _safe_pearson(
            wx,
            wy,
            min_pairs=rolling_min_periods,
            zero_var_value=0.0,
        )

    lead_lag: list[dict[str, Any]] = []
    for k in lags:
        if k == 0:
            c = _safe_pearson(tx, mx, min_pairs=3)
        elif k > 0:
            # trend[t] vs market[t + k] -> Trend leads Market by k bars
            if k >= n:
                c = None
            else:
                c = _safe_pearson(tx[:-k], mx[k:], min_pairs=3)
        else:
            # k < 0: trend[t] vs market[t - |k|] -> Market leads Trend by |k| bars
            shift = -k
            if shift >= n:
                c = None
            else:
                c = _safe_pearson(tx[shift:], mx[:-shift], min_pairs=3)
        lead_lag.append({"lag": int(k), "corr": c})

    best_lag: int | None = None
    best_lag_corr: float | None = None
    valid_lags = [item for item in lead_lag if item["corr"] is not None]
    if valid_lags:
        # Maximize |corr|; tie-break toward smaller |lag| and positive lag
        best_item = max(
            valid_lags,
            key=lambda item: (abs(item["corr"]), -abs(item["lag"]), item["lag"] >= 0),
        )
        best_lag = int(best_item["lag"])
        best_lag_corr = clean_float(best_item["corr"])

    return {
        "pearson_level": pearson_level,
        "spearman_level": spearman_level,
        "pearson_change": pearson_change,
        "rolling_corr_26": rolling_corr_26,
        "lead_lag": lead_lag,
        "best_lag": best_lag,
        "best_lag_corr": best_lag_corr,
    }
